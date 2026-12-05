"""Admin approval UI for the EXISTING Deploy Agent ESP OTA workflow.

Nothing new on the OTA side: the Deploy Agent still stores the package and
runs the job (/api/esp-ota/upload creates one job for explicit kiosk_ids).
MESFlow adds an approval step in front of it, under its existing controls:

* authorization: existing session login + permission_required() with the
  ota.* permissions already seeded by migrations 0028/0029
    ota.view    -> page, firmware catalog, jobs and per-device status
    ota.deploy  -> approve (dry-run check + create the Agent job)
    ota.control -> cancel a job
* audit: existing AuditRepository (audit_logs), entity_type 'firmware_ota'
* MESFlow -> Agent is server-to-server (core/deploy_agent_ota.py); the
  browser never holds an Agent credential.

Approval gates (server-side): same-origin request, package validation
(core/firmware_package.py), 1..MESFLOW_FIRMWARE_OTA_MAX_TARGETS devices
(default 1) that are ACTIVE, OTA-capable, online, same hardware, older
version and without an open Agent job, kill switch
MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED (default off), typed confirmation of
version + device count, verified instance identity.
No schema change: the Agent is the record of jobs, audit_logs of approvals.
"""
from __future__ import annotations

import json
import logging
import os
import re
import uuid

from flask import Blueprint, jsonify, request, session

from mesflow.core import deploy_agent_ota, instance_identity
from mesflow.core.deploy_agent_ota import DeployAgentError, DeployAgentOtaClient, OPEN_DEVICE_STATES
from mesflow.core.firmware_package import FirmwarePackageError, validate_package
from mesflow.core.ota_readiness import evaluate_readiness
from mesflow.db.connection import fetch_all
from mesflow.db.repositories.analytics import AuditRepository
from mesflow.web.auth import permission_required

bp = Blueprint("firmware_ota", __name__)
_KIOSK_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
_JOB_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,64}$")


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


def local_inventory() -> list[dict]:
    """ACTIVE hardware (ESP) kiosks; browser kiosks (WEB-*) have no firmware."""
    rows = fetch_all("""SELECT ki.device_uuid kiosk_id, ki.device_name kiosk_name, ki.display_number,
      ki.hardware_model, ki.hardware_profile, ki.firmware_version, ki.firmware_build, ki.ota_capable,
      COALESCE(st.code,'') station_code, ks.ui_state, ks.health_state, COALESCE(ks.queue_size,0) offline_queue_count,
      CASE WHEN ks.last_heartbeat_at>=CURRENT_TIMESTAMP-INTERVAL '2 minutes' THEN TRUE ELSE FALSE END online
      FROM kiosk_identities ki LEFT JOIN kiosk_status ks ON ks.device_uuid=ki.device_uuid
      LEFT JOIN stations st ON st.id=ki.station_id
      WHERE ki.status='ACTIVE' AND ki.device_uuid NOT ILIKE 'WEB-%%' ORDER BY ki.device_uuid""")
    return [evaluate_readiness(dict(r)) for r in rows]


def _version_tuple(value):
    m = re.search(r"(?<![\d.])(\d+)\.(\d+)\.(\d+)(?![\d])", str(value or ""))
    return tuple(int(x) for x in m.groups()) if m else None


def _device_job_index(jobs: list[dict]) -> dict:
    """kiosk_id -> {open, last} job-device rows (jobs come newest first)."""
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


def _audit(action: str, entity_id: str, correlation_id: str, details: dict) -> None:
    AuditRepository().log(str(session.get("username") or ""), action, "firmware_ota", str(entity_id)[:120],
                          {"correlation_id": correlation_id, "actor_role": str(session.get("role") or ""), **details})


def _audit_outcome(action: str, entity_id: str, correlation_id: str, details: dict) -> bool:
    """The Agent has already acted: never turn that into a 500 (it invites a
    blind retry). Logged and flagged instead."""
    try:
        _audit(action, entity_id, correlation_id, details)
        return True
    except Exception:
        logging.getLogger(__name__).exception("firmware OTA audit failed action=%s correlation_id=%s", action, correlation_id)
        return False


def _same_origin(require_json: bool):
    from mesflow.domain.errors import PermissionDeniedError
    from mesflow.web.execution import _require_same_origin_json
    try:
        _require_same_origin_json(require_json=require_json)
    except PermissionDeniedError as exc:
        return jsonify(ok=False, error="CROSS_SITE_REQUEST_REFUSED", message=str(exc)), 403
    return None


@bp.get("/api/firmware-ota/overview")
@permission_required("ota.view")
def overview():
    cfg = deploy_agent_ota.config()
    devices = local_inventory()
    firmware, jobs, agent_error = [], [], None
    try:
        firmware, jobs = client().list_firmware(), client().list_jobs()
    except DeployAgentError as exc:
        agent_error = exc.code
    index = _device_job_index(jobs)
    for dev in devices:
        entry = index.get(str(dev["kiosk_id"])) or {}
        dev["ota_open_job"], dev["ota_last_job"] = entry.get("open"), entry.get("last")
    return jsonify(ok=True, devices=devices, firmware=firmware, jobs=jobs[:50], agent_error=agent_error,
                   config={"agent_configured": bool(cfg["base_url"] and cfg["token_configured"]),
                           "deploy_enabled": deploy_enabled(), "max_targets": max_targets()})


