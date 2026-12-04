"""Standby node configuration: a JSON file plus MESFLOW_STANDBY_* env overrides.

Secrets (the node token) live in their own 0600 file, never in config.json.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Config:
    data_dir: Path = Path('/var/lib/mesflow-standby')
    bind_host: str = '127.0.0.1'          # loopback only by default (browser on the same laptop)
    port: int = 8765
    main_base_url: str = ''               # e.g. https://mesflow.example; '' = snapshot sync disabled
    node_id: str = ''
    node_token_file: Path | None = None   # 0600 file with the token Main issued to this node
    site_id: str = ''                     # Main instance id the snapshots must name
    trusted_keys: dict[str, str] = field(default_factory=dict)   # key_id -> 32-byte public key hex
    revoked_key_ids: list[str] = field(default_factory=list)
    # Local caps on snapshot age, applied on top of the expiries Main signs.
    max_soft_age_s: int = 12 * 3600       # older -> new START is PROVISIONAL (SNAPSHOT_STALE)
    max_hard_age_s: int = 72 * 3600       # older -> START refused (cannot check QC/permission)
    min_free_mb: int = 200                # below this the journal refuses writes (fail closed)
    # A START this soon after activation may repeat work whose online ACK was
    # lost just before Main failed: flagged UNKNOWN_PRIOR_OUTCOME for review.
    unknown_prior_window_s: int = 15 * 60
    # F5 / #81 4.1: activation needs a recorded "second path" check (4G phone,
    # another machine, or an admin's confirmation) besides this node's own
    # probe. Fail closed by default; only an owner decision may turn it off.
    require_second_path: bool = True
    snapshot_poll_s: int = 300            # normal mode: read-only cache refresh period
    backup_dir: Path | None = None        # periodic online backup target while EMERGENCY
    backup_interval_s: int = 300
    activator_roles: tuple[str, ...] = ('supervisor', 'manager', 'admin')
    main_probe_timeout_s: float = 5.0
    tls_verify: bool = True

    @property
    def db_path(self) -> Path:
        return self.data_dir / 'standby.sqlite3'

    def node_token(self) -> str:
        if not self.node_token_file:
            return ''
        try:
            return self.node_token_file.read_text(encoding='utf-8').strip()
        except OSError:
            return ''


TRUE_WORDS, FALSE_WORDS = ('1', 'true', 'yes'), ('0', 'false', 'no')


def _strict_bool(key: str, value) -> bool:
    """Booleans are exact: anything but 1/true/yes or 0/false/no is a configuration error, so a typo
    (e.g. MESFLOW_STANDBY_REQUIRE_SECOND_PATH=on) stops the service instead of silently turning a
    safety check off (F5, QA #82 nit). Fail closed."""
    if isinstance(value, bool):
        return value
    word = str(value).strip().lower()
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise ValueError(f'invalid boolean for standby config {key!r}: {value!r} (use true/false)')


def load(path: str | os.PathLike | None = None) -> Config:
    raw: dict = {}
    path = path or os.environ.get('MESFLOW_STANDBY_CONFIG')
    if path and Path(path).exists():
        raw = json.loads(Path(path).read_text(encoding='utf-8'))
    for key in ('data_dir', 'bind_host', 'port', 'main_base_url', 'node_id', 'site_id', 'min_free_mb',
                'snapshot_poll_s', 'max_soft_age_s', 'max_hard_age_s', 'backup_dir', 'node_token_file',
                'unknown_prior_window_s', 'require_second_path'):
        env = os.environ.get('MESFLOW_STANDBY_' + key.upper())
        if env is not None:
            raw[key] = env
    cfg = Config()
    for key, value in raw.items():
        if not hasattr(cfg, key):
            raise ValueError(f'unknown standby config key: {key}')
        current = getattr(cfg, key)
        if key in ('data_dir', 'backup_dir', 'node_token_file'):
            value = Path(value) if value else None
        elif isinstance(current, bool):
            value = _strict_bool(key, value)
        elif isinstance(current, int):
            value = int(value)
        elif isinstance(current, float):
            value = float(value)
        elif isinstance(current, tuple):
            value = tuple(value)
        setattr(cfg, key, value)
    if cfg.bind_host not in ('127.0.0.1', '::1', 'localhost'):
        # Writes are authenticated by origin + loopback; a LAN bind needs the
        # TLS/ACL work tracked as backlog SB-P1-02, so refuse it for now.
        raise ValueError('bind_host must be loopback in this MVP (see backlog SB-P1-02)')
    return cfg
