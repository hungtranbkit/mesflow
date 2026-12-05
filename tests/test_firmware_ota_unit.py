"""Firmware & OTA approval UI (MESFlow -> existing Deploy Agent workflow), mocked end to end.

No PostgreSQL and no real Deploy Agent: RBAC grants, the kiosk inventory,
audit writes, instance identity and the Agent HTTP transport are replaced
with in-memory fakes, so every assertion is about MESFlow's own decisions.
Session login uses the same session_transaction() pattern as
tests/test_super_admin_system_console_unit.py.
"""
from __future__ import annotations

import hashlib
import io
import json
import urllib.error
import zipfile

import pytest

from mesflow.core import deploy_agent_ota, firmware_package
from mesflow.core.deploy_agent_ota import DeployAgentError, DeployAgentOtaClient
from mesflow.core.firmware_package import FirmwarePackageError, validate_package
from mesflow.core import session_policy
from mesflow.db.repositories import rbac as rbac_repo
from mesflow.web import firmware_ota
from mesflow.web.app import create_app

pytestmark = pytest.mark.unit

TOKEN = "agent-secret-token-never-in-a-response"
ALL_OTA = {"ota.view", "ota.firmware.manage", "ota.deploy", "ota.control"}


# -- package fixtures -------------------------------------------------------------
def make_app(version="5.6.19", hw="ES3C28P", build="20261205.0002.gabc", size=4096):
    marker = f"MESFLOW_FW_IDENTITY:version={version};build={build};profile=es3c28p-n16r8-m910-gm65uart1;hw={hw};end".encode()
    body = bytes([0xE9]) + b"\x00" * 64 + marker
    return body + b"\xff" * max(0, size - len(body))


def make_zip(app=None, manifest=None, extra=None, version="5.6.19", hw="ES3C28P", build="20261205.0002.gabc"):
    app = app if app is not None else make_app(version, hw, build)
    binname = f"esp-kiosk-{version}-es3c28p-n16r8-m910-gm65uart1-app.bin"
    man = {"version": version, "hardware_model": hw, "filename": binname, "size": len(app),
           "sha256": hashlib.sha256(app).hexdigest(), "build_id": build, "commit": "a" * 40,
           "profile_id": "es3c28p-n16r8-m910-gm65uart1", "artifact_type": "app"}
    man.update(manifest or {})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(binname, app)
        z.writestr(f"esp-kiosk-{version}-es3c28p-n16r8-m910-gm65uart1.manifest.json", json.dumps(man))
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def test_valid_legacy_package_is_accepted_with_full_metadata():
    raw = make_zip()
    pkg = validate_package(raw, "esp-kiosk-5.6.19-es3c28p.legacy-ota.zip")
    assert pkg.version == "5.6.19" and pkg.hardware_model == "ES3C28P"
    assert pkg.package_sha256 == hashlib.sha256(raw).hexdigest()
    assert pkg.identity["version"] == "5.6.19" and pkg.identity["hw"] == "ES3C28P"
    assert set(pkg.metadata()) >= {"app_sha256", "package_sha256", "build_id", "commit"}


@pytest.mark.parametrize("raw,name,code", [
    (b"", "x.zip", "PACKAGE_EMPTY"),
    (b"not a zip", "x.zip", "PACKAGE_INVALID_ZIP"),
    (b"PK", "x.bin", "PACKAGE_NOT_ZIP"),
    (make_zip(extra={"release.json": "{}"}), "x.zip", "PACKAGE_CONTENT_INVALID"),
    (make_zip(manifest={"sha256": "0" * 64}), "x.zip", "APP_SHA256_MISMATCH"),
    (make_zip(manifest={"size": 1}), "x.zip", "APP_SIZE_MISMATCH"),
    (make_zip(manifest={"version": "5.6.20"}), "x.zip", "APP_IDENTITY_VERSION_MISMATCH"),
    (make_zip(manifest={"hardware_model": "JC4827"}), "x.zip", "APP_IDENTITY_HARDWARE_MISMATCH"),
    (make_zip(manifest={"build_id": "other"}), "x.zip", "APP_IDENTITY_BUILD_MISMATCH"),
    (make_zip(manifest={"version": "latest"}), "x.zip", "MANIFEST_VERSION_INVALID"),
    (make_zip(manifest={"filename": "other.bin"}), "x.zip", "MANIFEST_BINARY_MISMATCH"),
])
def test_bad_packages_are_refused_with_a_stable_code(raw, name, code):
    with pytest.raises(FirmwarePackageError) as err:
        validate_package(raw, name)
    assert err.value.code == code


