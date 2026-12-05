"""Server-side client for the Deploy Agent ESP OTA admin API.

Authorization flow (docs/FIRMWARE_OTA_ADMIN.md):

  browser --(MESFlow session cookie + ota.* permission)--> MESFlow
  MESFlow --(Authorization: Bearer MESFLOW_DEPLOY_AGENT_TOKEN, server-to-server)--> Deploy Agent

The Agent token is read from the MESFlow server environment only. It is never
returned to the browser, written to audit/action logs, or included in error
messages. The browser never talks to the Agent's OTA API directly and never
needs an Agent login.

Every Agent response is reduced to an allowlist of fields before it leaves
this module (the Agent's firmware rows carry a server filesystem path, for
example, which the browser has no business seeing).

Configuration (read per call so tests and operators can change it without
re-importing Settings):

  MESFLOW_DEPLOY_AGENT_OTA_URL   base URL; falls back to MESFLOW_DEPLOY_AGENT_URL
  MESFLOW_DEPLOY_AGENT_TOKEN     shared OTA admin token (same variable the Agent reads)
  MESFLOW_DEPLOY_AGENT_OTA_TIMEOUT_SECONDS  default 10
"""
from __future__ import annotations

import ipaddress
import json
import re
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from typing import Any, Callable
from urllib.parse import quote

DEVICE_STATES = ("PENDING", "DOWNLOADING", "FLASHING", "REBOOTING", "HEALTHCHECK", "SUCCESS", "FAILED")
OPEN_DEVICE_STATES = frozenset(DEVICE_STATES) - {"SUCCESS", "FAILED"}

_FIRMWARE_FIELDS = ("id", "version", "hardware_model", "filename", "size", "sha256", "created_at")
_JOB_FIELDS = ("id", "firmware_id", "created_at", "status", "version", "hardware_model", "filename", "size", "sha256")
_JOB_DEVICE_FIELDS = ("id", "job_id", "kiosk_id", "status", "error", "updated_at")


