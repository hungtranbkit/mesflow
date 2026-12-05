"""Firmware & OTA admin against PostgreSQL + the MOCK Deploy Agent (compose.test.yml).

Real: migrated schema, canonical RBAC seed (rbac_role_permissions), session
login, kiosk_identities/kiosk_status inventory, audit_logs, action_logs,
instance identity. Fake: only the Deploy Agent (tests/fixtures/mock_deploy_agent.py),
which has no device connection -- nothing here can update a real kiosk.

Synthetic kiosks only (FWOTA-<uuid>), cleaned up after each test.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import uuid
import zipfile

import pytest
import requests
from werkzeug.security import generate_password_hash

from conftest import BASE_URL

pytestmark = pytest.mark.postgres
MOCK = os.environ.get("MOCK_DEPLOY_AGENT_URL", "http://mock-deploy-agent:8090").rstrip("/")
STRICT_URL = os.environ.get("MESFLOW_STRICT_BASE_URL", "http://mesflow-test-api-strict:8080").rstrip("/")
AGENT_TOKEN = "test-mock-deploy-agent-token"
CTRL = {"X-Mock-Control": "1"}


# -- helpers ----------------------------------------------------------------------
def make_zip(version="5.6.19", hw="ES3C28P", build="20261205.0002.gtest", filler=b"\xff"):
    marker = f"MESFLOW_FW_IDENTITY:version={version};build={build};profile=es3c28p-n16r8-m910-gm65uart1;hw={hw};end".encode()
    app = bytes([0xE9]) + b"\x00" * 64 + marker + filler * 2048
    name = f"esp-kiosk-{version}-es3c28p-n16r8-m910-gm65uart1-app.bin"
    manifest = {"version": version, "hardware_model": hw, "filename": name, "size": len(app),
                "sha256": hashlib.sha256(app).hexdigest(), "build_id": build, "commit": "c" * 40,
                "profile_id": "es3c28p-n16r8-m910-gm65uart1", "artifact_type": "app"}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(name, app)
        z.writestr(f"esp-kiosk-{version}-es3c28p-n16r8-m910-gm65uart1.manifest.json", json.dumps(manifest))
    return buf.getvalue()


def mock_state():
    return requests.get(f"{MOCK}/__mock/state", headers=CTRL, timeout=10).json()


def mock_post(path, body=None):
    r = requests.post(f"{MOCK}/__mock/{path}", json=body or {}, headers=CTRL, timeout=10)
    assert r.status_code == 200, r.text
    return r.json()


def deploy(session, ids, raw=None, base=BASE_URL, **form):
    files = {"firmware": ("esp-kiosk-5.6.19-es3c28p.legacy-ota.zip", raw if raw is not None else make_zip(), "application/zip")}
    data = {"kiosk_ids": json.dumps(ids), **form}
    return session.post(f"{base}/api/firmware-ota/deployments", files=files, data=data, timeout=30)


def confirm(n=1, version="5.6.19"):
    return {"confirm_version": version, "confirm_target_count": str(n)}


def audit_rows(db, correlation_id):
    with db.cursor() as cur:
        cur.execute("SELECT * FROM audit_logs WHERE entity_type='firmware_ota' AND correlation_id=%s ORDER BY id", (correlation_id,))
        return cur.fetchall()


# -- fixtures ---------------------------------------------------------------------
@pytest.fixture(autouse=True)
def mock_agent():
    mock_post("reset")
    yield
    mock_post("reset")


@pytest.fixture()
def kiosks(db):
    made = []

    def make(online=True, ui_state="READY", **over):
        device = f"FWOTA-{uuid.uuid4()}"
        row = {"hardware_model": "ES3C28P", "hardware_profile": "es3c28p-n16r8-m910-gm65uart1",
               "firmware_version": "5.6.18", "firmware_build": "20261205.0001", "ota_capable": True, **over}
        with db.cursor() as cur:
            cur.execute("""INSERT INTO kiosk_identities(device_uuid,device_name,status,hardware_model,hardware_profile,
                           firmware_version,firmware_build,ota_capable,last_seen_at)
                           VALUES(%s,%s,'ACTIVE',%s,%s,%s,%s,%s,CURRENT_TIMESTAMP)""",
                        (device, "OTA test " + device[-4:], row["hardware_model"], row["hardware_profile"],
                         row["firmware_version"], row["firmware_build"], row["ota_capable"]))
            cur.execute("""INSERT INTO kiosk_status(device_uuid,ui_state,health_state,queue_size,last_heartbeat_at)
                           VALUES(%s,%s,'OK',0,CURRENT_TIMESTAMP - CASE WHEN %s THEN INTERVAL '0 seconds' ELSE INTERVAL '1 hour' END)""",
                        (device, ui_state, online))
        made.append(device)
        return device

    yield make
    with db.cursor() as cur:
        cur.execute("DELETE FROM kiosk_status WHERE device_uuid=ANY(%s)", (made,))
        cur.execute("DELETE FROM kiosk_identities WHERE device_uuid=ANY(%s)", (made,))


@pytest.fixture()
def login(db):
    made = []

    def as_role(role, base=BASE_URL):
        username = f"fwota-{role}-{uuid.uuid4().hex[:8]}"
        with db.cursor() as cur:
            cur.execute("INSERT INTO users(username,display_name,password_hash,role,active,must_change_password) "
                        "VALUES(%s,%s,%s,%s,TRUE,FALSE) RETURNING id",
                        (username, username, generate_password_hash("Test@123456"), role))
            made.append(cur.fetchone()["id"])
        s = requests.Session()
        r = s.post(f"{base}/api/auth/login", json={"username": username, "password": "Test@123456"}, timeout=10)
        assert r.status_code == 200, r.text
        return s

    yield as_role
    with db.cursor() as cur:
        cur.execute("DELETE FROM users WHERE id=ANY(%s)", (made,))


# -- RBAC against the real seed -----------------------------------------------------
def test_explicit_rbac_with_the_real_seed(login):
    admin, manager, supervisor = login("admin"), login("manager"), login("supervisor")
    super_admin, operator = login("super_admin"), login("operator")
    for s in (admin, manager, supervisor):
        assert s.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).status_code == 200
    for s in (super_admin, operator):
        r = s.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20)
        assert r.status_code == 403 and r.json()["permission"] == "ota.view"
    r = deploy(supervisor, ["X"], dry_run="1")
    assert r.status_code == 403 and set(r.json()["missing"]) == {"ota.firmware.manage", "ota.deploy"}
    perms = manager.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).json()["permissions"]
    assert perms == {"ota.view": True, "ota.firmware.manage": True, "ota.deploy": True, "ota.control": True}
    assert not any(c["path"].startswith("/api/esp-ota/upload") for c in mock_state()["calls"])


def test_revoking_admins_grant_takes_effect_without_restart(db, login):
    admin = login("admin")
    with db.cursor() as cur:
        cur.execute("DELETE FROM rbac_role_permissions WHERE role_code='admin' AND permission_code='ota.view'")
    try:
        assert admin.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).status_code == 403
    finally:
        with db.cursor() as cur:
            cur.execute("INSERT INTO rbac_role_permissions(role_code,permission_code) VALUES('admin','ota.view') ON CONFLICT DO NOTHING")
    assert admin.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).status_code == 200


def test_unauthenticated_is_refused():
    assert requests.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=10).status_code == 401


# -- inventory + Agent integration ------------------------------------------------------
def test_overview_reads_real_inventory_and_mock_agent_server_side(api, kiosks):
    ready, busy, offline = kiosks(), kiosks(ui_state="SCANNING"), kiosks(online=False)
    mock_post("reset")
    deploy(api, [ready], **confirm())  # seeds one firmware + job in the mock
    body = api.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).json()
    rows = {d["kiosk_id"]: d for d in body["devices"]}
    assert rows[ready]["reason"] == "READY" and rows[ready]["ota_open_job"]["status"] == "PENDING"
    assert rows[busy]["reason"] == "DEVICE_BUSY" and rows[offline]["reason"] == "OFFLINE"
    assert not any(k.upper().startswith("WEB-") for k in rows)
    assert body["config"] == {"agent_configured": True, "deploy_enabled": True, "max_targets": 2}
    assert body["firmware"] and "path" not in body["firmware"][0]
    calls = mock_state()["calls"]
    assert calls and all(c["auth_ok"] and c["client"] == "mesflow-firmware-ota" for c in calls)
    assert AGENT_TOKEN not in json.dumps(body)


# -- deploy flow --------------------------------------------------------------------------
def test_dry_run_is_side_effect_free(api, kiosks):
    device = kiosks()
    r = deploy(api, [device], dry_run="1")
    body = r.json()
    assert r.status_code == 200 and body["dry_run"] and body["targets"][0]["kiosk_id"] == device
    assert not any(c["path"] == "/api/esp-ota/upload" for c in mock_state()["calls"])


def test_dry_run_writes_no_audit_rows(api, kiosks, db):
    device = kiosks()
    with db.cursor() as cur:
        cur.execute("SELECT COALESCE(max(id),0) m FROM audit_logs")
        before = cur.fetchone()["m"]
    assert deploy(api, [device], dry_run="1").status_code == 200
    with db.cursor() as cur:
        cur.execute("SELECT count(*) n FROM audit_logs WHERE entity_type='firmware_ota' AND id>%s", (before,))
        assert cur.fetchone()["n"] == 0


def test_job_creation_end_to_end_with_audit_and_per_device_status(api, kiosks, db):
    device = kiosks()
    raw = make_zip()
    r = deploy(api, [device], raw=raw, **confirm())
    body = r.json()
    assert r.status_code == 201, body
    job_id, cid = body["job"]["id"], body["correlation_id"]

    upload = [c for c in mock_state()["calls"] if c["path"] == "/api/esp-ota/upload"]
    assert len(upload) == 1 and upload[0]["kiosk_ids"] == [device]
    assert upload[0]["upload_sha256"] == hashlib.sha256(raw).hexdigest()

    rows = audit_rows(db, cid)
    assert [x["action"] for x in rows] == ["FIRMWARE_OTA_DEPLOY_REQUESTED", "FIRMWARE_OTA_JOB_CREATED"]
    assert all(x["source"] == "ADMIN_WEB" and x["actor_username"] for x in rows)
    requested = json.loads(rows[0]["details_json"])
    assert requested["kiosk_ids"] == [device] and requested["package"]["package_sha256"] == hashlib.sha256(raw).hexdigest()
    assert requested["instance_id"]
    assert rows[1]["entity_id"] == job_id

    # The kiosk reports progress (simulated in the mock): MESFlow shows it per device.
    for status in ("DOWNLOADING", "FLASHING", "REBOOTING", "HEALTHCHECK"):
        mock_post("progress", {"job_id": job_id, "kiosk_id": device, "status": status})
        job = api.get(f"{BASE_URL}/api/firmware-ota/jobs/{job_id}", timeout=20).json()["job"]
        assert job["devices"][0]["status"] == status and job["status"] == "RUNNING"
    mock_post("progress", {"job_id": job_id, "kiosk_id": device, "status": "SUCCESS"})
    over = api.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20).json()
    row = next(d for d in over["devices"] if d["kiosk_id"] == device)
    assert row["ota_open_job"] is None and row["ota_last_job"]["status"] == "SUCCESS"
    assert next(j for j in over["jobs"] if j["id"] == job_id)["status"] == "SUCCESS"

    # No secret anywhere MESFlow persisted for these requests.
    with db.cursor() as cur:
        cur.execute("SELECT count(*) n FROM audit_logs WHERE details_json::text LIKE %s OR after_json::text LIKE %s",
                    (f"%{AGENT_TOKEN}%", f"%{AGENT_TOKEN}%"))
        assert cur.fetchone()["n"] == 0
        cur.execute("SELECT to_regclass('action_logs') t")
        if cur.fetchone()["t"]:
            cur.execute("SELECT count(*) n FROM action_logs WHERE request_json::text LIKE %s OR response_json::text LIKE %s",
                        (f"%{AGENT_TOKEN}%", f"%{AGENT_TOKEN}%"))
            assert cur.fetchone()["n"] == 0


def test_two_targets_within_cap_and_refusal_when_already_running(api, kiosks, db):
    a, b = kiosks(), kiosks()
    r = deploy(api, [a, b], **confirm(2))
    assert r.status_code == 201 and len(r.json()["job"]["devices"]) == 2
    r = deploy(api, [a], **confirm())
    body = r.json()
    assert r.status_code == 409 and body["refused"] == [{"kiosk_id": a, "reason": "OTA_ALREADY_RUNNING"}]
    assert [x["action"] for x in audit_rows(db, body["correlation_id"])] == ["FIRMWARE_OTA_DEPLOY_REFUSED"]
    assert len([c for c in mock_state()["calls"] if c["path"] == "/api/esp-ota/upload"]) == 1
    c = kiosks()
    r = deploy(api, [a, b, c], **confirm(3))
    assert r.status_code == 400 and r.json()["error"] == "TOO_MANY_TARGETS"


@pytest.mark.parametrize("make_kwargs,reason", [
    ({"online": False}, "DEVICE_OFFLINE"),
    ({"hardware_model": "JC4827"}, "WRONG_HARDWARE"),
    ({"firmware_version": "5.6.19"}, "VERSION_NOT_NEWER"),
    ({"ota_capable": False}, "DEVICE_NOT_OTA_CAPABLE"),
])
def test_unsafe_targets_never_reach_the_agent(api, kiosks, db, make_kwargs, reason):
    device = kiosks(**make_kwargs)
    r = deploy(api, [device], **confirm())
    body = r.json()
    assert r.status_code == 409 and body["refused"] == [{"kiosk_id": device, "reason": reason}]
    assert not any(c["path"] == "/api/esp-ota/upload" for c in mock_state()["calls"])
    rows = audit_rows(db, body["correlation_id"])
    assert len(rows) == 1 and json.loads(rows[0]["details_json"])["refused"][0]["reason"] == reason


def test_cancel_is_audited_and_reaches_the_agent(api, kiosks, db):
    device = kiosks()
    job_id = deploy(api, [device], **confirm()).json()["job"]["id"]
    r = api.post(f"{BASE_URL}/api/firmware-ota/jobs/{job_id}/cancel", json={"reason": "QA dừng"}, timeout=20)
    body = r.json()
    assert r.status_code == 200 and body["job"]["status"] == "CANCELLED"
    assert body["job"]["devices"][0] == {**body["job"]["devices"][0], "status": "FAILED", "error": "JOB_CANCELLED"}
    rows = audit_rows(db, body["correlation_id"])
    assert [x["action"] for x in rows] == ["FIRMWARE_OTA_JOB_CANCELLED"]
    assert json.loads(rows[0]["details_json"])["note"] == "QA dừng"


def test_agent_refusal_and_outage_are_reported_and_audited(api, kiosks, db):
    device = kiosks()
    first = deploy(api, [device], **confirm())
    assert first.status_code == 201
    mock_post("progress", {"job_id": first.json()["job"]["id"], "kiosk_id": device, "status": "SUCCESS"})
    # Same version, different binary: the Agent refuses (VERSION_CONFLICT) after MESFlow's gates passed.
    other = kiosks()
    r = deploy(api, [other], raw=make_zip(filler=b"\xee"), **confirm())
    body = r.json()
    assert r.status_code == 409 and body["error"] == "VERSION_CONFLICT" and body["source"] == "DEPLOY_AGENT"
    assert [x["action"] for x in audit_rows(db, body["correlation_id"])] == ["FIRMWARE_OTA_DEPLOY_REQUESTED", "FIRMWARE_OTA_DEPLOY_FAILED"]

    mock_post("fault", {"mode": "auth"})
    over = api.get(f"{BASE_URL}/api/firmware-ota/overview", timeout=20)
    assert over.status_code == 200 and over.json()["agent_error"] == "DEPLOY_AGENT_AUTH_FAILED"
    assert over.json()["devices"]
    r = deploy(api, [kiosks()], **confirm())
    assert r.status_code == 502 and r.json()["error"] == "DEPLOY_AGENT_AUTH_FAILED"
    mock_post("fault", {"mode": "down"})
    r = api.get(f"{BASE_URL}/api/firmware-ota/jobs/{first.json()['job']['id']}", timeout=20)
    assert r.status_code == 502 and AGENT_TOKEN not in r.text


def test_cross_site_mutation_is_refused(api, kiosks):
    device = kiosks()
    r = api.post(f"{BASE_URL}/api/firmware-ota/deployments", headers={"Origin": "https://evil.example"},
                 files={"firmware": ("x.zip", make_zip(), "application/zip")},
                 data={"kiosk_ids": json.dumps([device]), **confirm()}, timeout=20)
    assert r.status_code == 403
    assert not any(c["path"] == "/api/esp-ota/upload" for c in mock_state()["calls"])


def test_production_defaults_on_the_strict_api_are_inert(login, kiosks):
    s = login("admin", base=STRICT_URL)
    body = s.get(f"{STRICT_URL}/api/firmware-ota/overview", timeout=20).json()
    assert body["config"] == {"agent_configured": False, "deploy_enabled": False, "max_targets": 1}
    assert body["agent_error"] == "DEPLOY_AGENT_NOT_CONFIGURED"
    r = deploy(s, [kiosks()], base=STRICT_URL, **confirm())
    assert r.status_code in (409, 503) and r.json()["error"] in ("OTA_DEPLOY_DISABLED", "DEPLOY_AGENT_NOT_CONFIGURED")
    assert mock_state()["calls"] == []


def test_real_size_package_through_the_full_stack(api, kiosks):
    """Real 5.6.19 apps are ~1.5 MB: body limits and multipart forwarding must hold."""
    device = kiosks()
    raw = make_zip(filler=b"\xa5" * 740)  # app ~1.5 MB
    assert len(raw) > 1_400_000
    assert deploy(api, [device], raw=raw, dry_run="1").status_code == 200
    r = deploy(api, [device], raw=raw, **confirm())
    assert r.status_code == 201, r.text
    upload = [c for c in mock_state()["calls"] if c["path"] == "/api/esp-ota/upload"][0]
    assert upload["upload_sha256"] == hashlib.sha256(raw).hexdigest()