def test_binary_without_identity_marker_or_esp_magic_is_refused():
    plain = bytes([0xE9]) + b"\x00" * 100
    with pytest.raises(FirmwarePackageError) as err:
        validate_package(make_zip(app=plain), "x.zip")
    assert err.value.code == "APP_IDENTITY_MISSING"
    not_esp = b"\x7fELF" + make_app()[1:]
    with pytest.raises(FirmwarePackageError) as err:
        validate_package(make_zip(app=not_esp), "x.zip")
    assert err.value.code == "APP_NOT_ESP_IMAGE"


# -- Agent client (fake transport) ------------------------------------------------------
@pytest.fixture
def agent_env(monkeypatch):
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", "http://deploy-agent:8090/")
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_TOKEN", TOKEN)


class Recorder:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append(req)
        status, payload = self.responses.pop(0)
        if isinstance(payload, Exception):
            raise payload
        return status, json.dumps(payload).encode() if not isinstance(payload, bytes) else payload


def test_client_sends_bearer_token_server_side_and_strips_unsafe_fields(agent_env):
    rec = Recorder([(200, {"ok": True, "items": [{"id": "f1", "version": "5.6.19", "path": "/srv/agent/fw/f1.bin", "sha256": "ab"}]})])
    items = DeployAgentOtaClient(rec).list_firmware()
    req = rec.requests[0]
    assert req.full_url == "http://deploy-agent:8090/api/esp-ota/firmware"
    assert req.get_header("Authorization") == "Bearer " + TOKEN
    assert items == [{"id": "f1", "version": "5.6.19", "sha256": "ab"}]  # no filesystem path


def test_client_maps_auth_failures_without_echoing_the_token(agent_env):
    rec = Recorder([(401, {"ok": False, "error": "AUTH_REQUIRED", "echo": TOKEN})])
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(rec).list_jobs()
    assert err.value.code == "DEPLOY_AGENT_AUTH_FAILED"
    assert TOKEN not in repr(err.value.__dict__)


def test_client_unreachable_and_unconfigured(agent_env, monkeypatch):
    rec = Recorder([(0, urllib.error.URLError("refused"))])
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(rec).list_jobs()
    assert (err.value.code, err.value.status) == ("DEPLOY_AGENT_UNREACHABLE", 503)
    monkeypatch.delenv("MESFLOW_DEPLOY_AGENT_TOKEN")
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(Recorder([])).list_jobs()
    assert err.value.code == "DEPLOY_AGENT_NOT_CONFIGURED"


def test_client_upload_is_one_multipart_call_with_exact_targets(agent_env):
    rec = Recorder([(201, {"ok": True, "firmware": {"id": "f1", "version": "5.6.19", "path": "/x"},
                           "job": {"id": "j1", "status": "RUNNING", "devices": [{"kiosk_id": "B81F", "status": "PENDING"}]}})])
    out = DeployAgentOtaClient(rec).upload_and_create_job(make_zip(), "fw.legacy-ota.zip", ["B81F"])
    req = rec.requests[0]
    assert req.full_url.endswith("/api/esp-ota/upload") and req.get_method() == "POST"
    assert req.get_header("Content-type").startswith("multipart/form-data; boundary=")
    assert b'name="kiosk_ids"\r\n\r\n["B81F"]' in req.data
    assert "path" not in out["firmware"] and out["job"]["devices"][0]["kiosk_id"] == "B81F"


def test_html_401_from_a_proxy_is_still_an_auth_failure(agent_env):
    rec = Recorder([(401, b"<html><body>401 Authorization Required</body></html>")])
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(rec).list_jobs()
    assert err.value.code == "DEPLOY_AGENT_AUTH_FAILED"





