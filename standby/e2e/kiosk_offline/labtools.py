#!/usr/bin/env python3
"""DEV ONLY helpers that run ON the kiosk laptop as the unprivileged user (no root, no NIC change).

  labtools.py blackhole PORT          listen on 127.0.0.1:PORT, accept, never answer (a "cable cut" Main)
  labtools.py probe                   the node's own read-only Main probe, with the installed code+config
  labtools.py sockwatch OUT SECONDS   sample every socket of the standby unit, the test Firefox and
                                      geckodriver; write each distinct (proc, proto, local, remote) once
  labtools.py sqlget EVENT_ID...      read-only: rows of the journal for these event ids
"""
import json, os, socket, sys, time, types
from pathlib import Path

HOME = Path.home()
DB = HOME / 'mesflow-standby-devtest/data/standby.sqlite3'
CG = Path('/sys/fs/cgroup/user.slice/user-%d.slice/user@%d.service/app.slice/mesflow-standby-devtest.service' % (os.getuid(), os.getuid()))


def blackhole(port):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('127.0.0.1', port)); s.listen(64)
    held = []
    while True:
        c, _ = s.accept(); held.append(c)            # keep it open, send nothing


def probe():
    sys.path.insert(0, str(HOME / 'mesflow-standby-devtest/current'))
    os.environ.setdefault('MESFLOW_STANDBY_CONFIG', str(HOME / 'mesflow-standby-devtest/etc/config.json'))
    from mesflow_standby import config, service
    cfg = config.load()
    t0 = time.time()
    r = service.StandbyService.probe_main(types.SimpleNamespace(http=service.HttpClient(cfg)))
    print(json.dumps({**r, 'seconds': round(time.time() - t0, 2), 'main_base_url': cfg.main_base_url}))


def _hex_addr(h):
    ip, port = h.split(':')
    b = bytes.fromhex(ip)
    if len(b) == 4:
        a = socket.inet_ntop(socket.AF_INET, b[::-1])
    else:
        a = socket.inet_ntop(socket.AF_INET6, b''.join(b[i:i + 4][::-1] for i in range(0, 16, 4)))
    return f'{a}:{int(port, 16)}'


def _pids():
    out = {}
    try:
        for p in (CG / 'cgroup.procs').read_text().split():
            out[int(p)] = 'standby-node'
    except OSError:
        pass
    for d in Path('/proc').iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / 'cmdline').read_bytes().replace(b'\0', b' ').decode('utf-8', 'replace')
        except OSError:
            continue
        if 'standby-acc-profile-20261204h' in cmd or ('firefox' in cmd and '-contentproc' in cmd and int(d.name) in _children_of_test_ff()):
            out[int(d.name)] = 'test-firefox'
        elif 'geckodriver' in cmd and '18744' in cmd:
            out[int(d.name)] = 'geckodriver'
    return out


_FF_CACHE = {'t': 0, 'set': set()}


def _children_of_test_ff():
    if time.time() - _FF_CACHE['t'] < 2:
        return _FF_CACHE['set']
    parents, kids = {}, set()
    for d in Path('/proc').iterdir():
        if d.name.isdigit():
            try:
                st = (d / 'stat').read_text().rsplit(')', 1)[1].split()
                parents[int(d.name)] = int(st[1])
            except (OSError, IndexError):
                pass
    roots = set()
    for pid in parents:
        try:
            if b'standby-acc-profile-20261204h' in Path(f'/proc/{pid}/cmdline').read_bytes():
                roots.add(pid)
        except OSError:
            pass
    for pid in parents:
        p, seen = pid, 0
        while p in parents and seen < 30:
            if p in roots:
                kids.add(pid); break
            p, seen = parents[p], seen + 1
    _FF_CACHE.update(t=time.time(), set=kids)
    return kids


def sockwatch(outp, seconds):
    seen, end = set(), time.time() + seconds
    f = open(outp, 'a', buffering=1)
    samples = 0
    while time.time() < end:
        samples += 1
        for pid, who in _pids().items():
            try:
                inodes = set()
                for fd in Path(f'/proc/{pid}/fd').iterdir():
                    t = os.readlink(fd)
                    if t.startswith('socket:['):
                        inodes.add(t[8:-1])
                if not inodes:
                    continue
                for proto in ('tcp', 'tcp6', 'udp', 'udp6'):
                    for line in Path(f'/proc/{pid}/net/{proto}').read_text().splitlines()[1:]:
                        c = line.split()
                        if c[9] in inodes:
                            key = (who, proto, _hex_addr(c[1]), _hex_addr(c[2]))
                            if key not in seen:
                                seen.add(key)
                                f.write(json.dumps({'at': time.time(), 'pid': pid, 'proc': who, 'proto': proto,
                                                    'local': key[2], 'remote': key[3]}) + '\n')
            except OSError:
                continue
        time.sleep(0.5)
    f.write(json.dumps({'done': True, 'samples': samples}) + '\n')


def sqlget(ids):
    import sqlite3
    c = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)
    q = 'SELECT event_id, seq, status, reasons, event_type, sync_state FROM events WHERE event_id IN (%s)' % ','.join('?' * len(ids))
    print(json.dumps(c.execute(q, ids).fetchall()))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'blackhole':
        blackhole(int(sys.argv[2]))
    elif cmd == 'probe':
        probe()
    elif cmd == 'sockwatch':
        sockwatch(sys.argv[2], float(sys.argv[3]))
    elif cmd == 'sqlget':
        sqlget(sys.argv[2:])
