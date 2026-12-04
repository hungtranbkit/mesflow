#!/usr/bin/env python3
"""Resume offline_acceptance.py after its run1 crash (a TypeError in the harness's own log() call right
after the 16 offline STARTs). State already established in run1 (see run1.log) is rebuilt read-only
from the journal/DEV Main; the remaining phases run unchanged from the same source file."""
import json, sys, time
from pathlib import Path
SRC = Path(__file__).with_name('offline_acceptance.py').read_text()
head = SRC.split('# =============================================================== P0 baseline')[0]
tail = SRC[SRC.index("starts = sqlget(*[x for x in ids.values() if x])"):]
exec(head)
prev = [json.loads(l[5:].split(' ', 1)[1]) if False else l for l in open(sys.argv[2]).read().splitlines()]
note('resume.run1_crashed_in_harness_log_call_resuming', run1_log=sys.argv[2])
class _LazyAdmin:
    """Admin session opened only when first used (DEV Main is down during the offline phase)."""
    s = None
    def post(self, *a, **kw):
        if self.s is None:
            self.s = requests.Session()
            assert self.s.post(API + '/api/auth/login', json={'username': 'admin', 'password': ADMIN_PW}, timeout=10).ok
        return self.s.post(*a, **kw)
adm = _LazyAdmin()
class _LazyInt:
    v = None
    def __str__(self):
        if self.v is None:
            self.v = int(psql(f"SELECT id FROM stations WHERE code='{STN}'"))
        return str(self.v)
    def __int__(self):
        return int(str(self))
st_id = _LazyInt()
ev = lambda kind, src='USB_HID', **kw: {'event_id': str(uuid.uuid4()), 'event_type': kind, 'station_code': STN, 'source': src,
                                       'client_time': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), **kw}
prod_ff = ['953339', '']
J_PRE = {'count': 977, 'max_seq': 977, 'digest': '9eb8d11c879cd737'}
def probe():
    return kj(f'cd {RD} && python3 labtools.py probe', 60)
ACT_ID = sq(f"SELECT id FROM activations WHERE station_code='{STN}' AND status='ACTIVE'")[0][0]
rows = sq(f"SELECT event_id, employee_id FROM events WHERE activation_id={ACT_ID} AND event_type='START'")
doc = json.loads(sq("SELECT doc FROM snapshots ORDER BY version DESC LIMIT 1")[0][0])
emp_ids = {int(e['id']): int(e['employee_no'].rsplit('-', 1)[1]) for e in doc['employees']
           if e.get('employee_no', '').startswith(empno('')) and e['employee_no'].rsplit('-', 1)[1].isdigit()
           and 10 <= int(e['employee_no'].rsplit('-', 1)[1]) <= 25}
ids = {emp_ids[e]: eid for eid, e in rows if e in emp_ids}
def scan2(e, o, src='USB_HID', env=''):
    return ff('scan', e, src, env=env), ff('scan', o, src, env=env)
exec(tail)