# -- review fixes: no redirect following, safe error codes, validated URL ------------------
def test_redirect_is_refused_and_the_token_never_reaches_the_redirect_target(monkeypatch):
    """Real HTTP through the default opener: the Agent URL answers 302 to a
    second local server; that server must never be contacted."""
    import http.server
    import threading
    hits = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.headers.get("Authorization"))
            self.send_response(200); self.end_headers(); self.wfile.write(b'{"ok":true,"items":[]}')

        def log_message(self, *a):
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Redirector(Target):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/stolen")
            self.end_headers()

    agent = http.server.HTTPServer(("127.0.0.1", 0), Redirector)
    for srv in (target, agent):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", f"http://127.0.0.1:{agent.server_port}")
        monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_TOKEN", TOKEN)
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        with pytest.raises(DeployAgentError) as err:
            DeployAgentOtaClient().list_jobs()
        assert (err.value.code, err.value.status) == ("DEPLOY_AGENT_REDIRECT_REFUSED", 502)
        assert hits == []
    finally:
        agent.shutdown(); target.shutdown()


@pytest.mark.parametrize("reported,expected", [
    ("VERSION_CONFLICT", "VERSION_CONFLICT"),
    ("OTA_ALREADY_RUNNING", "OTA_ALREADY_RUNNING"),
    (TOKEN, "DEPLOY_AGENT_HTTP_409"),
    ("Bearer " + TOKEN, "DEPLOY_AGENT_HTTP_409"),
    ("<script>x</script>", "DEPLOY_AGENT_HTTP_409"),
    ("", "DEPLOY_AGENT_HTTP_409"),
])
def test_only_well_formed_agent_error_codes_are_passed_on(agent_env, reported, expected):
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(Recorder([(409, {"ok": False, "error": reported})])).list_jobs()
    assert err.value.code == expected and TOKEN not in repr(err.value.__dict__)


@pytest.mark.parametrize("url,usable", [
    ("http://deploy-agent:8090", True),
    ("https://agent.example.test/base", True),
    ("ftp://deploy-agent:8090", False),
    ("file:///etc/passwd", False),
    ("http://user:pw@deploy-agent:8090", False),
    ("http://deploy-agent:8090/?x=1", False),
    ("deploy-agent:8090", False),
    ("http://127.0.0.1:8090", True),
    ("http://10.0.0.5:8090", True),
    ("http://[::1]:8090", True),
    ("http://100.81.85.120:8090", True),
    ("http://agent.example.test", False),
    ("http://8.8.8.8:8090", False),
])
def test_agent_url_must_be_plain_http_or_https(monkeypatch, url, usable):
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", url)
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_TOKEN", TOKEN)
    rec = Recorder([(200, {"ok": True, "items": []})])
    if usable:
        assert DeployAgentOtaClient(rec).list_jobs() == []
    else:
        with pytest.raises(DeployAgentError) as err:
            DeployAgentOtaClient(rec).list_jobs()
        assert err.value.code == "DEPLOY_AGENT_NOT_CONFIGURED" and rec.requests == []


def test_an_echoed_token_is_redacted_from_every_agent_field(agent_env):
    job = {"id": "j1", "status": "FAILED", "devices": [{"kiosk_id": "B81F", "status": "FAILED", "error": "auth " + TOKEN}]}
    rec = Recorder([(200, {"ok": True, "items": [job]}), (200, {"ok": True, "job": job})])
    client = DeployAgentOtaClient(rec)
    jobs, one = client.list_jobs(), client.get_job("j1")
    assert TOKEN not in json.dumps(jobs) + json.dumps(one)
    assert jobs[0]["devices"][0]["error"] == "auth [redacted]"


