#!/usr/bin/env python3
"""DEV ONLY - drives a HEADLESS Firefox with a DEDICATED throwaway profile against the Local Standby
page on THIS laptop's loopback (http://127.0.0.1:8765/). Stdlib only (WebDriver over urllib).

Network isolation of the browser (no root, no NIC change): the profile forces every non-loopback
request through a local "sink" proxy that only LOGS the attempt and refuses it, and disables DNS,
so the browser cannot reach any network but loopback; the sink log is the proof of what it tried.
It never touches the production kiosk Firefox profile (mesflow-kiosk-profile) or its process.

  ffdrive.py start            sink + geckodriver + browser session (profile persists between starts)
  ffdrive.py open             navigate to the standby page
  ffdrive.py state            JSON: visible view, badge, results, outbox, toast, resource URLs
  ffdrive.py scan VALUE [SRC] type VALUE + Enter into #scanInput (the page's own scan handler)
  ffdrive.py activate JSON    fill and submit the activation form (JSON: username,pin,reason,second_path,note)
  ffdrive.py finish EMP_NO G D R click "Kết thúc" on the open session of EMP_NO, submit quantities
  ffdrive.py shot NAME        screenshot to OUT/NAME.png
  ffdrive.py quit             close the browser (profile kept), stop geckodriver
  ffdrive.py stop             quit + stop the sink
Prints JSON; never prints PINs.
"""
import base64, json, os, signal, socket, subprocess, sys, threading, time, urllib.request
from pathlib import Path

BASE = Path(os.environ.get('ACC_DIR', str(Path.home() / 'mesflow-standby-devtest/acc-20261204h')))
PROFILE = Path.home() / 'snap/firefox/common/standby-acc-profile-20261204h'   # dedicated, not the kiosk profile
OUT = BASE / 'shots'
STATE = BASE / 'ffdrive.json'
SINK_PORT, WD_PORT, PAGE = 18799, 18744, 'http://127.0.0.1:8765/'
WD = f'http://127.0.0.1:{WD_PORT}'
PREFS = {
    'network.proxy.type': 1, 'network.proxy.http': '127.0.0.1', 'network.proxy.http_port': SINK_PORT,
    'network.proxy.ssl': '127.0.0.1', 'network.proxy.ssl_port': SINK_PORT, 'network.proxy.socks': '127.0.0.1',
    'network.proxy.socks_port': SINK_PORT, 'network.proxy.socks_remote_dns': True, 'network.proxy.share_proxy_settings': False,
    'network.proxy.no_proxies_on': '127.0.0.1', 'network.proxy.allow_hijacking_localhost': False,
    'network.dns.disabled': True, 'network.trr.mode': 5, 'network.dns.disablePrefetch': True, 'network.prefetch-next': False,
    'network.http.speculative-parallel-limit': 0, 'network.connectivity-service.enabled': False,
    'network.captive-portal-service.enabled': False, 'media.peerconnection.enabled': False,
    'app.update.auto': False, 'app.update.checkInstallTime': False, 'extensions.update.enabled': False,
    'browser.safebrowsing.malware.enabled': False, 'browser.safebrowsing.phishing.enabled': False,
    'browser.safebrowsing.downloads.enabled': False, 'datareporting.healthreport.uploadEnabled': False,
    'datareporting.policy.dataSubmissionEnabled': False, 'toolkit.telemetry.enabled': False,
    'browser.newtabpage.enabled': False, 'browser.startup.homepage': 'about:blank', 'browser.startup.page': 0,
    'geo.enabled': False, 'browser.region.network.url': '', 'browser.search.geoip.url': '',
    'services.settings.server': f'http://127.0.0.1:{SINK_PORT}/remote-settings-blocked',
}


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, default=str), flush=True)


# ------------------------------------------------------------------ sink proxy (logs + refuses)
def sink_main():
    log = open(BASE / 'sink.log', 'a', buffering=1)
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('127.0.0.1', SINK_PORT)); srv.listen(64)
    def handle(c, addr):
        try:
            c.settimeout(3)
            first = c.recv(2048).split(b'\r\n', 1)[0][:300]
            log.write(json.dumps({'at': time.time(), 'first_line': first.decode('latin-1')}) + '\n')
            c.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n')
        except OSError:
            pass
        finally:
            c.close()
    while True:
        c, a = srv.accept()
        threading.Thread(target=handle, args=(c, a), daemon=True).start()


