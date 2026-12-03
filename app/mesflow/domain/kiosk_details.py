"""Kiosk device details reported in the heartbeat (ESP #64, contract v1).

Everything here is pure: it turns an untrusted heartbeat body into a small,
bounded dict of values that are safe to persist, and it never invents a value.
A field that is missing or fails validation becomes ``None`` and the UI shows
"Không rõ". Only the authenticated heartbeat path calls this; even then the
values are DEVICE-REPORTED and are never used for authorisation, binding or
OTA decisions.

Contract ``device_details_version: 1`` is FLAT (firmware PR
hungtranbkit/mesflow-esp32-kiosk#64), every key optional::

    device_details_version  1
    wifi_ssid               connected network only, <=32 bytes
    mac_address             AA:BB:CC:DD:EE:FF (STA MAC)
    device_uuid             must equal the authenticated identity
    server_origin           scheme://host[:port] the request was sent to
    boot_count              persistent boot counter, uint32
    reset_reason            POWERON|EXT-PIN|SW|PANIC|INT-WDT|TASK-WDT|
                            OTHER-WDT|DEEPSLEEP|BROWNOUT|SDIO|UNKNOWN
    abnormal_boot_streak    uint8

plus the keys every firmware already sends: ``ip``, ``wifi_rssi``,
``uptime_seconds`` and ``boot_reason``. There is no nested form: firmware
never shipped one. Older firmware without ``device_details_version`` still
reports ``ip``/``wifi_rssi``/``uptime_seconds``; the v1 keys are then NULL.
Secrets (Wi-Fi password, kiosk token, device secret) are never read here.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

DETAILS_SCHEMA_VERSION = 1
SSID_MAX_BYTES = 32
ORIGIN_MAX_LEN = 200
MAX_BOOT_COUNT = 4_294_967_295
RESET_REASONS = frozenset({'POWERON', 'EXT-PIN', 'SW', 'PANIC', 'INT-WDT', 'TASK-WDT', 'OTHER-WDT',
                           'DEEPSLEEP', 'BROWNOUT', 'SDIO', 'UNKNOWN'})
MAX_UPTIME_SECONDS = 10 * 365 * 24 * 3600

_MAC_RE = re.compile(r'^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$')
# C0/DEL/C1 controls, plus lone UTF-16 surrogates: JSON may carry "\ud800",
# which json.loads accepts but which cannot be encoded as UTF-8 (it would
# raise in ssid() or at the database instead of being stored as NULL).
_CONTROL_RE = re.compile(r'[\x00-\x1f\x7f-\x9f\ud800-\udfff]')


def bounded_int(value: Any, low: int, high: int) -> int | None:
    # bool is an int subclass; True must not become 1 dBm or 1 reset.
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, str) and re.fullmatch(r'-?\d{1,12}', value.strip()):
        value = int(value.strip())
    if not isinstance(value, int) or not low <= value <= high:
        return None
    return value


def ssid(value: Any) -> str | None:
    if not isinstance(value, str) or not value or _CONTROL_RE.search(value):
        return None
    if len(value.encode('utf-8')) > SSID_MAX_BYTES:
        return None
    return value


def mac(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip().upper().replace('-', ':')
    if not _MAC_RE.fullmatch(text) or text in {'00:00:00:00:00:00', 'FF:FF:FF:FF:FF:FF'}:
        return None
    return text


def local_ip(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) > 45:
        return None
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return None
    # ipaddress accepts an IPv6 zone ("fe80::1%<anything>") and echoes it
    # back verbatim, controls and lone surrogates included; a kiosk's LAN
    # address never needs one, so reject it rather than store raw text.
    if getattr(address, 'scope_id', None) is not None:
        return None
    if address.is_unspecified or address.is_multicast:
        return None
    return str(address)


def origin(value: Any) -> str | None:
    """Normalise a URL to scheme://host[:port]. Anything that is not a bare
    http(s) origin (credentials, query, fragment, a path other than '/') is
    rejected rather than trimmed, so a token pasted into a URL is never kept."""
    if not isinstance(value, str) or not value or len(value) > ORIGIN_MAX_LEN or _CONTROL_RE.search(value):
        return None
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in {'http', 'https'} or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None or parts.query or parts.fragment:
        return None
    if parts.path not in ('', '/'):
        return None
    host = parts.hostname.lower()
    if ':' in host:
        host = f'[{host}]'
    scheme = parts.scheme.lower()
    default_port = {'http': 80, 'https': 443}[scheme]
    return f'{scheme}://{host}' + (f':{port}' if port and port != default_port else '')


def classify_origin(value: str | None) -> str:
    """DEV, PROD or UNKNOWN for an origin. Heuristic and labelled as such in
    the UI: loopback, private or link-local addresses and .local/.lan/.internal
    names are DEV; https on a public name is PROD; anything else is UNKNOWN
    rather than guessed."""
    if not value:
        return 'UNKNOWN'
    parts = urlsplit(value)
    host = (parts.hostname or '').lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if address.is_loopback or address.is_private or address.is_link_local:
            return 'DEV'
        return 'UNKNOWN'
    if host == 'localhost' or host.endswith(('.local', '.lan', '.internal', '.localhost', '.test')) or '.' not in host:
        return 'DEV'
    if re.search(r'(^|[.-])(dev|test|staging|stg|qa|sandbox|demo)([.-]|$)', host):
        return 'DEV'
    if parts.scheme == 'https':
        return 'PROD'
    return 'UNKNOWN'


def reset_reason(value: Any) -> str | None:
    return value if isinstance(value, str) and value in RESET_REASONS else None


def from_heartbeat(body: dict[str, Any], identity_uuid: str | None = None) -> dict[str, Any]:
    """Bounded, validated details from an authenticated heartbeat body.

    When the body names a ``device_uuid`` that is not the authenticated
    identity, every v1 field is dropped (``uuid_mismatch`` is True): a token
    proves which kiosk is talking, so a body claiming to be another kiosk is
    not trusted for any device detail."""
    body = body if isinstance(body, dict) else {}
    version = bounded_int(body.get('device_details_version'), 1, 32767)
    claimed = body.get('device_uuid') if version is not None else None
    mismatch = bool(version is not None and identity_uuid and isinstance(claimed, str) and claimed.strip()
                    and claimed.strip() != str(identity_uuid))
    v1 = version is not None and not mismatch
    return {
        'details_schema_version': version if v1 else None,
        'wifi_ssid': ssid(body.get('wifi_ssid')) if v1 else None,
        'reported_mac': mac(body.get('mac_address')) if v1 else None,
        'reported_local_ip': local_ip(body.get('ip')) if not mismatch else None,
        'reported_server_origin': origin(body.get('server_origin')) if v1 else None,
        'boot_count': bounded_int(body.get('boot_count'), 0, MAX_BOOT_COUNT) if v1 else None,
        'reset_reason': reset_reason(body.get('reset_reason')) if v1 else None,
        'abnormal_boot_streak': bounded_int(body.get('abnormal_boot_streak'), 0, 255) if v1 else None,
        'uptime_seconds': bounded_int(body.get('uptime_seconds'), 0, MAX_UPTIME_SECONDS),
        'wifi_rssi': bounded_int(body.get('wifi_rssi'), -127, 0),
        'uuid_mismatch': mismatch,
    }


def observed_origin(scheme: str, host: str, forwarded_proto: str = '', trust_proxy: bool = True) -> str | None:
    """The origin the server itself saw the request addressed to: Host plus
    the scheme from a trusted proxy's X-Forwarded-Proto when present."""
    proto = (forwarded_proto or '').split(',')[0].strip().lower() if trust_proxy else ''
    if proto not in {'http', 'https'}:
        proto = (scheme or '').lower()
    return origin(f'{proto}://{host}') if host else None