def test_a_json_escaped_token_is_redacted_too(agent_env):
    escaped = "".join(f"\\u{ord(c):04x}" for c in TOKEN)
    raw = ('{"ok":true,"items":[{"id":"j1","status":"FAILED","devices":[{"kiosk_id":"B81F","status":"FAILED","error":"x %s"}]}]}' % escaped).encode()
    assert TOKEN.encode() not in raw
    jobs = DeployAgentOtaClient(Recorder([(200, raw)])).list_jobs()
    assert TOKEN not in json.dumps(jobs) and jobs[0]["devices"][0]["error"] == "x [redacted]"
    err_raw = ('{"ok":false,"error":"%s"}' % escaped).encode()
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(Recorder([(409, err_raw)])).list_jobs()
    assert err.value.code == "DEPLOY_AGENT_HTTP_409" and TOKEN not in repr(err.value.__dict__)

# -- approval routes (mock Agent, mock DB; existing permission_required) --------------------
class FakeAgent:
    def __init__(self):
        self.jobs, self.uploads, self.cancelled, self.fail = [], [], [], None
        self.firmware = [{"id": "f0", "version": "5.6.18", "hardware_model": "ES3C28P", "sha256": "e1" * 32}]

    def _check(self):
        if self.fail:
            raise DeployAgentError(self.fail, 502)

    def list_firmware(self):
        self._check(); return list(self.firmware)

    def list_jobs(self):
        self._check(); return list(self.jobs)

    def get_job(self, job_id):
        self._check()
        job = next((j for j in self.jobs if j["id"] == job_id), None)
        if not job:
            raise DeployAgentError("NOT_FOUND", 404)
        return job

    def cancel_job(self, job_id):
        job = dict(self.get_job(job_id), status="CANCELLED")
        self.cancelled.append(job_id)
        return job

    def upload_and_create_job(self, raw, filename, ids):
        self._check()
        self.uploads.append((hashlib.sha256(raw).hexdigest(), list(ids)))
        job = {"id": "11111111-2222-3333-4444-555555555555", "status": "RUNNING", "version": "5.6.19",
               "devices": [{"kiosk_id": k, "status": "PENDING", "error": ""} for k in ids]}
        self.jobs.insert(0, job)
        return {"firmware": {"id": "f1", "version": "5.6.19"}, "job": job}


def device(kid, **over):
    row = {"kiosk_id": kid, "kiosk_name": "4", "display_number": 4, "hardware_model": "ES3C28P",
           "firmware_version": "5.6.18", "ota_capable": True, "online": True, "reason": "READY"}
    row.update(over)
    return row


# Canonical seed (rbac.py): manager has every ota.*, supervisor ota.view, operator none.
GRANTS = {"manager": {"ota.view", "ota.deploy", "ota.control"}, "supervisor": {"ota.view"}, "operator": set()}


@pytest.fixture
def world(monkeypatch):
    state = {"devices": [device("B81F"), device("C0FF", online=False), device("D00D", hardware_model="JC4827")],
             "audit": [], "agent": FakeAgent(), "instance": "VERIFIED"}
    monkeypatch.setattr(rbac_repo.RBACRepository, "has_permission",
                        lambda self, role, perm: str(role).lower() == "admin" or perm in GRANTS.get(str(role).lower(), set()))
    monkeypatch.setattr(firmware_ota, "local_inventory", lambda: [dict(d) for d in state["devices"]])
    monkeypatch.setattr(firmware_ota, "client", lambda: state["agent"])
    monkeypatch.setattr(firmware_ota, "_audit", lambda action, eid, cid, details: state["audit"].append({"action": action, "cid": cid, **details}))
    monkeypatch.setattr(firmware_ota.instance_identity, "current", lambda: {"instance_id": "i1", "state": state["instance"]})
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", "http://deploy-agent:8090")
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_TOKEN", TOKEN)
    monkeypatch.delenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", raising=False)
    monkeypatch.delenv("MESFLOW_FIRMWARE_OTA_MAX_TARGETS", raising=False)
    return state


def client_as(role):
    app = create_app()
    app.config.update(TESTING=True)
    c = app.test_client()
    if role:
        with c.session_transaction() as s:
            s.update(session_policy.session_fields_for_login(7, f"test-{role}", role))
    return c


def approve(c, ids=("B81F",), raw=None, headers=None, **form):
    data = {"firmware": (io.BytesIO(raw if raw is not None else make_zip()), "esp-kiosk-5.6.19.legacy-ota.zip"),
            "kiosk_ids": json.dumps(list(ids)), **form}
    return c.post("/api/firmware-ota/deployments", data=data, content_type="multipart/form-data", headers=headers or {})


