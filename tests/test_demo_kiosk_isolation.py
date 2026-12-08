"""/demo kiosk + Control Tower: static isolation and firmware-fidelity guards.

The page is public and must stay a pure client-side simulation: no network API,
no other origin, no persistent storage, and kiosk texts taken from the ESP32
firmware (mesflow-esp32-kiosk esp/mesflow_app.cpp) rather than invented.
"""
from pathlib import Path
import re

from jinja2 import Environment

ROOT = Path(__file__).resolve().parents[1]
DEMO = (ROOT / "app/mesflow/web/templates/demo_showcase.html").read_text(encoding="utf-8")


def test_template_compiles_and_only_interpolates_version():
    Environment().parse(DEMO)  # JS object literals must never contain "{{"
    assert re.findall(r"\{\{\s*([^}]*?)\s*\}\}", DEMO) == ["version"]
    assert "{%" not in DEMO and "{#" not in DEMO


def test_no_network_or_persistent_browser_state():
    lowered = DEMO.lower()
    for token in ("fetch(", "xmlhttprequest", "websocket", "eventsource", "sendbeacon", "import(",
                  "localstorage", "document.cookie", "indexeddb", "/api/", "http://", "https://", "//cdn"):
        assert token not in lowered, token
    refs = re.findall(r"""(?:src|href)=["']([^"']+)["']""", DEMO)
    assert set(refs) <= {"/static/ui.css?v={{ version }}", "/welcome"}, refs


def test_no_production_app_scripts_or_credentials():
    assert "<script src" not in DEMO  # reuse styles only, never app.js/api.js business logic
    for token in ("password", "token", "mesflow_user", "x-kiosk", "admin@", "database_url"):
        assert token not in DEMO.lower(), token


def test_kiosk_texts_and_keypad_follow_firmware():
    assert "[...'123456789*0#']" in DEMO  # keypadCalibrationKeys (app:469)
    for text in ("QUÉT THẺ NHÂN VIÊN", "Đưa mã vào máy quét", "QUÉT CÔNG ĐOẠN", "ĐANG LÀM", "SẢN PHẨM ĐẠT",
                 "SẢN PHẨM LỖI", "CÓ LỖI SỬA ĐƯỢC?", "LỖI SỬA ĐƯỢC", "XÁC NHẬN", "ĐÃ GHI NHẬN",
                 "QUÉT THẺ MỚI ĐỂ TIẾP TỤC", "QUET THE TRUOC", "* XÓA", "# TIẾP"):
        assert text in DEMO, text
    for colour in ("#05070b", "#0b1220", "#1e293b", "#3b82f6", "#60a5fa", "#94a3b8", "#22c55e", "#f43f5e"):
        assert colour in DEMO.lower(), colour  # firmware C_* palette (app:679-689)


def test_demo_data_is_labelled_synthetic():
    assert "PO-DEMO-" in DEMO and "dữ liệu mẫu" in DEMO.lower()
    assert not re.search(r"\bPO-\d{6}-\d{3}\b", DEMO)  # no real-format production PO codes
