"""Firmware & OTA admin integration (MESFlow -> Deploy Agent), mocked end to end.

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
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", "http://deploy-agent.test:8090/")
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
    assert req.full_url == "http://deploy-agent.test:8090/api/esp-ota/firmware"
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


# -- HTTP routes (mock Agent + mock DB) ---------------------------------------------------
class FakeAgent:
    def __init__(self):
        self.jobs = []
        self.firmware = [{"id": "f0", "version": "5.6.18", "hardware_model": "ES3C28P", "sha256": "e1" * 32}]
        self.uploads = []
        self.cancelled = []
        self.fail = None

    def _check(self):
        if self.fail:
            raise DeployAgentError(self.fail, 503)

    def list_firmware(self):
        self._check(); return list(self.firmware)

    def list_jobs(self):
        self._check(); return list(self.jobs)

    def get_job(self, job_id):
        self._check()
        for j in self.jobs:
            if j["id"] == job_id:
                return j
        raise DeployAgentError("NOT_FOUND", 404)

    def cancel_job(self, job_id):
        job = self.get_job(job_id)
        job["status"] = "CANCELLED"
        self.cancelled.append(job_id)
        return job

    def upload_and_create_job(self, raw, filename, ids):
        self._check()
        self.uploads.append((hashlib.sha256(raw).hexdigest(), filename, list(ids)))
        job = {"id": "11111111-2222-3333-4444-555555555555", "status": "RUNNING", "version": "5.6.19",
               "devices": [{"kiosk_id": k, "status": "PENDING", "error": ""} for k in ids]}
        self.jobs.insert(0, job)
        return {"firmware": {"id": "f1", "version": "5.6.19"}, "job": job}


def device(kid, **over):
    row = {"kiosk_id": kid, "kiosk_name": "4", "display_number": 4, "hardware_model": "ES3C28P",
           "hardware_profile": "es3c28p-n16r8-m910-gm65uart1", "firmware_version": "5.6.18",
           "firmware_build": "20261205.0001", "ota_capable": True, "online": True, "station_code": "S1",
           "ui_state": "READY", "health_state": "OK", "offline_queue_count": 0, "reason": "READY"}
    row.update(over)
    return row


@pytest.fixture
def world(monkeypatch):
    state = {"grants": {"admin": set(ALL_OTA), "manager": set(ALL_OTA), "supervisor": {"ota.view"}},
             "devices": [device("B81F"), device("C0FF", online=False), device("D00D", hardware_model="JC4827")],
             "audit": [], "agent": FakeAgent(), "instance": "VERIFIED"}
    monkeypatch.setattr(rbac_repo.RBACRepository, "has_explicit_grant",
                        lambda self, role, perm: perm in state["grants"].get(str(role).lower(), set()))
    monkeypatch.setattr(firmware_ota, "local_inventory", lambda: [dict(d) for d in state["devices"]])
    monkeypatch.setattr(firmware_ota, "client", lambda: state["agent"])
    monkeypatch.setattr(firmware_ota, "_audit",
                        lambda action, entity_id, cid, **kw: state["audit"].append({"action": action, "entity_id": entity_id, "cid": cid, **kw}))
    monkeypatch.setattr(firmware_ota.instance_identity, "current",
                        lambda: {"instance_id": "inst-1", "state": state["instance"]})
    monkeypatch.setenv("MESFLOW_DEPLOY_AGENT_OTA_URL", "http://deploy-agent.test:8090")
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


def deploy(c, ids=("B81F",), raw=None, headers=None, **form):
    data = {"firmware": (io.BytesIO(raw if raw is not None else make_zip()), "esp-kiosk-5.6.19.legacy-ota.zip"),
            "kiosk_ids": json.dumps(list(ids)), **form}
    return c.post("/api/firmware-ota/deployments", data=data, content_type="multipart/form-data", headers=headers or {})


ROUTES = [("GET", "/api/firmware-ota/overview"),
          ("GET", "/api/firmware-ota/jobs/11111111-2222-3333-4444-555555555555"),
          ("POST", "/api/firmware-ota/deployments"),
          ("POST", "/api/firmware-ota/jobs/11111111-2222-3333-4444-555555555555/cancel")]


def _call(c, method, path):
    return c.get(path) if method == "GET" else c.post(path, json={})


def test_every_route_requires_login(world):
    c = client_as(None)
    for method, path in ROUTES:
        assert _call(c, method, path).status_code == 401, path


@pytest.mark.parametrize("role", ["super_admin", "operator", "viewer", "qc"])
def test_roles_without_explicit_grants_are_refused_everywhere(world, role):
    # super_admin has a blanket bypass in permission_required(); OTA must not.
    c = client_as(role)
    for method, path in ROUTES:
        r = _call(c, method, path)
        assert r.status_code == 403 and r.get_json()["error"] == "FORBIDDEN", (role, path)
    assert world["agent"].uploads == [] and world["agent"].cancelled == []


def test_admin_is_refused_once_its_explicit_grant_is_revoked(world):
    world["grants"]["admin"] = set()
    assert client_as("admin").get("/api/firmware-ota/overview").status_code == 403


def test_view_only_role_cannot_deploy_or_cancel(world):
    c = client_as("supervisor")
    assert c.get("/api/firmware-ota/overview").status_code == 200
    r = deploy(c)
    assert r.status_code == 403 and set(r.get_json()["missing"]) == {"ota.firmware.manage", "ota.deploy"}
    assert _call(c, "POST", ROUTES[3][1]).status_code == 403


def test_overview_merges_inventory_with_per_device_job_status(world):
    world["agent"].jobs = [{"id": "j2", "status": "RUNNING", "version": "5.6.19",
                            "devices": [{"kiosk_id": "B81F", "status": "FLASHING", "error": "", "updated_at": 2.0}]},
                           {"id": "j1", "status": "SUCCESS", "version": "5.6.18",
                            "devices": [{"kiosk_id": "B81F", "status": "SUCCESS", "error": "", "updated_at": 1.0}]}]
    body = client_as("manager").get("/api/firmware-ota/overview").get_json()
    b81f = next(d for d in body["devices"] if d["kiosk_id"] == "B81F")
    assert b81f["ota_open_job"]["status"] == "FLASHING" and b81f["ota_last_job"]["job_id"] == "j2"
    assert body["config"] == {"agent_configured": True, "deploy_enabled": False, "max_targets": 1}
    assert body["firmware"][0]["version"] == "5.6.18"
    assert TOKEN not in json.dumps(body)


def test_overview_survives_an_unreachable_agent(world):
    world["agent"].fail = "DEPLOY_AGENT_UNREACHABLE"
    r = client_as("manager").get("/api/firmware-ota/overview")
    assert r.status_code == 200
    body = r.get_json()
    assert body["agent_error"] == "DEPLOY_AGENT_UNREACHABLE" and len(body["devices"]) == 3


def test_dry_run_validates_without_contacting_agent_upload_or_auditing(world):
    r = deploy(client_as("manager"), dry_run="1")
    body = r.get_json()
    assert r.status_code == 200 and body["dry_run"] is True
    assert body["package"]["version"] == "5.6.19" and body["targets"][0]["kiosk_id"] == "B81F"
    assert body["confirm"] == {"version": "5.6.19", "target_count": 1}
    assert world["agent"].uploads == [] and world["audit"] == []


def test_kill_switch_off_by_default_refuses_and_audits(world):
    r = deploy(client_as("manager"), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 409 and r.get_json()["error"] == "OTA_DEPLOY_DISABLED"
    assert world["agent"].uploads == []
    assert [a["action"] for a in world["audit"]] == ["FIRMWARE_OTA_DEPLOY_REFUSED"]
    assert world["audit"][0]["metadata"]["reason"] == "OTA_DEPLOY_DISABLED"


def test_enabled_deploy_creates_one_job_for_exact_targets_and_audits_both_ends(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    raw = make_zip()
    r = deploy(client_as("manager"), raw=raw, confirm_version="5.6.19", confirm_target_count="1")
    body = r.get_json()
    assert r.status_code == 201, body
    assert world["agent"].uploads == [(hashlib.sha256(raw).hexdigest(), "esp-kiosk-5.6.19.legacy-ota.zip", ["B81F"])]
    assert [a["action"] for a in world["audit"]] == ["FIRMWARE_OTA_DEPLOY_REQUESTED", "FIRMWARE_OTA_JOB_CREATED"]
    assert len({a["cid"] for a in world["audit"]}) == 1 and body["correlation_id"] == world["audit"][0]["cid"]
    assert world["audit"][0]["metadata"]["package"]["package_sha256"] == hashlib.sha256(raw).hexdigest()
    assert TOKEN not in json.dumps(world["audit"]) and TOKEN not in json.dumps(body)


@pytest.mark.parametrize("form", [
    {"confirm_version": "5.6.18", "confirm_target_count": "1"},
    {"confirm_version": "5.6.19", "confirm_target_count": "2"},
    {},
])
def test_wrong_confirmation_is_refused(world, monkeypatch, form):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    r = deploy(client_as("manager"), **form)
    assert r.status_code == 400 and r.get_json()["error"] == "CONFIRMATION_MISMATCH"
    assert world["agent"].uploads == []


@pytest.mark.parametrize("ids,setup,reason", [
    (["C0FF"], None, "DEVICE_OFFLINE"),
    (["D00D"], None, "WRONG_HARDWARE"),
    (["NOPE"], None, "DEVICE_NOT_FOUND"),
    (["WEB-1"], None, "DEVICE_NOT_ESP_KIOSK"),
    (["B81F"], lambda w: w["devices"][0].update(firmware_version="5.6.19"), "VERSION_NOT_NEWER"),
    (["B81F"], lambda w: w["devices"][0].update(firmware_version="6.0.0"), "VERSION_NOT_NEWER"),
    (["B81F"], lambda w: w["devices"][0].update(ota_capable=False), "DEVICE_NOT_OTA_CAPABLE"),
    (["B81F"], lambda w: w["devices"][0].update(hardware_model=""), "DEVICE_HARDWARE_UNKNOWN"),
    (["B81F"], lambda w: w["agent"].jobs.append({"id": "j9", "status": "RUNNING", "devices": [{"kiosk_id": "B81F", "status": "PENDING"}]}), "OTA_ALREADY_RUNNING"),
])
def test_unsafe_targets_are_refused_before_the_agent(world, monkeypatch, ids, setup, reason):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    if setup:
        setup(world)
    r = deploy(client_as("manager"), ids=ids, confirm_version="5.6.19", confirm_target_count="1")
    body = r.get_json()
    assert r.status_code == 409 and body["error"] == "TARGET_REFUSED"
    assert body["refused"] == [{"kiosk_id": ids[0], "reason": reason}]
    assert world["agent"].uploads == []
    assert world["audit"][-1]["action"] == "FIRMWARE_OTA_DEPLOY_REFUSED"


def test_target_cap_defaults_to_one_device(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    world["devices"].append(device("E00E"))
    r = deploy(client_as("manager"), ids=["B81F", "E00E"], confirm_version="5.6.19", confirm_target_count="2")
    assert r.status_code == 400 and r.get_json()["error"] == "TOO_MANY_TARGETS"
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_MAX_TARGETS", "2")
    r = deploy(client_as("manager"), ids=["B81F", "E00E"], confirm_version="5.6.19", confirm_target_count="2")
    assert r.status_code == 201
    assert world["agent"].uploads[0][2] == ["B81F", "E00E"]


def test_bad_package_never_reaches_the_agent(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    r = deploy(client_as("manager"), raw=make_zip(manifest={"sha256": "0" * 64}), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 400 and r.get_json()["error"] == "APP_SHA256_MISMATCH"
    assert world["agent"].uploads == []


def test_unverified_instance_cannot_deploy(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    world["instance"] = "MISMATCH"
    r = deploy(client_as("manager"), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 409 and r.get_json()["error"] == "INSTANCE_UNVERIFIED"
    assert world["agent"].uploads == []


def test_agent_failure_during_upload_is_audited(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    agent = world["agent"]
    original = agent.upload_and_create_job
    agent.upload_and_create_job = lambda *a: (_ for _ in ()).throw(DeployAgentError("VERSION_CONFLICT", 409))
    r = deploy(client_as("manager"), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 409 and r.get_json()["error"] == "VERSION_CONFLICT"
    assert [a["action"] for a in world["audit"]] == ["FIRMWARE_OTA_DEPLOY_REQUESTED", "FIRMWARE_OTA_DEPLOY_FAILED"]
    agent.upload_and_create_job = original


def test_cross_site_requests_are_refused(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    c = client_as("manager")
    r = deploy(c, headers={"Sec-Fetch-Site": "cross-site"}, confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 403 and r.get_json()["error"] == "CROSS_SITE_REQUEST_REFUSED"
    r = c.post(ROUTES[3][1], json={}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert world["agent"].uploads == [] and world["agent"].cancelled == []


def test_cancel_requires_control_grant_json_and_is_audited(world):
    world["agent"].jobs = [{"id": "11111111-2222-3333-4444-555555555555", "status": "RUNNING", "devices": []}]
    world["grants"]["manager"] = {"ota.view", "ota.deploy", "ota.firmware.manage"}
    c = client_as("manager")
    assert c.post(ROUTES[3][1], json={}).status_code == 403
    world["grants"]["manager"].add("ota.control")
    assert c.post(ROUTES[3][1], data="reason=x", content_type="application/x-www-form-urlencoded").status_code == 403
    r = c.post(ROUTES[3][1], json={"reason": "QA stop"})
    assert r.status_code == 200 and r.get_json()["job"]["status"] == "CANCELLED"
    assert world["audit"][-1]["action"] == "FIRMWARE_OTA_JOB_CANCELLED"
    assert world["audit"][-1]["metadata"] == {"note": "QA stop", "before_status": "RUNNING"}


def test_job_id_is_validated_before_any_agent_call(world):
    c = client_as("manager")
    assert c.get("/api/firmware-ota/jobs/..%2Fetc").status_code in (400, 404)
    assert c.get("/api/firmware-ota/jobs/not-a-job").status_code == 400


# -- static contracts ---------------------------------------------------------------------
def test_rbac_seed_grants_ota_to_admin_and_manager_only_for_deploy():
    grants = rbac_repo.ROLE_PERMISSIONS if hasattr(rbac_repo, "ROLE_PERMISSIONS") else None
    if grants is None:
        grants = next(v for k, v in vars(rbac_repo).items()
                      if isinstance(v, (list, tuple)) and v and isinstance(v[0], tuple) and len(v[0]) == 2 and ("admin", "ota.view") in v)
    pairs = set(grants)
    for perm in ALL_OTA:
        assert ("admin", perm) in pairs and ("manager", perm) in pairs
    assert ("super_admin", "ota.deploy") not in pairs
    assert ("supervisor", "ota.view") in pairs and ("supervisor", "ota.deploy") not in pairs


def test_ui_page_is_registered_gated_by_explicit_grant_and_never_holds_agent_secrets():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "app/mesflow/web"
    page = (root / "static/pages/firmware-ota.js").read_text()
    app_js = (root / "static/app.js").read_text()
    html = (root / "templates/app.html").read_text()
    assert "registerPage('firmware-ota'" in page
    assert "EXPLICIT_GRANT_PAGES={'firmware-ota':'ota.view'}" in app_js
    assert "page:'firmware-ota'" in app_js
    assert html.index("/static/app.js") < html.index("/static/pages/firmware-ota.js")
    for forbidden in ("MESFLOW_DEPLOY_AGENT_TOKEN'", "/api/esp-ota", "Authorization", "deploy.mesflow.net"):
        assert forbidden not in page
    assert "renderEspOta" not in app_js


# -- review fixes (PR #94 review round 1) ---------------------------------------------------
def test_html_401_from_a_proxy_is_still_an_auth_failure(agent_env):
    rec = Recorder([(401, b"<html><body>401 Authorization Required</body></html>")])
    with pytest.raises(DeployAgentError) as err:
        DeployAgentOtaClient(rec).list_jobs()
    assert err.value.code == "DEPLOY_AGENT_AUTH_FAILED"


def test_created_job_is_reported_even_if_the_follow_up_audit_fails(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")
    calls = []

    def flaky(action, entity_id, cid, **kw):
        calls.append(action)
        if action == "FIRMWARE_OTA_JOB_CREATED":
            raise RuntimeError("db down")

    monkeypatch.setattr(firmware_ota, "_audit", flaky)
    r = deploy(client_as("manager"), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 201 and r.get_json()["audit_incomplete"] is True
    assert calls == ["FIRMWARE_OTA_DEPLOY_REQUESTED", "FIRMWARE_OTA_JOB_CREATED"]
    assert len(world["agent"].uploads) == 1


def test_agent_is_never_called_when_the_requested_audit_cannot_be_written(world, monkeypatch):
    monkeypatch.setenv("MESFLOW_FIRMWARE_OTA_DEPLOY_ENABLED", "1")

    def broken(action, *a, **kw):
        if action == "FIRMWARE_OTA_DEPLOY_REQUESTED":
            raise RuntimeError("db down")

    monkeypatch.setattr(firmware_ota, "_audit", broken)
    r = deploy(client_as("manager"), confirm_version="5.6.19", confirm_target_count="1")
    assert r.status_code == 500
    assert world["agent"].uploads == []


@pytest.mark.parametrize("value,expected", [
    ("5.6.18", (5, 6, 18)), ("v5.6.18", (5, 6, 18)),
    ("ESP32-KIOSK-5.6.18-KIMEX-INTEGRATED", (5, 6, 18)), ("", None), ("unknown", None), ("1.2", None),
])
def test_device_version_parser(value, expected):
    assert firmware_ota._version_tuple(value) == expected