CONFIRM = {"confirm_version": "5.6.19", "confirm_target_count": "1"}
JOB = "/api/firmware-ota/jobs/11111111-2222-3333-4444-555555555555"


def test_routes_use_existing_login_and_ota_permissions(world):
    assert client_as(None).get("/api/firmware-ota/overview").status_code == 401
    op = client_as("operator")
    assert op.get("/api/firmware-ota/overview").status_code == 403
    sup = client_as("supervisor")
    assert sup.get("/api/firmware-ota/overview").status_code == 200
    r = approve(sup, **CONFIRM)
    assert r.status_code == 403 and r.get_json()["permission"] == "ota.deploy"
    assert sup.post(JOB + "/cancel", json={}).status_code == 403
    assert client_as("admin").get("/api/firmware-ota/overview").status_code == 200
    assert world["agent"].uploads == [] and world["agent"].cancelled == []


def test_overview_merges_inventory_with_per_device_job_status(world):
    world["agent"].jobs = [{"id": "j2", "status": "RUNNING", "version": "5.6.19",
                            "devices": [{"kiosk_id": "B81F", "status": "FLASHING", "error": ""}]}]
    body = client_as("manager").get("/api/firmware-ota/overview").get_json()
    b81f = next(d for d in body["devices"] if d["kiosk_id"] == "B81F")
    assert b81f["ota_open_job"]["status"] == "FLASHING"
    assert body["config"] == {"agent_configured": True, "deploy_enabled": False, "max_targets": 1}
    assert TOKEN not in json.dumps(body)
    world["agent"].fail = "DEPLOY_AGENT_UNREACHABLE"
    body = client_as("manager").get("/api/firmware-ota/overview").get_json()
    assert body["agent_error"] == "DEPLOY_AGENT_UNREACHABLE" and len(body["devices"]) == 3


def test_dry_run_has_no_side_effects(world):
    r = approve(client_as("manager"), dry_run="1")
    assert r.status_code == 200 and r.get_json()["confirm"] == {"version": "5.6.19", "target_count": 1}
    assert world["agent"].uploads == [] and world["audit"] == []


def test_switch_off_by_default_refuses_and_audits(world):
    r = approve(client_as("manager"), **CONFIRM)
    assert r.status_code == 409 and r.get_json()["error"] == "OTA_DEPLOY_DISABLED"
    assert world["agent"].uploads == [] and [a["action"] for a in world["audit"]] == ["FIRMWARE_OTA_APPROVAL_REFUSED"]


