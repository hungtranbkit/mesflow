#!/usr/bin/env python3
"""Serve the standby kiosk page with a signed DEV snapshot and Main unreachable
(for browser tests). Test key + synthetic data only.  ui_harness.py PORT DATA_DIR"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / 'tests'))
from conftest import NODE, PUB, SITE, make_snapshot  # noqa: E402

from mesflow_standby.config import Config  # noqa: E402
from mesflow_standby.server import serve  # noqa: E402
from mesflow_standby.service import StandbyService  # noqa: E402
import time  # noqa: E402

port, data = int(sys.argv[1]), Path(sys.argv[2])
cfg = Config(data_dir=data, port=port, node_id=NODE, site_id=SITE, trusted_keys={'k1': PUB}, min_free_mb=0,
             main_base_url='http://127.0.0.1:9', main_probe_timeout_s=1)     # port 9 = discard: Main "down"
svc = StandbyService(cfg)
now = time.time()
print(svc.accept_snapshot(make_snapshot(version=int(now * 1000), issued=now - 60)), flush=True)
httpd = serve(svc, background=False)
print(f'READY http://127.0.0.1:{port}', flush=True)
httpd.serve_forever()
