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
    fn = _block(APP, 'const reenrollKiosk=async(', 'const lockKiosk=async(')
    assert "/api/kiosk-management/${Number(identityId)}/status" in fn
    # PENDING only; the optional audit reason is the 'Cần duyệt lại' marker.
    assert "JSON.stringify(reason?{status:'PENDING',reason}:{status:'PENDING'})" in fn
    assert "status:'ACTIVE'" not in fn and '/approve' not in fn and 'd.token' not in fn  # never reveals or issues a token
    route = _block(WEB, "@bp.post('/kiosk-management/<int:identity_id>/status')", "@bp.post('/kiosk-management/<int:identity_id>/approve-enrollment')")
    assert "@roles_required('admin','manager')" in route and 'KIOSK_STATUS_CHANGE' in route


def test_ui_never_sets_status_active_via_status_route():
    for m in re.finditer(r"/status`,\{method:'POST',body:JSON\.stringify\(\{status:'([A-Z]+)'", APP):
        assert m.group(1) != 'ACTIVE'


def test_lock_button_uses_status_disabled():
    card = _block(APP, "document.getElementById('kmList').innerHTML", "document.querySelectorAll('[data-issue-token]')")
    assert 'data-lock-kiosk=' in card
    fn = _block(APP, 'const lockKiosk=async(', '// A kiosk writes to the real production record')
    assert "JSON.stringify({status:'DISABLED'})" in fn and "status:'ACTIVE'" not in fn


def test_issue_token_only_offered_for_browser_kiosks():
    # An ESP cannot consume a /kiosk?token= link; showing its token is pure exposure.
    card = _block(APP, "document.getElementById('kmList').innerHTML", "document.querySelectorAll('[data-issue-token]')")
    assert "${/^WEB-/i.test(x.device_uuid||'')?`<button class=\"btn mini\" type=\"button\" data-issue-token=" in card


def test_issue_token_comment_stays_with_its_function():
    i = APP.index('Issuing replaces any previous token')
    assert APP.index('const issueKioskToken=async(') - i < 400