# ------------------------------------------------------------------ WebDriver (stdlib)
def wd(method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(WD + path, data=data, method=method, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read() or b'{}').get('value')
    except urllib.error.HTTPError as e:
        raise RuntimeError(e.read()[:400].decode('utf-8', 'replace')) from None


def sid():
    return json.loads(STATE.read_text())['session']


def js(script, *args):
    return wd('POST', f'/session/{sid()}/execute/sync', {'script': script, 'args': list(args)})


def el(css):
    v = wd('POST', f'/session/{sid()}/element', {'using': 'css selector', 'value': css})
    return next(iter(v.values()))


def keys(css, text):
    wd('POST', f'/session/{sid()}/element/{el(css)}/value', {'text': text})


def click(css):
    wd('POST', f'/session/{sid()}/element/{el(css)}/click', {})


STATE_JS = r"""
const vis = id => { const n = document.getElementById(id); return !!n && !n.hidden; };
const L = k => { try { return JSON.parse(localStorage.getItem(k) || '[]'); } catch (_) { return []; } };
return {
  url: location.href,
  view: ['normalView','emergencyView','frozenView','handbackView'].filter(vis),
  badge: (document.getElementById('modeBadge')||{}).textContent,
  snap: (document.getElementById('snapInfo')||{}).textContent,
  journal: (document.getElementById('journalInfo')||{}).textContent,
  toast: (document.getElementById('toast')||{}).textContent,
  step: (document.getElementById('stepTitle')||{}).textContent,
  outbox: L('mesflow.standby.outbox.v1').map(b => ({event_id: b.event_id, type: b.event_type})),
  results: L('mesflow.standby.results.v1'),
  sessions: [...document.querySelectorAll('#sessions li')].map(li => li.textContent),
  resources: performance.getEntriesByType('resource').map(r => r.name).concat([location.href]),
};"""


def state():
    return js(STATE_JS)


def wait(pred, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = state()
        if pred(s):
            return s
        time.sleep(0.25)
    return state()


def main():
    cmd, args = sys.argv[1], sys.argv[2:]
    BASE.mkdir(parents=True, exist_ok=True); OUT.mkdir(exist_ok=True)
    if cmd == 'sink':
        return sink_main()
    if cmd == 'start':
        st = json.loads(STATE.read_text()) if STATE.exists() else {}
        if not st.get('sink_pid'):
            p = subprocess.Popen([sys.executable, __file__, 'sink'], stdout=subprocess.DEVNULL, stderr=open(BASE / 'sink.err', 'a'),
                                 start_new_session=True)
            st['sink_pid'] = p.pid
        PROFILE.mkdir(parents=True, exist_ok=True)
        (PROFILE / 'user.js').write_text(''.join(f'user_pref({json.dumps(k)}, {json.dumps(v)});\n' for k, v in PREFS.items()))
        g = subprocess.Popen(['/snap/bin/geckodriver', '--host', '127.0.0.1', '--port', str(WD_PORT)], stdout=open(BASE / 'geckodriver.log', 'a'),
                             stderr=subprocess.STDOUT, start_new_session=True, env={**os.environ, 'MOZ_HEADLESS': '1'})
        st['gecko_pid'] = g.pid
        for _ in range(60):
            try:
                urllib.request.urlopen(WD + '/status', timeout=2); break
            except OSError:
                time.sleep(0.5)
        v = wd('POST', '/session', {'capabilities': {'alwaysMatch': {'browserName': 'firefox', 'moz:firefoxOptions': {
            'args': ['-headless', '-profile', str(PROFILE)], 'prefs': PREFS}}}}, timeout=120)
        st['session'] = v['sessionId']; st['started_at'] = time.time()
        STATE.write_text(json.dumps(st))
        wd('POST', f"/session/{st['session']}/window/rect", {'width': 1366, 'height': 900})
        return out({'ok': True, 'browser': v['capabilities'].get('browserVersion'), 'profile': str(PROFILE),
                    'proxy_sink': SINK_PORT, 'dns_disabled': True})
    if cmd == 'open':
        wd('POST', f'/session/{sid()}/url', {'url': PAGE})
        return out(wait(lambda s: s['view'], 20))
    if cmd == 'state':
        return out(state())
    if cmd == 'scan':
        value, src = args[0], (args[1] if len(args) > 1 else 'USB_HID')
        js("document.getElementById('sourceSel').value = arguments[0];", src)
        n0 = len(state()['results'])
        keys('#scanInput', value + '')            # characters then Enter, like a keyboard-wedge scanner
        wait_for = float(os.environ.get('WAIT_RESULT', '10'))
        s = wait(lambda s: len(s['results']) > n0 or 'Quét tem' in (s['step'] or ''), wait_for)
        return out({'step': s['step'], 'toast': s['toast'], 'outbox': s['outbox'],
                    'last': s['results'][0] if len(s['results']) > n0 else None})
    if cmd == 'activate':
        a = json.loads(args[0])
        js("document.getElementById('activateBox').open = true;")
        for name, key in (('username', 'username'), ('pin', 'pin'), ('reason', 'reason'), ('second_path_note', 'note')):
            keys(f'#activateForm [name="{name}"]', a[key])
        js("document.querySelector('#activateForm [name=second_path]').value = arguments[0];", a['second_path'])
        click('#activateForm [name="confirmed"]')
        t0 = time.time()
        click('#activateForm button[type="submit"]')
        s = wait(lambda s: 'emergencyView' in s['view'] or (s['toast'] and 'kích hoạt' not in s['toast'].lower()), 30)
        return out({'view': s['view'], 'badge': s['badge'], 'toast': s['toast'], 'seconds': round(time.time() - t0, 2)})
    if cmd == 'finish':
        emp_no, g, d, r = args[0], args[1], args[2], args[3]
        n0 = len(state()['results'])
        hit = js("const li=[...document.querySelectorAll('#sessions li')].find(l => l.textContent.startsWith(arguments[0] + ' '));"
                 "if (!li) return false; li.querySelector('button').click(); return true;", emp_no)
        if not hit:
            return out({'error': 'SESSION_ROW_NOT_FOUND', 'emp_no': emp_no})
        for name, v in (('good_qty', g), ('defect_qty', d), ('rework_qty', r)):
            js(f"document.querySelector('#finishForm [name={name}]').value = arguments[0];", v)
        click('#finishForm button[type="submit"]')
        s = wait(lambda s: len(s['results']) > n0, float(os.environ.get('WAIT_RESULT', '10')))
        return out({'toast': s['toast'], 'outbox': s['outbox'], 'last': s['results'][0] if len(s['results']) > n0 else None})
    if cmd == 'clickop':                            # clickop VIEW OP OUT_ID SECONDS: press a page button, read its output box
        view, op, out_id, secs = args[0], args[1], args[2], float(args[3])
        js("document.querySelector('#' + arguments[0] + ' button[data-op=\"' + arguments[1] + '\"]').click();", view, op)
        time.sleep(secs)
        return out({'out': js("return document.getElementById(arguments[0]).textContent;", out_id)})
    if cmd == 'shot':
        png = wd('GET', f'/session/{sid()}/screenshot')
        p = OUT / (args[0] + '.png'); p.write_bytes(base64.b64decode(png))
        return out({'shot': str(p)})
    if cmd in ('quit', 'stop'):
        st = json.loads(STATE.read_text()) if STATE.exists() else {}
        try:
            wd('DELETE', f"/session/{st.get('session')}", timeout=30)
        except Exception as e:  # noqa: BLE001
            st['quit_err'] = str(e)[:100]
        for k in ('gecko_pid',) + (('sink_pid',) if cmd == 'stop' else ()):
            if st.get(k):
                try:
                    os.killpg(st[k], signal.SIGTERM)
                except OSError:
                    pass
                st.pop(k)
        st.pop('session', None); STATE.write_text(json.dumps(st))
        return out({'ok': True, 'stopped': cmd})
    raise SystemExit('unknown command ' + cmd)


if __name__ == '__main__':
    main()