def test_approval_creates_one_agent_job_and_audits(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    raw = make_zip()
    r = approve(client_as("manager"), raw=raw, **CONFIRM)
    body = r.get_json()
    assert r.status_code == 201 and body["audit_incomplete"] is False
    assert world["agent"].uploads == [(hashlib.sha256(raw).hexdigest(), ["B81F"])]
    assert [a["action"] for a in world["audit"]] == ["FIRMWARE_OTA_APPROVED", "FIRMWARE_OTA_JOB_CREATED"]
    assert {a["cid"] for a in world["audit"]} == {body["correlation_id"]}
    assert TOKEN not in json.dumps(world["audit"]) + json.dumps(body)


@pytest.mark.parametrize("ids,setup,reason", [
    (["C0FF"], None, "DEVICE_OFFLINE"),
    (["D00D"], None, "WRONG_HARDWARE"),
    (["NOPE"], None, "DEVICE_NOT_FOUND"),
    (["WEB-1"], None, "DEVICE_NOT_ESP_KIOSK"),
    (["B81F"], lambda w: w["devices"][0].update(firmware_version="5.6.19"), "VERSION_NOT_NEWER"),
    (["B81F"], lambda w: w["devices"][0].update(ota_capable=False), "DEVICE_NOT_OTA_CAPABLE"),
    (["B81F"], lambda w: w["agent"].jobs.append({"id": "j9", "status": "RUNNING", "devices": [{"kiosk_id": "B81F", "status": "PENDING"}]}), "OTA_ALREADY_RUNNING"),
])
def test_unsafe_targets_never_reach_the_agent(world, monkeypatch, ids, setup, reason):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    if setup:
        setup(world)
    r = approve(client_as("manager"), ids=ids, **CONFIRM)
    assert r.status_code == 409 and r.get_json()["refused"] == [{"kiosk_id": ids[0], "reason": reason}]
    assert world["agent"].uploads == []


@pytest.mark.parametrize("form,code", [
    ({"confirm_version": "5.6.18", "confirm_target_count": "1"}, "CONFIRMATION_MISMATCH"),
    ({}, "CONFIRMATION_MISMATCH"),
])
def test_typed_confirmation_is_required(world, monkeypatch, form, code):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    r = approve(client_as("manager"), **form)
    assert r.status_code == 400 and r.get_json()["error"] == code and world["agent"].uploads == []


def test_cap_bad_package_unverified_instance_and_cross_site(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    c = client_as("manager")
    world["devices"].append(device("E00E"))
    assert approve(c, ids=["B81F", "E00E"], confirm_version="5.6.19", confirm_target_count="2").get_json()["error"] == "TOO_MANY_TARGETS"
    assert approve(c, raw=make_zip(manifest={"sha256": "0" * 64}), **CONFIRM).get_json()["error"] == "APP_SHA256_MISMATCH"
    assert approve(c, headers={"Sec-Fetch-Site": "cross-site"}, **CONFIRM).status_code == 403
    world["instance"] = "UNVERIFIED_CLONE"
    assert approve(c, **CONFIRM).get_json()["error"] == "INSTANCE_UNVERIFIED"
    assert world["agent"].uploads == []


def test_agent_called_only_after_the_mandatory_audit_and_outcome_audit_is_best_effort(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")

    def broken(action, *a):
        if action == "FIRMWARE_OTA_APPROVED":
            raise RuntimeError("db down")
    monkeypatch.setattr(firmware_ota, "_audit", broken)
    assert approve(client_as("manager"), **CONFIRM).status_code == 500
    assert world["agent"].uploads == []

    def flaky(action, *a):
        if action == "FIRMWARE_OTA_JOB_CREATED":
            raise RuntimeError("db down")
    monkeypatch.setattr(firmware_ota, "_audit", flaky)
    r = approve(client_as("manager"), **CONFIRM)
    assert r.status_code == 201 and r.get_json()["audit_incomplete"] is True and len(world["agent"].uploads) == 1


def test_cancel_needs_control_json_and_is_audited(world):
    world["agent"].jobs = [{"id": "11111111-2222-3333-4444-555555555555", "status": "RUNNING", "devices": []}]
    c = client_as("manager")
    assert c.post(JOB + "/cancel", data="x=1", content_type="application/x-www-form-urlencoded").status_code == 403
    r = c.post(JOB + "/cancel", json={"reason": "QA stop"})
    assert r.status_code == 200 and r.get_json()["job"]["status"] == "CANCELLED"
    assert world["audit"][-1]["action"] == "FIRMWARE_OTA_JOB_CANCELLED" and world["audit"][-1]["note"] == "QA stop"
    assert c.get("/api/firmware-ota/jobs/not-a-job").status_code == 400


@pytest.mark.parametrize("value,expected", [("5.6.18", (5, 6, 18)), ("ESP32-KIOSK-5.6.18-KIMEX-INTEGRATED", (5, 6, 18)), ("", None)])
def test_device_version_parser(value, expected):
    assert firmware_ota._version_tuple(value) == expected


def test_page_is_registered_after_app_js_and_holds_no_agent_secret():
    from pathlib import Path
    web = Path(__file__).resolve().parents[1] / "app/mesflow/web"
    page, html = (web / "static/pages/firmware-ota.js").read_text(), (web / "templates/app.html").read_text()
    assert "registerPage('firmware-ota'" in page
    assert html.index("/static/app.js") < html.index("/static/pages/firmware-ota.js")
    for forbidden in ("/api/esp-ota", "Authorization", "MESFLOW_DEPLOY_AGENT_TOKEN'"):
        assert forbidden not in page
