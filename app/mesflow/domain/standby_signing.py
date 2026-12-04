"""Ed25519 signing for Local Standby snapshots (RFC 8032), dependency-free.

Why pure Python: the production image has no `cryptography` wheel, and the
admin decision for Local Standby is "minimise production change". Signing
happens once per snapshot request (seconds apart at most), so speed does not
matter; correctness is pinned by the RFC 8032 section 7.1 test vectors and a
cross-check against `cryptography` in tests/test_standby_signing_unit.py.

Only SIGNING lives here. The standby node verifies with its own copy of the
algorithm (standby/mesflow_standby/ed25519.py) or `cryptography` -- the two
sides deliberately share no code (ADR-002: an independent failure domain).
"""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Any

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P)
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    if x % 2:
        x = _P - x
    return x


_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = _xrecover(_BY)
_B = (_BX, _BY, 1, _BX * _BY % _P)          # extended coordinates (X, Y, Z, T)


def _add(p: tuple, q: tuple) -> tuple:
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = 2 * t1 * t2 * _D % _P
    d = 2 * z1 * z2 % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(s: int, p: tuple) -> tuple:
    q = (0, 1, 1, 0)
    while s:
        if s & 1:
            q = _add(q, p)
        p = _add(p, p)
        s >>= 1
    return q


def _encode(p: tuple) -> bytes:
    x, y, z, _t = p
    zi = pow(z, _P - 2, _P)
    x, y = x * zi % _P, y * zi % _P
    return (y | ((x & 1) << 255)).to_bytes(32, 'little')


def _h(data: bytes) -> int:
    return int.from_bytes(hashlib.sha512(data).digest(), 'little')


def _expand(seed: bytes) -> tuple[int, bytes]:
    if len(seed) != 32:
        raise ValueError('Ed25519 seed must be 32 bytes')
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], 'little')
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed: bytes) -> bytes:
    a, _prefix = _expand(seed)
    return _encode(_mul(a, _B))


def sign(seed: bytes, message: bytes) -> bytes:
    a, prefix = _expand(seed)
    pub = _encode(_mul(a, _B))
    r = _h(prefix + message) % _L
    rs = _encode(_mul(r, _B))
    k = _h(rs + pub + message) % _L
    s = (r + k * a) % _L
    return rs + s.to_bytes(32, 'little')


def canonical(payload: Any) -> bytes:
    """The exact bytes that are signed: sorted keys, no whitespace, UTF-8."""
    return json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), default=str).encode('utf-8')


def sign_document(seed: bytes, key_id: str, document: dict[str, Any]) -> dict[str, Any]:
    """Return `document` + key_id + sig, signing everything except `sig`."""
    body = {k: v for k, v in document.items() if k != 'sig'}
    body['key_id'] = key_id
    signature = sign(seed, canonical(body))
    return {**body, 'sig': base64.b64encode(signature).decode('ascii')}


def seed_from_hex(value: str) -> bytes:
    text = str(value or '').strip()
    if len(text) != 64:
        raise ValueError('MESFLOW_STANDBY_SIGNING_KEY must be 64 hex characters (32-byte Ed25519 seed)')
    return bytes.fromhex(text)