@bp.get("/api/firmware-ota/jobs/<job_id>")
@permission_required("ota.view")
def job_status(job_id):
    if not _JOB_ID_RE.match(job_id):
        return jsonify(ok=False, error="JOB_ID_INVALID"), 400
    try:
        return jsonify(ok=True, job=client().get_job(job_id))
    except DeployAgentError as exc:
        return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT"), exc.status


def _check_targets(ids, package, devices, open_jobs):
    by_id = {str(d["kiosk_id"]): d for d in devices}
    want, refused = _version_tuple(package.version), []
    for kid in ids:
        dev, reason = by_id.get(kid), None
        if not _KIOSK_ID_RE.match(kid) or kid.upper().startswith("WEB-"):
            reason = "DEVICE_NOT_ESP_KIOSK"
        elif dev is None:
            reason = "DEVICE_NOT_FOUND"
        elif not dev.get("ota_capable"):
            reason = "DEVICE_NOT_OTA_CAPABLE"
        elif not dev.get("online"):
            reason = "DEVICE_OFFLINE"
        elif str(dev.get("hardware_model") or "") != package.hardware_model:
            reason = "WRONG_HARDWARE"
        elif (have := _version_tuple(dev.get("firmware_version"))) is None or want is None or want <= have:
            reason = "VERSION_NOT_NEWER"
        elif kid in open_jobs:
            reason = "OTA_ALREADY_RUNNING"
        if reason:
            refused.append({"kiosk_id": kid, "reason": reason})
    return refused


@bp.post("/api/firmware-ota/deployments")
@permission_required("ota.deploy")
def approve_deployment():
    gate = _same_origin(require_json=False)
    if gate:
        return gate
    dry_run = str(request.form.get("dry_run") or "").strip() in {"1", "true"}
    cid = "fwota-" + uuid.uuid4().hex[:16]
    try:
        values = json.loads(request.form.get("kiosk_ids") or "[]")
    except json.JSONDecodeError:
        values = []
    ids = list(dict.fromkeys(str(x).strip() for x in (values if isinstance(values, list) else []) if str(x or "").strip()))

    def refuse(code, status=400, message="", **extra):
        if not dry_run:
            _audit("FIRMWARE_OTA_APPROVAL_REFUSED", ",".join(ids) or "-", cid, {"reason": code, "kiosk_ids": ids, **extra})
        return jsonify(ok=False, error=code, message=message or code, correlation_id=cid, **extra), status

    upload = request.files.get("firmware")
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
        return refuse(exc.code, exc.status, package=meta)
    open_jobs = {k for k, v in _device_job_index(jobs).items() if v["open"]}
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

    # Mandatory: if this cannot be written, the Agent is never called.
    _audit("FIRMWARE_OTA_APPROVED", ",".join(ids), cid,
           {"kiosk_ids": ids, "package": meta, "targets": targets, "instance_id": ident.get("instance_id")})
    try:
        result = client().upload_and_create_job(raw, package.filename, ids)
    except DeployAgentError as exc:
        ok = _audit_outcome("FIRMWARE_OTA_AGENT_FAILED", ",".join(ids), cid, {"kiosk_ids": ids, "reason": exc.code})
        return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT", correlation_id=cid, audit_incomplete=not ok), exc.status
    job = result.get("job") or {}
    ok = _audit_outcome("FIRMWARE_OTA_JOB_CREATED", str(job.get("id") or ",".join(ids)), cid,
                        {"kiosk_ids": ids, "job": job, "firmware": result.get("firmware"), "app_sha256": package.app_sha256})
    return jsonify(ok=True, job=job, firmware=result.get("firmware"), package=meta, correlation_id=cid,
                   audit_incomplete=not ok), 201


@bp.post("/api/firmware-ota/jobs/<job_id>/cancel")
@permission_required("ota.control")
def cancel(job_id):
    gate = _same_origin(require_json=True)
    if gate:
        return gate
    if not _JOB_ID_RE.match(job_id):
        return jsonify(ok=False, error="JOB_ID_INVALID"), 400
    cid = "fwota-" + uuid.uuid4().hex[:16]
    note = str((request.get_json(silent=True) or {}).get("reason") or "").strip()[:300]
    try:
        job = client().cancel_job(job_id)
    except DeployAgentError as exc:
        ok = _audit_outcome("FIRMWARE_OTA_CANCEL_FAILED", job_id, cid, {"reason": exc.code, "note": note})
        return jsonify(ok=False, error=exc.code, source="DEPLOY_AGENT", correlation_id=cid, audit_incomplete=not ok), exc.status
    ok = _audit_outcome("FIRMWARE_OTA_JOB_CANCELLED", job_id, cid, {"note": note, "status": job.get("status")})
    return jsonify(ok=True, job=job, correlation_id=cid, audit_incomplete=not ok)
