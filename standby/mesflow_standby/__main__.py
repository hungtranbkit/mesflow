"""CLI: python -m mesflow_standby <command> [--config PATH]

  serve                 run the loopback service (systemd ExecStart)
  status                print status JSON
  verify                integrity + hash-chain check (exit 1 if broken)
  backup                write a verified online backup to backup_dir
  restore BACKUP        replace the journal with a verified backup (service stopped)
  refresh               fetch the signed snapshot once (read-only)
  upload | reconcile    import to Main / compare with Main
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import threading
from pathlib import Path

from . import config
from .journal import restore
from .service import StandbyService


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='mesflow_standby')
    ap.add_argument('command', choices=['serve', 'status', 'verify', 'backup', 'restore', 'refresh', 'upload', 'reconcile'])
    ap.add_argument('arg', nargs='?')
    ap.add_argument('--config')
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s %(message)s')
    cfg = config.load(a.config)
    if a.command == 'restore':
        if not a.arg:
            ap.error('restore needs the backup path')
        print(json.dumps(restore(Path(a.arg), cfg.db_path)))
        return 0
    svc = StandbyService(cfg)
    if a.command == 'serve':
        from .server import serve
        httpd = serve(svc)
        # shutdown() blocks until serve_forever() returns, so it must run on another
        # thread: called from the signal handler (main thread) it would deadlock.
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=httpd.shutdown, daemon=True).start())
        logging.getLogger('mesflow_standby').info('listening on http://%s:%s (node %s)', cfg.bind_host, cfg.port, cfg.node_id)
        try:
            httpd.serve_forever()
        finally:
            svc.journal.close()
        return 0
    out = {'status': svc.status, 'backup': svc.backup, 'refresh': svc.refresh_snapshot,
           'upload': svc.upload_all, 'reconcile': svc.reconcile,
           'verify': lambda: {'problem': svc.journal.verify(), 'read_only_reason': svc.journal.read_only_reason}}[a.command]()
    print(json.dumps(out, ensure_ascii=False, default=str, indent=2))
    if a.command == 'verify' and (out['problem'] or out['read_only_reason']):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
