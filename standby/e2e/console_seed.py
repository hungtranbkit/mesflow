#!/usr/bin/env python3
"""DEV ONLY: seed a staged emergency incident on a throwaway Main (flag ON) for
the admin-console browser test. Synthetic data; prints JSON for the spec.
  console_seed.py <standby-api-url> <pg-container> <admin-password>"""
import hashlib
import json
import subprocess
import sys
import uuid
from datetime import datetime, timedelta, timezone

import requests

api, pg, pw = sys.argv[1].rstrip('/'), sys.argv[2], sys.argv[3]
sfx = uuid.uuid4().hex[:8]


def psql(sql):
    out = subprocess.run(['docker', 'exec', '-i', pg, 'psql', '-U', 'mesflow_test', '-d', 'mesflow_test', '-tAX', '-v',
                          'ON_ERROR_STOP=1', '-c', sql], capture_output=True, text=True, timeout=60, check=True)
    return out.stdout.strip().split()[0]


st = psql(f"INSERT INTO stations(code,name,workshop,production_line) VALUES('UI-{sfx}','UI','DEV','DEV') RETURNING id")
po = psql(f"INSERT INTO production_orders(code,product,planned_quantity,status) VALUES('UI-PO-{sfx}','DEV',1000,'IN_PROGRESS') RETURNING id")
part = psql(f"INSERT INTO parts(production_order_id,code,name) VALUES({po},'UI-P-{sfx}','DEV') RETURNING id")
op = psql(f"INSERT INTO operations(production_order_id,part_id,code,name,status,qr) VALUES({po},{part},'UI-OP-{sfx}','Cắt','IN_PROGRESS','WF|OP|UI-{sfx}') RETURNING id")
emps = [psql(f"INSERT INTO employees(employee_no,name,department,position,qr) VALUES('UI{sfx}{i}','NV {i}','DEV','W','WF|EMP|UI{sfx}{i}') RETURNING id") for i in (1, 2)]
adm = requests.Session()
assert adm.post(api + '/api/auth/login', json={'username': 'admin', 'password': pw}, timeout=10).ok
node = f'ui-{sfx}'
token = adm.post(api + '/api/standby/v1/admin/nodes', json={'node_id': node, 'name': 'UI laptop'}, timeout=10).json()['node']['token']
epoch = adm.post(api + '/api/standby/v1/admin/grants', json={'node_id': node, 'station_id': int(st)}, timeout=10).json()['grant']['epoch']
mgr, mpw = f'ui_mgr_{sfx}', f'Mgr-{sfx}-Pw!9'
assert adm.post(api + '/api/users', json={'username': mgr, 'display_name': 'UI manager', 'role': 'manager', 'password': mpw},
                timeout=10).status_code in (200, 201)
act_at = (datetime.now(timezone.utc) - timedelta(minutes=40)).isoformat()
events, seq = [], 0
for i, (emp, status, reasons) in enumerate(((emps[0], 'CONFIRMED_LOCAL', []), (emps[1], 'PROVISIONAL', ['SNAPSHOT_STALE']))):
    eid = str(uuid.uuid4())
    for kind in ('START', 'FINISH'):
        seq += 1
        e = eid if kind == 'START' else str(uuid.uuid4())
        events.append({'event_id': e, 'seq': seq, 'payload_hash': hashlib.sha256(f'{e}{kind}'.encode()).hexdigest(),
                       'row_hash': hashlib.sha256(f'row{seq}{e}'.encode()).hexdigest(), 'station_code': f'UI-{sfx}', 'epoch': epoch,
                       'activation': {'id': 1, 'activated_by': 'admin', 'role': 'admin', 'activated_at': act_at,
                                      'ownership': 'VERIFIED', 'mode': 'CONFIRMED', 'snapshot_version': 1,
                                      'main_probe': {'second_path': {'path': 'ADMIN_CONFIRMED', 'note': 'DEV seed'}}},
                       'event_type': kind, 'session_key': 'LS:' + eid, 'employee_id': int(emp), 'operation_id': int(op),
                       'good_qty': 4 if kind == 'FINISH' else 0, 'defect_qty': 0, 'rework_qty': 0, 'source': 'USB_HID',
                       'received_at': (datetime.now(timezone.utc) - timedelta(minutes=30 - 5 * seq)).isoformat(),
                       'client_time': '', 'local_status': status, 'reasons': reasons, 'evidence': {'snapshot_version': 1}})
r = requests.post(api + '/api/standby/v1/import', json={'node_id': node, 'events': events},
                  headers={'Authorization': 'Bearer ' + token}, timeout=30)
assert r.ok, r.text
print(json.dumps({'node': node, 'station': f'UI-{sfx}', 'manager': mgr, 'manager_pw': mpw, 'admin_pw': pw,
                  'staged': [x['state'] for x in r.json()['results']],
                  'event_ids': [x['event_id'] for x in r.json()['results']]}))
