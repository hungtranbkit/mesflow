"""Firmware & OTA management for the MESFlow admin web (Deploy Agent integration).

Authorization (docs/FIRMWARE_OTA_ADMIN.md):
* MESFlow session login (session_policy idle/absolute expiry) is required.
* Every route checks EXPLICIT grants in rbac_role_permissions via
  RBACRepository.has_explicit_grant() -- no admin/super_admin bypass:
    ota.view                           -> inventory, firmware catalog, jobs
    ota.firmware.manage + ota.deploy   -> upload a package and create a job
    ota.control                        -> cancel a job
* Mutations are same-origin only (execution._require_same_origin_json).
* MESFlow calls the Deploy Agent server-to-server with its own token
  (core/deploy_agent_ota.py); the browser never holds an Agent credential.

Safety gates for creating a job (all server-side, in this order):
1. MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED must be on (default OFF), so merging
   or deploying this code never enables OTA by itself;
2. the package passes core/firmware_package.validate_package();
3. 1..MESFLOW_FIRMWARE_OTA_MAX_TARGETS devices (default 1), each an ACTIVE,
   OTA-capable, online ESP kiosk of THIS instance with the package's
   hardware model, an older firmware version, and no open Agent job;
4. the admin re-types the version and the exact target count;
5. this MESFlow instance identity is VERIFIED.
Every attempt that reaches the gates (accepted or refused) and every cancel
is written to audit_logs with a correlation id. No secret is ever audited.
"""
from __future__ import annotations

import json
import logging
import os
import re
import uuid

from flask import Blueprint, jsonify, request, session
from functools import wraps

from mesflow.core import deploy_agent_ota, instance_identity
from mesflow.core.deploy_agent_ota import DeployAgentError, DeployAgentOtaClient, OPEN_DEVICE_STATES
from mesflow.core.firmware_package import FirmwarePackageError, validate_package
from mesflow.core.ota_readiness import evaluate_readiness
from mesflow.db.connection import fetch_all, transaction
from mesflow.domain.audit import record_audit
from mesflow.web.auth import _require_valid_session

bp = Blueprint("firmware_ota", __name__)

_KIOSK_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_JOB_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")


