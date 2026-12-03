"""Adapter contracts the scenarios are written against (route-agnostic).

Scenarios never name an HTTP route. A real implementation is bound by
writing an adapter that satisfies `LocalStore` (laptop side) or
`MainClient` (MESFlow Main side) and pointing the env vars below at it:

    STANDBY_QA_LOCAL_ADAPTER=package.module:factory
    STANDBY_QA_MAIN_ADAPTER=package.module:factory

Until a binding exists, `load_*` raise `PendingIntegration`, which the
integration tests turn into an explicit SKIP with reason
"PENDING_INTEGRATION" -- never a silent pass.
"""
from __future__ import annotations

import importlib
import json
import os
from pathlib import Path
from typing import Any, Callable, Protocol

CONTRACT_PATH = Path(__file__).with_name('contract.json')

# DEV-only test defaults (PR #81 §3.2). NOT production-approved thresholds.
DEV_THRESHOLDS = {'warn_age_s': 3600, 'block_start_age_s': 12 * 3600,
                  'unknown_prior_window_s': 15 * 60, 'duplicate_lookback_s': 30 * 60}


class PendingIntegration(Exception):
    """The implementation/contract this scenario needs is not pushed yet."""


class Refused(Exception):
    """A business refusal with a machine-readable reason code."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code = code


class LocalStore(Protocol):
    """Laptop standby/emergency store. ACK == the returned dict; any raise == no ACK."""

    def state(self) -> str: ...  # STANDBY | EMERGENCY | DRAINING | CLOSED
    def load_snapshot(self, snapshot: dict) -> dict: ...  # {'accepted': bool, 'reason': str}
    def snapshot_status(self) -> dict: ...  # {'version', 'age_s', 'status': FRESH|STALE|EXPIRED|NONE}
    def refresh(self, fetch: Callable[[str, str], dict]) -> dict: ...  # fetch(method, logical_op)
    def enable_emergency(self, actor: str, role: str, checklist: dict, reason: str) -> dict: ...
    def start(self, employee_qr: str, operation_qr: str, prior_unknown: bool = False) -> dict: ...
    def finish(self, session_key: str, good: int, defect: int = 0, rework: int = 0) -> dict: ...
    def drain(self, actor: str, role: str) -> dict: ...
    def observe_main_health(self, ok: bool) -> None: ...
    def export_events(self) -> list[dict]: ...
    def window(self) -> dict | None: ...
    def mark_handed_back(self, window_id: str, main_confirmation: dict) -> None: ...
    def close(self) -> None: ...


class MainClient(Protocol):
    def register_claim(self, window: dict) -> dict: ...
    def import_events(self, window_id: str, events: list[dict]) -> list[dict]: ...
    def manifest(self, window_id: str, seq_min: int, seq_max: int, count: int) -> dict: ...
    def reconcile(self, window_id: str) -> dict: ...
    def apply(self, window_id: str, approver: str, decisions: dict[str, str]) -> list[dict]: ...
    def handback(self, window_id: str, approver: str) -> dict: ...
    # legacy / fixture side-channel (DEV only)
    def direct_start(self, employee_id: int, operation_id: int, station: str, at: Any) -> dict: ...
    def sessions(self, employee_id: int) -> list[dict]: ...
    def set_qc_hold(self, operation_id: int, hold: bool = True) -> None: ...


def contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding='utf-8'))


def _load(env: str, kind: str) -> Callable[..., Any]:
    spec = os.environ.get(env, '').strip()
    if not spec:
        c = contract()
        raise PendingIntegration(
            f'PENDING_INTEGRATION: no {kind} binding ({env} unset); contract status='
            f"{c.get('status')!r}, observed implementation={c.get('observed_implementation')!r}")
    module, _, attr = spec.partition(':')
    return getattr(importlib.import_module(module), attr or 'factory')


def load_local_factory() -> Callable[..., LocalStore]:
    return _load('STANDBY_QA_LOCAL_ADAPTER', 'laptop LocalStore')


def load_main_factory() -> Callable[..., MainClient]:
    return _load('STANDBY_QA_MAIN_ADAPTER', 'Main client')
