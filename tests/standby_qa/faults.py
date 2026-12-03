"""Fault injection helpers (DEV only, no root, no production).

* crash_after_acks: run captures in a child process, SIGKILL it after K
  ACKs were printed, so the parent can prove every ACKed event survived.
  This covers PROCESS crash. Power loss / kernel crash (page cache lost)
  needs the bench step E-11 (AC pull / VM hard reset); see the runbook.
* disk_full_child: cap the child's file size with RLIMIT_FSIZE (SIGXFSZ
  ignored, so writes fail with EFBIG like ENOSPC) and record which
  captures were ACKed and which raised.
* LostAck / Duplicate: wrap any callable so the server-side effect happens
  but the caller never sees the response, or the request is sent twice.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

TESTS_DIR = str(Path(__file__).resolve().parents[1])


class LostAck(Exception):
    """The request reached the server but the response was dropped."""


def lose_ack(fn: Callable[..., Any]) -> Callable[..., Any]:
    def wrapped(*a, **kw):
        fn(*a, **kw)  # effect happens server side
        raise LostAck(getattr(fn, '__name__', 'call'))
    return wrapped


def duplicate(fn: Callable[..., Any]) -> Callable[..., Any]:
    def wrapped(*a, **kw):
        fn(*a, **kw)
        return fn(*a, **kw)
    return wrapped


def _spawn(spec: str, db: str, mode: str, qrs: list[list[str]], extra: dict | None = None) -> subprocess.Popen:
    env = dict(os.environ, PYTHONPATH=TESTS_DIR + os.pathsep + os.environ.get('PYTHONPATH', ''),
               STANDBY_QA_CHILD_SPEC=spec, STANDBY_QA_DB=db, STANDBY_QA_MODE=mode,
               STANDBY_QA_QRS=json.dumps(qrs), STANDBY_QA_EXTRA=json.dumps(extra or {}))
    return subprocess.Popen([sys.executable, '-c', 'from standby_qa.faults import _child; _child()'],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def crash_after_acks(spec: str, db: str, qrs: list[list[str]], kill_after: int) -> list[str]:
    """Return the client_event_ids the child ACKed before it was SIGKILLed."""
    p = _spawn(spec, db, 'capture', qrs)
    acked: list[str] = []
    assert p.stdout is not None
    for line in p.stdout:
        if line.startswith('ACK '):
            acked.append(line.split()[1])
            if len(acked) >= kill_after:
                p.send_signal(signal.SIGKILL)
                break
    p.wait(timeout=30)
    if len(acked) < kill_after:
        raise AssertionError(f'child exited early: rc={p.returncode} stderr={p.stderr.read()[-2000:]}')
    return acked


def disk_full_child(spec: str, db: str, qrs: list[list[str]], slack_bytes: int = 48 * 1024) -> dict:
    p = _spawn(spec, db, 'diskfull', qrs, {'slack': slack_bytes})
    out, err = p.communicate(timeout=60)
    acked = [l.split()[1] for l in out.splitlines() if l.startswith('ACK ')]
    failed = [l[4:] for l in out.splitlines() if l.startswith('ERR ')]
    if p.returncode != 0:
        raise AssertionError(f'diskfull child rc={p.returncode}: {err[-2000:]}')
    return {'acked': acked, 'errors': failed}


def _open_child_store():
    import importlib
    spec = os.environ['STANDBY_QA_CHILD_SPEC']
    mod, _, attr = spec.partition(':')
    return getattr(importlib.import_module(mod), attr)(path=os.environ['STANDBY_QA_DB'])


def _child() -> None:  # runs in the subprocess
    import resource
    mode = os.environ['STANDBY_QA_MODE']
    qrs = json.loads(os.environ['STANDBY_QA_QRS'])
    store = _open_child_store()
    if mode == 'diskfull':
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        db = Path(os.environ['STANDBY_QA_DB'])
        files = []
        for c in db.parent.glob(db.name + '*'):   # the db file itself, -wal/-shm, or an implementation data dir
            files += [c] if c.is_file() else [x for x in c.rglob('*') if x.is_file()]
        sizes = [x.stat().st_size for x in files]
        limit = max(sizes + [0]) + int(json.loads(os.environ['STANDBY_QA_EXTRA'])['slack'])
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    errors = 0
    for emp_qr, op_qr in qrs:
        try:
            ack = store.start(emp_qr, op_qr)
        except Exception as exc:  # any raise == no ACK
            errors += 1
            print('ERR', type(exc).__name__, str(exc)[:120], flush=True)
            if mode == 'diskfull' and errors >= 3:
                break
            continue
        print('ACK', ack['client_event_id'], flush=True)
    if mode == 'capture':
        signal.pause()  # wait to be killed; never close cleanly
