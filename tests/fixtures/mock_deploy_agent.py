"""Mock Deploy Agent ESP OTA admin API for the isolated test stack (compose.test.yml).

Stdlib only. Mirrors the routes and job rules of the real Agent
(deploy-agent/agent.py + ota_control.py) that MESFlow's
core/deploy_agent_ota.py calls:

  GET  /api/esp-ota/firmware            catalog (rows carry a server `path`, like the real Agent)
  GET  /api/esp-ota/jobs                jobs, newest first, with devices
  GET  /api/esp-ota/status/<job_id>     one job | 404 NOT_FOUND
  POST /api/esp-ota/jobs/<id>/cancel    PENDING/DOWNLOADING -> FAILED JOB_CANCELLED, job CANCELLED
  POST /api/esp-ota/upload              multipart firmware(.zip legacy-ota) + kiosk_ids -> firmware + RUNNING job
  GET  /api/esp-ota/devices             []

Every Agent route requires `Authorization: Bearer $MOCK_AGENT_TOKEN` (401 AUTH_REQUIRED otherwise).
Nothing is ever flashed: this process has no device connection at all.

Test-only control routes (header `X-Mock-Control: 1`, never part of the Agent API):
  POST /__mock/reset                    clear jobs, firmware, call log, fault mode
  GET  /__mock/state                    {calls:[...], jobs:[...], firmware:[...]}; calls record method,
                                        path, auth_ok, kiosk_ids, upload sha256 -- never the token
  POST /__mock/fault {"mode": ...}      "auth" (401 everything), "down" (500 everything), null
  POST /__mock/progress {job_id,kiosk_id,status,error}  move one device like a real kiosk would
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("MOCK_AGENT_TOKEN", "")
OPEN = {"PENDING", "DOWNLOADING", "FLASHING", "REBOOTING", "HEALTHCHECK"}
LOCK = threading.Lock()
STATE: dict = {}


def reset():
    STATE.clear()
    STATE.update({"jobs": [], "firmware": [], "calls": [], "fault": None})


reset()


def _job_view(job):
    fw = next(f for f in STATE["firmware"] if f["id"] == job["firmware_id"])
    return {**job, "version": fw["version"], "hardware_model": fw["hardware_model"], "filename": fw["filename"],
            "size": fw["size"], "sha256": fw["sha256"], "devices": [dict(d) for d in job["devices"]]}


def _parse_multipart(body: bytes, content_type: str) -> dict:
    m = re.search(r"boundary=([^;]+)", content_type or "")
    if not m:
        return {}
    out = {}
    for part in body.split(b"--" + m.group(1).strip().strip('"').encode()):
        if b"\r\n\r\n" not in part:
            continue
        head, data = part.split(b"\r\n\r\n", 1)
        name = re.search(rb'name="([^"]+)"', head)
        if not name:
            continue
        fname = re.search(rb'filename="([^"]*)"', head)
        value = data[:-2] if data.endswith(b"\r\n") else data
        out[name.group(1).decode()] = {"filename": fname.group(1).decode() if fname else None, "data": value}
    return out


def _upload(fields):
    fw = fields.get("firmware")
    if not fw or not fw["filename"]:
        return 400, {"ok": False, "error": "OTA_REQUIRED_FIELDS"}
    try:
        z = zipfile.ZipFile(io.BytesIO(fw["data"]))
        files = [x for x in z.infolist() if not x.is_dir()]
        bins = [x for x in files if x.filename.lower().endswith(".bin")]
        mans = [x for x in files if x.filename.lower().endswith(".manifest.json")]
        if len(bins) != 1 or len(mans) != 1 or len(files) != 2:
            return 400, {"ok": False, "error": "OTA_PACKAGE_CONTENT_INVALID"}
        manifest = json.loads(z.read(mans[0]))
        app = z.read(bins[0])
    except (zipfile.BadZipFile, ValueError):
        return 400, {"ok": False, "error": "INVALID_OTA_PACKAGE"}
    version, hw = str(manifest.get("version") or ""), str(manifest.get("hardware_model") or "")
    sha = hashlib.sha256(app).hexdigest()
    try:
        ids = list(dict.fromkeys(str(x).strip() for x in json.loads(fields.get("kiosk_ids", {}).get("data") or b"[]") if str(x).strip()))
    except ValueError:
        ids = []
    if not ids:
        return 400, {"ok": False, "error": "DEVICE_REQUIRED"}
    firmware = next((f for f in STATE["firmware"] if f["version"] == version and f["hardware_model"] == hw), None)
    if firmware and firmware["sha256"] != sha:
        return 409, {"ok": False, "error": "VERSION_CONFLICT"}
    for kid in ids:
        for job in STATE["jobs"]:
            if any(d["kiosk_id"] == kid and d["status"] in OPEN for d in job["devices"]):
                return 409, {"ok": False, "error": "OTA_ALREADY_RUNNING"}
    if not firmware:
        firmware = {"id": str(uuid.uuid4()), "version": version, "hardware_model": hw, "filename": bins[0].filename.rsplit("/", 1)[-1],
                    "path": f"/data/ota/firmware/{sha}.bin", "size": len(app), "sha256": sha, "created_at": time.time()}
        STATE["firmware"].insert(0, firmware)
    now = time.time()
    job = {"id": str(uuid.uuid4()), "firmware_id": firmware["id"], "created_at": now, "status": "RUNNING",
           "devices": [{"id": i + 1, "job_id": None, "kiosk_id": k, "status": "PENDING", "error": "", "updated_at": now} for i, k in enumerate(ids)]}
    for d in job["devices"]:
        d["job_id"] = job["id"]
    STATE["jobs"].insert(0, job)
    STATE["calls"][-1].update({"kiosk_ids": ids, "upload_sha256": hashlib.sha256(fw["data"]).hexdigest(), "app_sha256": sha})
    return 201, {"ok": True, "firmware": firmware, "job": _job_view(job)}


def _settle(job):
    if job["status"] != "RUNNING" or any(d["status"] in OPEN for d in job["devices"]):
        return
    job["status"] = "SUCCESS" if all(d["status"] == "SUCCESS" for d in job["devices"]) else "FAILED"


class Handler(BaseHTTPRequestHandler):
    server_version = "MockDeployAgent/1"

    def log_message(self, *args):  # quiet test logs
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _control(self, method):
        if self.headers.get("X-Mock-Control") != "1":
            return self._send(403, {"ok": False, "error": "CONTROL_HEADER_REQUIRED"})
        if method == "POST" and self.path == "/__mock/reset":
            reset(); return self._send(200, {"ok": True})
        if method == "GET" and self.path == "/__mock/state":
            return self._send(200, {"ok": True, "calls": STATE["calls"], "jobs": [_job_view(j) for j in STATE["jobs"]], "firmware": STATE["firmware"]})
        body = json.loads(self._body() or b"{}")
        if method == "POST" and self.path == "/__mock/fault":
            STATE["fault"] = body.get("mode"); return self._send(200, {"ok": True, "fault": STATE["fault"]})
        if method == "POST" and self.path == "/__mock/progress":
            for job in STATE["jobs"]:
                if job["id"] == body.get("job_id"):
                    for d in job["devices"]:
                        if d["kiosk_id"] == body.get("kiosk_id"):
                            d.update(status=body["status"], error=body.get("error", ""), updated_at=time.time())
                    _settle(job)
                    return self._send(200, {"ok": True, "job": _job_view(job)})
            return self._send(404, {"ok": False, "error": "NOT_FOUND"})
        return self._send(404, {"ok": False, "error": "NO_SUCH_CONTROL"})

    def _handle(self, method):
        if self.path == "/health":
            return self._send(200, {"ok": True})
        with LOCK:
            if self.path.startswith("/__mock/"):
                return self._control(method)
            auth = self.headers.get("Authorization") or ""
            auth_ok = bool(TOKEN) and auth == "Bearer " + TOKEN
            STATE["calls"].append({"method": method, "path": self.path, "auth_ok": auth_ok,
                                   "client": self.headers.get("X-Deploy-Client", "")})
            if STATE["fault"] == "down":
                return self._send(500, {"ok": False, "error": "INTERNAL"})
            if STATE["fault"] == "auth" or not auth_ok:
                return self._send(401, {"ok": False, "error": "AUTH_REQUIRED"})
            path = self.path.split("?", 1)[0]
            if method == "GET" and path == "/api/esp-ota/firmware":
                return self._send(200, {"ok": True, "items": STATE["firmware"]})
            if method == "GET" and path == "/api/esp-ota/jobs":
                return self._send(200, {"ok": True, "items": [_job_view(j) for j in STATE["jobs"]]})
            if method == "GET" and path == "/api/esp-ota/devices":
                return self._send(200, {"ok": True, "items": []})
            m = re.fullmatch(r"/api/esp-ota/status/([^/]+)", path)
            if method == "GET" and m:
                job = next((j for j in STATE["jobs"] if j["id"] == m.group(1)), None)
                return self._send(200, {"ok": True, "job": _job_view(job)}) if job else self._send(404, {"ok": False, "error": "NOT_FOUND"})
            m = re.fullmatch(r"/api/esp-ota/jobs/([^/]+)/cancel", path)
            if method == "POST" and m:
                self._body()
                job = next((j for j in STATE["jobs"] if j["id"] == m.group(1)), None)
                if not job:
                    return self._send(404, {"ok": False, "error": "NOT_FOUND"})
                if job["status"] == "RUNNING":
                    for d in job["devices"]:
                        if d["status"] in ("PENDING", "DOWNLOADING"):
                            d.update(status="FAILED", error="JOB_CANCELLED", updated_at=time.time())
                    job["status"] = "CANCELLED"
                return self._send(200, {"ok": True, "job": _job_view(job)})
            if method == "POST" and path == "/api/esp-ota/upload":
                status, payload = _upload(_parse_multipart(self._body(), self.headers.get("Content-Type", "")))
                return self._send(status, payload)
            return self._send(404, {"ok": False, "error": "NOT_FOUND"})

    def do_GET(self):
        self._handle("GET")

    def do_POST(self):
        self._handle("POST")


if __name__ == "__main__":
    port = int(os.environ.get("MOCK_AGENT_PORT", "8090"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
