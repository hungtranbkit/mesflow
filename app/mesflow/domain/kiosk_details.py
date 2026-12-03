"""Kiosk device details reported in the heartbeat (contract v1).

Everything here is pure: it turns an untrusted heartbeat body into a small,
bounded dict of values that are safe to persist, and it never invents a value.
A field that is missing or fails validation becomes ``None`` and the UI shows
"Không rõ". The caller decides whether the heartbeat was authenticated; this
module is only used on the authenticated path.

Heartbeat contract (optional, additive; old firmware simply omits it)::

    "details": {
      "v": 1,                      # schema version, required for the object
      "wifi_ssid": "Xuong-2",      # 1..32 bytes UTF-8, no control characters
      "mac": "84:C7:BB:79:39:6C",  # station-interface MAC
      "local_ip": "192.168.1.23",  # WiFi.localIP()
      "server_origin": "https://mes.example.vn",  # configured SERVER_BASE origin
      "reset_count": 12            # persistent boot counter
    }

The top-level ``ip``, ``uptime_seconds``, ``boot_reason`` and ``wifi_rssi``
fields that current firmware already sends are read as well. Secrets (Wi-Fi
password, kiosk token, device secret) are never part of the contract and are
never read from the body here.
"""
from __future__ import annotations

import ipaddress
import re
from typing import Any
from urllib.parse import urlsplit

DETAILS_SCHEMA_VERSION = 1
SSID_MAX_BYTES = 32
ORIGIN_MAX_LEN = 200
MAX_RESET_COUNT = 1_000_000_000
MAX_UPTIME_SECONDS = 10 * 365 * 24 * 3600

_MAC_RE = re.compile(r'^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$')
_CONTROL_RE = re.compile(r'[\x00-\x1f\x7f-\x9f]')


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


def from_heartbeat(body: dict[str, Any]) -> dict[str, Any]:
    """Bounded, validated details from an authenticated heartbeat body."""
    body = body if isinstance(body, dict) else {}
    details = body.get('details')
    details = details if isinstance(details, dict) else {}
    version = bounded_int(details.get('v'), 1, 32767) if details else None
    if version is None:
        details = {}
    return {
        'details_schema_version': version,
        'wifi_ssid': ssid(details.get('wifi_ssid')),
        'reported_mac': mac(details.get('mac')),
        'reported_local_ip': local_ip(details.get('local_ip') if 'local_ip' in details else body.get('ip')),
        'reported_server_origin': origin(details.get('server_origin')),
        'reset_count': bounded_int(details.get('reset_count'), 0, MAX_RESET_COUNT),
        'uptime_seconds': bounded_int(body.get('uptime_seconds'), 0, MAX_UPTIME_SECONDS),
        'wifi_rssi': bounded_int(body.get('wifi_rssi'), -127, 0),
    }


def observed_origin(scheme: str, host: str, forwarded_proto: str = '', trust_proxy: bool = True) -> str | None:
    """The origin the server itself saw the request addressed to: Host plus
    the scheme from a trusted proxy's X-Forwarded-Proto when present."""
    proto = (forwarded_proto or '').split(',')[0].strip().lower() if trust_proxy else ''
    if proto not in {'http', 'https'}:
        proto = (scheme or '').lower()
    return origin(f'{proto}://{host}') if host else None