class DeployAgentError(RuntimeError):
    """``code`` is safe to show; ``status`` is the HTTP status MESFlow returns."""

    def __init__(self, code: str, status: int = 502, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.status = status
        self.detail = detail


def _pick(row: Any, fields) -> dict:
    row = row if isinstance(row, dict) else {}
    return {k: row.get(k) for k in fields if k in row}


def sanitize_firmware(row) -> dict:
    return _pick(row, _FIRMWARE_FIELDS)


def sanitize_job(row) -> dict:
    job = _pick(row, _JOB_FIELDS)
    devices = row.get("devices") if isinstance(row, dict) else None
    job["devices"] = [_pick(d, _JOB_DEVICE_FIELDS) for d in (devices or []) if isinstance(d, dict)]
    return job


_AGENT_ERROR_CODE_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")


def _safe_base_url(value: str) -> str:
    """Only a plain http(s)://host[:port][/path] base is used; anything else
    (other schemes, credentials in the URL, query/fragment) counts as not
    configured, so a mistyped setting can never send the token elsewhere."""
    try:
        parts = urllib.parse.urlsplit(value)
    except ValueError:
        return ""
    if parts.scheme not in {"http", "https"} or not parts.hostname or "@" in parts.netloc or parts.query or parts.fragment:
        return ""
    if parts.scheme == "http" and not _private_host(parts.hostname):
        return ""  # the Bearer token never crosses a public network unencrypted
    return value


def _private_host(host: str) -> bool:
    """http is allowed only inside the host/Docker network or the tailnet:
    loopback, private, link-local and 100.64/10 addresses, and single-label
    names (Docker service names). Anything else needs https."""
    host = host.strip("[]").lower()
    if host == "localhost" or ("." not in host and ":" not in host):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    # 100.64.0.0/10 is the tailnet range: WireGuard already encrypts it.
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip in ipaddress.ip_network("100.64.0.0/10")


def config() -> dict:
    base = _safe_base_url((os.environ.get("MESFLOW_DEPLOY_AGENT_OTA_URL") or os.environ.get("MESFLOW_DEPLOY_AGENT_URL") or "").strip().rstrip("/"))
    try:
        timeout = float(os.environ.get("MESFLOW_DEPLOY_AGENT_OTA_TIMEOUT_SECONDS") or 10)
    except ValueError:
        timeout = 10.0
    return {"base_url": base, "token_configured": bool((os.environ.get("MESFLOW_DEPLOY_AGENT_TOKEN") or "").strip()),
            "timeout": max(1.0, min(timeout, 60.0))}


Opener = Callable[[urllib.request.Request, float], tuple[int, bytes]]


def _redact(value, secret: str):
    if isinstance(value, str):
        return value.replace(secret, "[redacted]") if secret and secret in value else value
    if isinstance(value, list):
        return [_redact(v, secret) for v in value]
    if isinstance(value, dict):
        return {_redact(k, secret): _redact(v, secret) for k, v in value.items()}
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would follow a redirect and re-send the Authorization header to
    the new location. The Agent API never redirects, so a 3xx is surfaced as
    its status and refused by the client instead of being followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _default_opener(req: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with _OPENER.open(req, timeout=timeout) as response:  # noqa: S310 - validated server-side URL
            return int(response.status), response.read(4 * 1024 * 1024)
    except urllib.error.HTTPError as exc:
        return int(exc.code), exc.read(64 * 1024)


class DeployAgentOtaClient:
    def __init__(self, opener: Opener | None = None):
        self._opener = opener or _default_opener

    # -- transport ---------------------------------------------------------
    def _request(self, method: str, path: str, *, body: bytes | None = None, content_type: str = "") -> dict:
        cfg = config()
        token = (os.environ.get("MESFLOW_DEPLOY_AGENT_TOKEN") or "").strip()
        if not cfg["base_url"] or not token:
            raise DeployAgentError("DEPLOY_AGENT_NOT_CONFIGURED", 503)
        req = urllib.request.Request(cfg["base_url"] + path, data=body, method=method)
        req.add_header("Authorization", "Bearer " + token)
        req.add_header("Accept", "application/json")
        req.add_header("X-Deploy-Client", "mesflow-firmware-ota")
        if content_type:
            req.add_header("Content-Type", content_type)
        try:
            status, raw = self._opener(req, cfg["timeout"])
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise DeployAgentError("DEPLOY_AGENT_UNREACHABLE", 503, type(exc).__name__) from None
        if status in (401, 403):
            # Checked before parsing: a proxy in front of the Agent may answer
            # with HTML. Never echo anything about the token itself.
            raise DeployAgentError("DEPLOY_AGENT_AUTH_FAILED", 502)
        if 300 <= status < 400:
            raise DeployAgentError("DEPLOY_AGENT_REDIRECT_REFUSED", 502)
        try:
            payload = json.loads((raw or b"{}").decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DeployAgentError("DEPLOY_AGENT_BAD_RESPONSE", 502, f"HTTP {status}") from None
        # The Agent should never echo its credential. If any decoded string
        # (keys included, JSON \u-escapes already resolved) contains it, it is
        # redacted before the error code or any field is read, so it cannot
        # reach the browser or audit_logs.
        payload = _redact(payload, token)
        if not isinstance(payload, dict):
            raise DeployAgentError("DEPLOY_AGENT_BAD_RESPONSE", 502, f"HTTP {status}")
        if status >= 400 or payload.get("ok") is False:
            # Only a well-formed error code from the Agent is passed on (it reaches
            # the browser and audit_logs); anything else becomes a fixed code.
            reported = str(payload.get("error") or "")
            code = reported if _AGENT_ERROR_CODE_RE.fullmatch(reported) else f"DEPLOY_AGENT_HTTP_{status}"
            mapped = 404 if status == 404 else 409 if status == 409 else 400 if status == 400 else 502
            raise DeployAgentError(code, mapped)
        return payload

    # -- read --------------------------------------------------------------
    def list_firmware(self) -> list[dict]:
        return [sanitize_firmware(x) for x in self._request("GET", "/api/esp-ota/firmware").get("items") or []]

    def list_jobs(self) -> list[dict]:
        return [sanitize_job(x) for x in self._request("GET", "/api/esp-ota/jobs").get("items") or []]

    def get_job(self, job_id: str) -> dict:
        return sanitize_job(self._request("GET", "/api/esp-ota/status/" + quote(job_id, safe="")).get("job") or {})

    # -- write -------------------------------------------------------------
    def cancel_job(self, job_id: str) -> dict:
        return sanitize_job(self._request("POST", "/api/esp-ota/jobs/" + quote(job_id, safe="") + "/cancel",
                                          body=b"{}", content_type="application/json").get("job") or {})

    def upload_and_create_job(self, raw: bytes, filename: str, kiosk_ids: list[str]) -> dict:
        """The Agent stores the package and creates ONE job for exactly
        ``kiosk_ids`` in a single call (there is no separate create-job API)."""
        boundary = "mesflow-" + uuid.uuid4().hex
        safe_name = "".join(c for c in filename if c.isalnum() or c in "._+-")[:160] or "firmware.zip"
        parts = [
            (f'--{boundary}\r\nContent-Disposition: form-data; name="kiosk_ids"\r\n\r\n'
             + json.dumps(list(kiosk_ids)) + "\r\n").encode(),
            (f'--{boundary}\r\nContent-Disposition: form-data; name="firmware"; filename="{safe_name}"\r\n'
             "Content-Type: application/zip\r\n\r\n").encode() + raw + b"\r\n",
            f"--{boundary}--\r\n".encode(),
        ]
        payload = self._request("POST", "/api/esp-ota/upload", body=b"".join(parts),
                                content_type=f"multipart/form-data; boundary={boundary}")
        return {"firmware": sanitize_firmware(payload.get("firmware")), "job": sanitize_job(payload.get("job") or {})}