# -- configuration ------------------------------------------------------------
def deploy_enabled() -> bool:
    return str(os.environ.get("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "0")).strip().lower() in {"1", "true", "yes", "on"}


def max_targets() -> int:
    try:
        return max(1, min(int(os.environ.get("MESFLOW_FIRMWARE_OTA_MAX_TARGETS", "1")), 50))
    except ValueError:
        return 1


def client() -> DeployAgentOtaClient:
    """Indirection so tests replace the Agent with a mock."""
    return DeployAgentOtaClient()


# -- RBAC ---------------------------------------------------------------------
def _has_grant(permission: str) -> bool:
    if not session.get("user_id"):
        return False
    from mesflow.db.repositories.rbac import RBACRepository
    return RBACRepository().has_explicit_grant(session.get("role"), permission)


def ota_permission(*permissions):
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            expired = _require_valid_session()
            if expired is not None:
                return expired
            missing = [p for p in permissions if not _has_grant(p)]
            if missing:
                return jsonify(ok=False, error="FORBIDDEN", permission=missing[0], missing=missing,
                               message="Bạn chưa được cấp quyền OTA cho thao tác này"), 403
            return fn(*args, **kwargs)
        return wrapped
    return decorate


# -- data ---------------------------------------------------------------------
def local_inventory() -> list[dict]:
    """ACTIVE hardware (ESP) kiosks of this instance. Browser kiosks (WEB-*)
    have no firmware and never appear."""
    rows = fetch_all("""SELECT ki.device_uuid kiosk_id, ki.device_name kiosk_name, ki.display_number,
      ki.hardware_model, ki.hardware_profile, ki.firmware_version, ki.firmware_build, ki.firmware_artifact_id,
      ki.ota_capable, ki.last_seen_at::text last_seen_at, COALESCE(st.code,'') station_code,
      ks.ui_state, ks.health_state, COALESCE(ks.queue_size,0) offline_queue_count,
      CASE WHEN ks.last_heartbeat_at>=CURRENT_TIMESTAMP-INTERVAL '2 minutes' THEN TRUE ELSE FALSE END online
      FROM kiosk_identities ki LEFT JOIN kiosk_status ks ON ks.device_uuid=ki.device_uuid
      LEFT JOIN stations st ON st.id=ki.station_id
      WHERE ki.status='ACTIVE' AND ki.device_uuid NOT ILIKE 'WEB-%%' ORDER BY ki.device_uuid""")
    return [evaluate_readiness(dict(r)) for r in rows]


def _version_tuple(value) -> tuple[int, ...] | None:
    # Devices report FW_VERSION ("5.6.18"); tolerate a prefixed form
    # such as "ESP32-KIOSK-5.6.18-KIMEX-INTEGRATED" (APP_VERSION) too.
    m = re.search(r"(?<![\d.])(\d+)\.(\d+)\.(\d+)(?![\d])", str(value or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def _device_job_index(jobs: list[dict]) -> dict:
    """kiosk_id -> {open: job-device row or None, last: most recent row}.
    Jobs arrive newest first from the Agent."""
    index: dict[str, dict] = {}
    for job in jobs:
        for dev in job.get("devices") or []:
            kid = str(dev.get("kiosk_id") or "")
            if not kid:
                continue
            entry = index.setdefault(kid, {"open": None, "last": None})
            row = {"job_id": job.get("id"), "job_status": job.get("status"), "version": job.get("version"),
                   "status": dev.get("status"), "error": dev.get("error"), "updated_at": dev.get("updated_at")}
            if entry["last"] is None:
                entry["last"] = row
            if entry["open"] is None and job.get("status") == "RUNNING" and dev.get("status") in OPEN_DEVICE_STATES:
                entry["open"] = row
    return index


def _actor() -> dict:
    return {"username": str(session.get("username") or ""), "user_id": session.get("user_id"),
            "role": str(session.get("role") or "")}


def _audit(action: str, entity_id: str, correlation_id: str, *, after=None, metadata=None) -> None:
    actor = _actor()
    with transaction() as conn:
        with conn.cursor() as cur:
            record_audit(cur, action=action, entity_type="firmware_ota", entity_id=str(entity_id)[:120],
                         actor_username=actor["username"], actor_user_id=actor["user_id"],
                         correlation_id=correlation_id, after=after,
                         metadata={**(metadata or {}), "actor_role": actor["role"]}, source="ADMIN_WEB")


def _audit_after_agent_call(action: str, entity_id: str, correlation_id: str, **kw) -> bool:
    """Audit an outcome the Agent has ALREADY produced. The Agent call cannot
    be rolled back, so a failing audit write must not turn a created job into
    a 500 (that invites a blind retry). The pre-call REQUESTED row is
    mandatory; this one is best-effort, logged, and flagged in the response."""
    try:
        _audit(action, entity_id, correlation_id, **kw)
        return True
    except Exception:
        logging.getLogger(__name__).exception("firmware OTA audit write failed action=%s correlation_id=%s", action, correlation_id)
        return False


def _same_origin(require_json: bool):
    from mesflow.web.execution import _require_same_origin_json
    from mesflow.domain.errors import PermissionDeniedError
    try:
        _require_same_origin_json(require_json=require_json)
    except PermissionDeniedError as exc:
        return jsonify(ok=False, error="CROSS_SITE_REQUEST_REFUSED", message=str(exc)), 403
    return None


def _agent_error(exc: DeployAgentError):
    return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT"), exc.status


# -- read routes ----------------------------------------------------------------
@bp.get("/api/firmware-ota/overview")
@ota_permission("ota.view")
def overview():
    cfg = deploy_agent_ota.config()
    devices = local_inventory()
    firmware, jobs, agent_error = [], [], None
    try:
        api = client()
        firmware = api.list_firmware()
        jobs = api.list_jobs()
    except DeployAgentError as exc:
        agent_error = exc.code
    index = _device_job_index(jobs)
    for dev in devices:
        entry = index.get(str(dev["kiosk_id"])) or {}
        dev["ota_open_job"] = entry.get("open")
        dev["ota_last_job"] = entry.get("last")
    return jsonify(ok=True, devices=devices, firmware=firmware, jobs=jobs[:50], agent_error=agent_error,
                   config={"agent_configured": bool(cfg["base_url"] and cfg["token_configured"]),
                           "deploy_enabled": deploy_enabled(), "max_targets": max_targets()},
                   permissions={p: _has_grant(p) for p in ("ota.view", "ota.firmware.manage", "ota.deploy", "ota.control")})


@bp.get("/api/firmware-ota/jobs/<job_id>")
@ota_permission("ota.view")
def job_status(job_id):
    if not _JOB_ID_RE.match(job_id):
        return jsonify(ok=False, error="JOB_ID_INVALID"), 400
    try:
        return jsonify(ok=True, job=client().get_job(job_id))
    except DeployAgentError as exc:
        return _agent_error(exc)


# -- write routes ---------------------------------------------------------------
def _parse_kiosk_ids(raw) -> list[str]:
    try:
        values = json.loads(raw) if isinstance(raw, str) and raw.strip().startswith("[") else [raw]
    except json.JSONDecodeError:
        values = []
    ids = list(dict.fromkeys(str(x).strip() for x in values if str(x or "").strip()))
    return ids


def _check_targets(ids: list[str], package, devices: list[dict], open_jobs: dict) -> list[dict]:
    by_id = {str(d["kiosk_id"]): d for d in devices}
    refused = []
    want = _version_tuple(package.version)
    for kid in ids:
        dev = by_id.get(kid)
        reason = None
        if not _KIOSK_ID_RE.match(kid) or kid.upper().startswith("WEB-"):
            reason = "DEVICE_NOT_ESP_KIOSK"
        elif dev is None:
            reason = "DEVICE_NOT_FOUND"
        elif not dev.get("ota_capable"):
            reason = "DEVICE_NOT_OTA_CAPABLE"
        elif not dev.get("online"):
            reason = "DEVICE_OFFLINE"
        elif not dev.get("hardware_model"):
            reason = "DEVICE_HARDWARE_UNKNOWN"
        elif str(dev["hardware_model"]) != package.hardware_model:
            reason = "WRONG_HARDWARE"
        elif (have := _version_tuple(dev.get("firmware_version"))) is None:
            reason = "DEVICE_VERSION_UNKNOWN"
        elif want is None or want <= have:
            reason = "VERSION_NOT_NEWER"
        elif kid in open_jobs:
            reason = "OTA_ALREADY_RUNNING"
        if reason:
            refused.append({"kiosk_id": kid, "reason": reason})
    return refused


@bp.post("/api/firmware-ota/deployments")
@ota_permission("ota.firmware.manage", "ota.deploy")
def create_deployment():
    gate = _same_origin(require_json=False)
    if gate:
        return gate
    dry_run = str(request.form.get("dry_run") or "").strip() in {"1", "true"}
    correlation_id = "fwota-" + uuid.uuid4().hex[:16]
    upload = request.files.get("firmware")
    ids = _parse_kiosk_ids(request.form.get("kiosk_ids") or "")

    def refuse(code, status=400, message="", **extra):
        body = {"ok": False, "error": code, "correlation_id": correlation_id, **extra}
        if message:
            body["message"] = message
        if not dry_run:
            _audit("FIRMWARE_OTA_DEPLOY_REFUSED", ",".join(ids) or "-", correlation_id,
                   metadata={"reason": code, "kiosk_ids": ids, **{k: v for k, v in extra.items() if k in ("package", "refused")}})
        return jsonify(body), status

    if not upload:
        return refuse("FIRMWARE_REQUIRED")
    raw = upload.stream.read(8 * 1024 * 1024 + 1)
    try:
        package = validate_package(raw, upload.filename or "")
    except FirmwarePackageError as exc:
        return refuse(exc.code, 400, exc.message)
    meta = package.metadata()
    if not ids:
        return refuse("DEVICE_REQUIRED", package=meta)
    if len(ids) > max_targets():
        return refuse("TOO_MANY_TARGETS", 400, f"Tối đa {max_targets()} thiết bị mỗi lần.", package=meta)

    devices = local_inventory()
    try:
        jobs = client().list_jobs()
    except DeployAgentError as exc:
        if dry_run:
            jobs = []
        else:
            return refuse(exc.code, exc.status, package=meta)
    open_jobs = {k: v["open"] for k, v in _device_job_index(jobs).items() if v["open"]}
    refused = _check_targets(ids, package, devices, open_jobs)
    if refused:
        return refuse("TARGET_REFUSED", 409, package=meta, refused=refused)
    targets = [{k: d.get(k) for k in ("kiosk_id", "kiosk_name", "display_number", "station_code", "firmware_version", "reason")}
               for d in devices if str(d["kiosk_id"]) in ids]
    if dry_run:
        return jsonify(ok=True, dry_run=True, package=meta, targets=targets, deploy_enabled=deploy_enabled(),
                       confirm={"version": package.version, "target_count": len(ids)})

    if not deploy_enabled():
        return refuse("OTA_DEPLOY_DISABLED", 409, "OTA đang tắt trên máy chủ này (MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED).", package=meta)
    if str(request.form.get("confirm_version") or "").strip() != package.version or \
            str(request.form.get("confirm_target_count") or "").strip() != str(len(ids)):
        return refuse("CONFIRMATION_MISMATCH", 400, "Nhập lại đúng version và số thiết bị để xác nhận.", package=meta)
    ident = instance_identity.current()
    if ident.get("state") != "VERIFIED":
        return refuse("INSTANCE_UNVERIFIED", 409, package=meta)

    _audit("FIRMWARE_OTA_DEPLOY_REQUESTED", ",".join(ids), correlation_id,
           metadata={"kiosk_ids": ids, "package": meta, "targets": targets, "instance_id": ident.get("instance_id")})
    try:
        result = client().upload_and_create_job(raw, package.filename, ids)
    except DeployAgentError as exc:
        audited = _audit_after_agent_call("FIRMWARE_OTA_DEPLOY_FAILED", ",".join(ids), correlation_id,
                                          metadata={"kiosk_ids": ids, "reason": exc.code, "package_sha256": package.package_sha256})
        return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT", correlation_id=correlation_id,
                       audit_incomplete=not audited), exc.status
    job = result.get("job") or {}
    audited = _audit_after_agent_call("FIRMWARE_OTA_JOB_CREATED", str(job.get("id") or ",".join(ids)), correlation_id,
                                      after={"job": job, "firmware": result.get("firmware")},
                                      metadata={"kiosk_ids": ids, "app_sha256": package.app_sha256, "package_sha256": package.package_sha256})
    return jsonify(ok=True, job=job, firmware=result.get("firmware"), package=meta, correlation_id=correlation_id,
                   audit_incomplete=not audited), 201


@bp.post("/api/firmware-ota/jobs/<job_id>/cancel")
@ota_permission("ota.control")
def cancel(job_id):
    gate = _same_origin(require_json=True)
    if gate:
        return gate
    if not _JOB_ID_RE.match(job_id):
        return jsonify(ok=False, error="JOB_ID_INVALID"), 400
    correlation_id = "fwota-" + uuid.uuid4().hex[:16]
    reason = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:300]
    try:
        before_status = client().get_job(job_id).get("status")
        job = client().cancel_job(job_id)
    except DeployAgentError as exc:
        audited = _audit_after_agent_call("FIRMWARE_OTA_CANCEL_FAILED", job_id, correlation_id, metadata={"reason": exc.code, "note": reason})
        return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT", correlation_id=correlation_id,
                       audit_incomplete=not audited), exc.status
    audited = _audit_after_agent_call("FIRMWARE_OTA_JOB_CANCELLED", job_id, correlation_id,
                                      after={"status": job.get("status"), "devices": job.get("devices")},
                                      metadata={"note": reason, "before_status": before_status})
    return jsonify(ok=True, job=job, correlation_id=correlation_id, audit_incomplete=not audited)
