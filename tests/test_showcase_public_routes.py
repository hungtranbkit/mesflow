"""Showcase boundary: public marketing + demo must stay isolated from MES writes."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "app/mesflow/web/app.py").read_text(encoding="utf-8")
WELCOME = (ROOT / "app/mesflow/web/templates/welcome.html").read_text(encoding="utf-8")
DEMO = (ROOT / "app/mesflow/web/templates/demo_showcase.html").read_text(encoding="utf-8")


def _route_block(route: str, next_route: str) -> str:
    start = APP.index(route)
    end = APP.index(next_route, start)
    return APP[start:end]


def test_welcome_and_demo_are_explicit_public_routes():
    block = _route_block("@app.get('/welcome')", "@app.get('/')")
    assert "@app.get('/demo')" in block
    assert "validate_and_touch" not in block
    assert "@admin_required" not in block
    assert "test_auto_login" not in block


def test_landing_puts_try_demo_above_the_fold_and_names_safety():
    assert 'href="/demo"' in WELCOME
    assert "Dùng thử demo" in WELCOME
    assert "không kết nối production" in WELCOME
    assert "không có thao tác ghi" in WELCOME or "Không gọi API ghi dữ liệu" in WELCOME


def test_demo_is_client_only_and_has_no_business_api_calls():
    lowered = DEMO.lower()
    assert "demo mode" in lowered
    assert "đặt lại demo" in lowered
    assert "bắt đầu tại đây" in lowered
    assert "fetch(" not in lowered
    assert "xmlhttprequest" not in lowered
    assert "/api/" not in lowered
    assert "database_url" not in lowered
    assert "auto-login" not in lowered
    assert "admin@" not in lowered


def test_demo_reset_only_resets_browser_session_state():
    assert "sessionStorage.removeItem('mesflow-demo-step')" in DEMO
    assert "sessionStorage.removeItem('mesflow-demo-scan')" in DEMO
    assert "localStorage" not in DEMO


def test_demo_has_customer_quick_tour_surfaces():
    for label in ("Tổng quan", "Kiosk flow", "Ngoại lệ", "Năng suất"):
        assert label in DEMO
    assert re.search(r"1/4.+Tổng quan", DEMO)


def test_landing_does_not_publish_unverified_contact_channels():
    from html.parser import HTMLParser

    class Links(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if tag == 'a':
                href = dict(attrs).get('href', '')
                assert href.startswith(('#', '/')), f'Contact link needs ownership evidence: {href}'

    Links().feed(WELCOME)


def test_landing_has_share_preview_and_favicon_assets():
    for marker in (
        'property="og:image" content="https://mesflow.net/static/landing/og-image.png"',
        'name="twitter:card" content="summary_large_image"',
        'rel="icon" href="/favicon.ico"',
        'rel="apple-touch-icon" href="/static/landing/apple-touch-icon.png"',
    ):
        assert marker in WELCOME
    landing = ROOT / "app/mesflow/web/static/landing"
    og = (landing / "og-image.png").read_bytes()
    assert og[:8] == b"\x89PNG\r\n\x1a\n"
    # IHDR width/height: 1200x630 share preview.
    assert int.from_bytes(og[16:20], "big") == 1200
    assert int.from_bytes(og[20:24], "big") == 630
    assert (landing / "favicon.ico").read_bytes()[:4] == b"\x00\x00\x01\x00"
    assert (landing / "favicon.svg").is_file()
    assert (landing / "apple-touch-icon.png").is_file()


def test_sitemap_and_favicon_routes_are_public_and_marketing_only():
    block = _route_block("@app.get('/welcome')", "@app.get('/')")
    assert "@app.get('/favicon.ico')" in block
    assert "@app.get('/sitemap.xml')" in block
    assert "https://mesflow.net/</loc>" in block
    assert "https://mesflow.net/demo</loc>" in block
    for private in ("/app</loc>", "/login</loc>", "/kiosk</loc>", "/reports</loc>"):
        assert private not in block


def test_landing_readiness_checklist_is_client_only_no_fake_contact():
    assert 'id="readiness-form"' in WELCOME
    assert 'id="readiness-copy"' in WELCOME
    assert "không gửi đi đâu" in WELCOME
    assert "navigator.clipboard.writeText" in WELCOME
    # No invented contact channel or pricing sneaks in with the checklist.
    for forbidden in ("mailto:", "tel:", "zalo.me", "bảng giá", "₫", "VNĐ"):
        assert forbidden not in WELCOME.lower() if forbidden.isalpha() else forbidden not in WELCOME


def test_landing_reports_link_warns_login_required():
    assert 'href="/reports">Tạo báo cáo (cần đăng nhập)</a>' in WELCOME


def test_demo_has_share_meta_and_mobile_table_scroll():
    assert 'rel="canonical" href="https://mesflow.net/demo"' in DEMO
    assert 'property="og:image"' in DEMO
    assert 'class="table-wrap"' in DEMO
    assert "aria-current" in DEMO
