"""Source contract: admin can revoke a hardware kiosk token and re-enroll it
from /kiosk-management (status -> PENDING), never PENDING -> ACTIVE (B8)."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'app/mesflow/web/static/app.js').read_text(encoding='utf-8')
WEB = (ROOT / 'app/mesflow/web/execution.py').read_text(encoding='utf-8')


def _block(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]


def test_reenroll_button_only_on_active_hardware_kiosks():
    card = _block(APP, "document.getElementById('kmList').innerHTML", "document.querySelectorAll('[data-issue-token]')")
    assert "x.status==='ACTIVE'&&!/^WEB-/i.test(x.device_uuid||'')?`<button class=\"btn mini danger\" type=\"button\" data-reenroll=" in card
    assert "document.querySelectorAll('[data-reenroll]').forEach(b=>b.onclick=e=>{e.stopPropagation();reenrollKiosk(b.dataset)})" in APP


def test_reenroll_uses_audited_status_route_with_pending_only():
    fn = _block(APP, 'const reenrollKiosk=async(', 'const issueKioskToken=async(')
    assert "/api/kiosk-management/${Number(identityId)}/status" in fn
    assert "JSON.stringify({status:'PENDING'})" in fn
    assert "status:'ACTIVE'" not in fn and '/approve' not in fn and 'd.token' not in fn  # never reveals or issues a token
    route = _block(WEB, "@bp.post('/kiosk-management/<int:identity_id>/status')", "@bp.post('/kiosk-management/<int:identity_id>/approve-enrollment')")
    assert "@roles_required('admin','manager')" in route and 'KIOSK_STATUS_CHANGE' in route


def test_ui_never_sets_status_active_via_status_route():
    for m in re.finditer(r"/status`,\{method:'POST',body:JSON\.stringify\(\{status:'([A-Z]+)'", APP):
        assert m.group(1) != 'ACTIVE'


def test_lock_button_uses_status_disabled():
    card = _block(APP, "document.getElementById('kmList').innerHTML", "document.querySelectorAll('[data-issue-token]')")
    assert 'data-lock-kiosk=' in card
    fn = _block(APP, 'const lockKiosk=async(', 'const issueKioskToken=async(')
    assert "JSON.stringify({status:'DISABLED'})" in fn and "status:'ACTIVE'" not in fn
