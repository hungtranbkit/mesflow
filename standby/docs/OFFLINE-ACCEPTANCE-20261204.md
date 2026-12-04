# Local Standby: offline end-to-end acceptance on the real Kimex kiosk laptop (DEV, 2026-12-04)

Terminal MCP task `dt_766d4852c1df497e`. The owner asked: when the network drops or Main fails, can this
exact laptop's Web Kiosk and its scanner run as the only machine, using nothing but the laptop's own
localhost Local Standby, and sync later?

**Short answer:**
- **Recording work offline on the laptop: YES, on a prepared node.**
  - Emergency activates with no Main and no network.
  - It works through the local page in a browser on the laptop itself.
  - It survives a browser close, a node restart and kill -9.
  - After recovery it imports to STAGING with four-eyes approval and reconciles exactly.
- **"Its scanner": NO, not as installed.** The laptop's only physical scanner is the ESP32 kiosk (GM65). That kiosk is a
  **Wi-Fi network client of Main** (laptop hotspot → NAT → internet). It cannot reach the loopback-only standby.
  - Offline input today is a USB keyboard, or a USB keyboard-wedge scanner if one is plugged in.
  - The physical scanner test is BLOCKED (see §5).
- **Two node bugs were found on the real laptop.** Both are fixed on this DEV branch with regression tests. They are not yet in
  the installed 8fbc63a package.
- **Not production-ready** (see §7).

## 1. What was tested, and how

| Item | Value |
|---|---|
| Node | The real production Web Kiosk laptop (hostname with the owner, not in Git). User unit `mesflow-standby-devtest` on 127.0.0.1:8765. Package `0.1.0-dev-8fbc63a64a` (main 8fbc63a), manifest verified. |
| Main | Synthetic DEV Main `sbkiosk` on Dell, version 71.0.0.401. Reached only through the private SSH reverse route on laptop 127.0.0.1:18421. |
| Accounts | Synthetic. Activator `ksb_sup_kd4cec` (supervisor). Approvers `ksb_mgr_a_kd4cec` and `ksb_mgr_b_kd4cec` (managers). Station `KSB-KD4CEC`. |
| Browser | Headless Firefox 159 (snap) with a **dedicated throwaway profile**, driven over WebDriver by `standby/e2e/kiosk_offline/ffdrive.py` (stdlib only). |
| Browser isolation | The profile disables DNS and forces every non-loopback request into a local sink. The sink only logs the request and refuses it. |
| Node evidence | The node ran under `strace -e connect,sendto,sendmsg` through a temporary user drop-in on its own DEV unit; the drop-in was removed afterwards. Its sockets, and those of the test browser and geckodriver, were sampled every 0.5 s. |
| Outage | Simulated, DEV pair only. Main DB stopped, then Main API stopped, then the private route stopped. Finally a "cable-cut" **blackhole** on 127.0.0.1:18421 accepted connections and never answered. It stayed in place for the whole offline phase. |
| Not done (forbidden) | No NIC was disabled and no cable pulled. No root. Nothing in production: Firefox, profile, supervisor, ESP, token, DB, tunnel. |
| Synthetic clock suite | `standby/e2e/kiosk_offline/offline_clock_suite.py` ran the **installed** release on the laptop with a fake clock and a throwaway journal. |

Harness note: run1 crashed on a bug in the harness's own `log()` call, right after the 16 offline STARTs. It was resumed from that point with
`resume_p3.py`, which re-reads the state from the journal and the cached snapshot. Nothing was reset.

## 2. Results per scenario

Legend:
- **PASS (subst.):** the raw harness line failed on a harness mistake, and the fact was then verified directly.
- **actual:** done on the real laptop.
- **sim:** simulated.

| # | Scenario | Result | Evidence |
|---|---|---|---|
| 1 | Scanner input path inventory (read-only) | **FINDING** | The only scanner is the station's ESP32 (device ID with the owner, not in Git). It sits on the laptop's USB for power and a CDC console (`ttyACM0`, root:dialout; the kiosk account is not in dialout) and is a Wi-Fi client on the laptop's hotspot. The only USB HID devices are a SIGMACHIP keyboard (boot keyboard 1c4f:0002) and a mouse. There is no HID barcode scanner and no camera. |
| 2 | Production Web Kiosk dependencies | **FINDING** | Firefox `--kiosk https://mesflow.net/kiosk`. All assets and `/api/kiosk-web/*` live on Main, with no service worker. After 3 failed checks (about 30 s) `/opt/mesflow-kiosk/supervisor.sh` replaces it with `file://…/waiting.html`, which has no path to the standby. |
| 3 | Local UI fully local | **PASS** | CSP is `default-src 'self'`. Every page request was a loopback URL: `/`, `kiosk.css`, `kiosk.js`, `vendor/jsqr-1.4.0.js`, `/standby/v1/status`, `/standby/v1/sessions` and `favicon.ico`, all on `127.0.0.1:8765`. |
| 4 | Same QR flows | **PASS, with a UX difference** | Employee `WF|EMP|…` or employee number, then operation `WF|OP|…`/`WF|OPID|…`, gives START. The local FINISH is chosen from the "Phiên đang mở" list with quantities; production re-scans the employee instead. |
| 5 | Pre-outage normal (actual) | **PASS** | Main wrote online (HTTP 201). Standby refused writes (409 `STANDBY_NOT_ACTIVE`). Activation was refused while Main was healthy (409 `MAIN_REACHABLE`). |
| 6 | Prepare ahead of outage (actual) | **PASS** | The previous grant was spent (0 live). A new synthetic grant was issued (epoch 2, valid 30 d). The node cached the signed snapshot (FRESH, station granted). |
| 7 | Main DB down vs API down vs route lost vs cable cut (sim) | **PASS** (route lost: PASS subst.) | Probe results:<br>• DB down: `reachable, ready=false, 503` (0.06 s)<br>• API down: `ConnectionResetError` (0.02 s)<br>• route lost: `URLError`/refused (0.01 s)<br>• blackhole: `TimeoutError` (3.02 s) |
| 8 | Node restart while isolated, before activation | **PASS** | Snapshot and grant were kept (SQLite), still FRESH. Journal 977 entries, digest `9eb8d11c…` unchanged. |
| 9 | **Manual activation after Main AND network lost, in the browser** | **PASS** | Took 3.8 s. Ownership VERIFIED, epoch 2, mode CONFIRMED. Probe `TimeoutError`, second path `PHONE_4G` with a note. No OTP and no reachable admin were needed. |
| 10 | 16 STARTs via the page's own scan handler | **PASS** | All rows CONFIRMED_LOCAL in SQLite. Synthetic keyboard-wedge input: characters plus Enter typed into `#scanInput`. |
| 11 | Repeat scan, QC hold, unknown employee, unknown operation | **PASS** | `ALREADY_OPEN`, `QC_HOLD`, `EMPLOYEE_UNKNOWN`, `OP_UNKNOWN`, all REJECTED and journaled. |
| 12 | Worker with an open Main session → PROVISIONAL | **E30 PASS, E1 FAIL → bug B1** | E30 was started online before the outage: PROVISIONAL `MAIN_SESSION_STATE_UNKNOWN`. E1 was REJECTED `ALREADY_OPEN` by a session left over from the *previous* drill (see §3). |
| 13 | Success shown only after the durable commit | **PASS** | Node process SIGSTOPped: the UI showed the event as pending (outbox 1), no row in SQLite, no "Đã lưu". After SIGCONT: row committed, then displayed. |
| 14 | kill -9 of the node with an un-ACKed event in the browser | **PASS** | The unit restarted (new PID). The browser resent the **same UUID**, which was stored exactly once. Mode was still EMERGENCY. |
| 15 | 16 FINISHes in the browser | **PASS (subst.)** | 17 FINISH rows CONFIRMED_LOCAL: 16 here and 1 during the drain. The UI list holds only 30 results, so the harness stopped seeing new lines. |
| 16 | Restart own node while isolated | **PASS** | 1017 entries and digest `f34eac18…` before and after. `integrity_check` returned ok. |
| 17 | Close and reopen the browser | **PASS (subst.)** | Same EMERGENCY view, results and 5 open sessions, with an empty outbox (screenshot `p3-reopened.png`). The harness read the list before it rendered. |
| 18 | 30+ events | **PASS** | Activation 2 journaled 41 events. 36 were accepted and ACKed (35 CONFIRMED_LOCAL, 1 PROVISIONAL); 5 were REJECTED. |
| 19 | No network except localhost | **PASS** | Sockets (node, test Firefox, geckodriver) were loopback only for the whole offline window. The node's strace showed 655 connect/send lines whose only destinations were `127.0.0.1:18421` (the dead Main route) and the local `/var/run/nscd/socket`. Firefox's own background calls (14× `CONNECT firefox.settings.services.mozilla.com:443`) reached only the refusing sink. |
| 20 | Network and Main recovered: no automatic switch | **PASS** | Mode was still EMERGENCY and the page still in the emergency view 70 s after Main was ready again. |
| 21 | Drain, then finish allowed, then new START refused, then freeze | **PASS (subst. for the 2 UI lines)** | After the drain only one event was journaled (the E27 FINISH); the E29 START was not stored. Freeze high-water mark (HWM) seq 1018. 4 sessions carried over, 2 of them leaked by bug B1. |
| 22 | Upload from the browser is STAGING only | **PASS (subst.)** | 41 events sent. The node shows STAGED 35 and QUARANTINED 1. No business write at import (the harness assertion tripped on the APPLIED 73 left from the *previous* drill). |
| 23 | Idempotent replay | **PASS** | A repeat upload sent 0. A raw replay of 5 events to Main returned the original states with no new rows. A changed payload hash was REFUSED `IDEMPOTENCY_PAYLOAD_CONFLICT` with no change. The same hash with a changed body was ignored: first write wins, stored `good_qty` stayed 22. |
| 24 | Conflict and quarantine | **PASS for E30** | `POSSIBLE_DUPLICATE_START` was quarantined, then discarded with a note by a second person. E1 never reached Main because of bug B1. |
| 25 | Four eyes, distinct approvers, handback | **PASS** | The activator could not apply or approve (403). Manager A applied 35 events; re-sending the same decision was idempotent with no new rows. Manager B approved the handback. The signed receipt returned the node to NORMAL, and standby writes were refused again (409). |
| 26 | Exactly N reconciled | **PASS** | 36 locally accepted = 35 APPLIED + 1 DISCARDED. 5 REJECTED = 5 `LOCAL_REJECTED`. Official sessions from this incident: 18 with good total 289, equal to the local applied FINISH total of 289. Journal = Main ledger up to the HWM. |
| 27 | Grant spent by handback; node left prepared | **PASS (subst.)** | Grant epoch 2 was revoked at approval. New grant epoch 3 cached (FRESH). |
| 28 | Synthetic-clock TTL, grant and credential suite (installed code, laptop) | **26/26 PASS** + 1 FINDING (B2) | See §4. |
| 29 | Production undisturbed | **PASS** | Kiosk Firefox PID 953339 before and after. ESP still REACHABLE. No drop-in left. Test profile deleted. |
| 30 | On-site launcher (DEV proposal, not installed) | **PASS** | `--check` returns 0 with the node up and 2 with it down. It refuses (exit 3) while the production kiosk runs without the maintenance flag. It renders the local page in its own profile. |
| 31 | Physical scanner | **BLOCKED** | No HID scanner, no operator. The ESP path cannot reach the standby (finding 1). See §5. |

Counts for this incident:
- 41 events journaled locally.
- 36 accepted and ACKed by the node.
- 35 officially imported and APPLIED.
- 1 discarded with a reason.
- 5 recorded as `LOCAL_REJECTED`.

Journal digests:
- Before: 977 / `9eb8d11c…`
- End of the offline phase: 1017 / `f34eac18…`
- Final: 1018 / `7385f2d3…`

The pre-test backup of the journal is in `~/mesflow-standby-devtest/backups`, and no record was purged.

## 3. Bugs found on the real laptop (fixed on this branch, NOT in the installed package)

**B1: a carried-over session leaks into the next emergency.**
- At freeze, sessions still open are "carried over": their START is applied and they are finished on Main.
- On the node they stayed in `open_sessions` after the activation was CLOSED. In the next emergency they:
  - blocked that worker's START (`ALREADY_OPEN`, seen for E1);
  - were listed as finishable on the page;
  - were carried over again at the next freeze.
- Fix (`journal.py`): "open" now means started under a non-CLOSED activation.
- Test: `test_carried_over_session_does_not_leak_into_the_next_emergency`. It fails without the fix and passes with it.

**B2: a grant expiring during an emergency was not noticed.**
- The node checked the grant only at activation.
- Main fences (hard, discard-only) every event received after the grant's `valid_until`. The node, however, kept marking such events CONFIRMED_LOCAL.
- Fix (`service._grant_view`, `rules.py`): the grant is re-checked for every event. If it has expired, been revoked, or its epoch changed, the event becomes PROVISIONAL `GRANT_EXPIRED`. `status` now shows `grant_valid_until`.
- 3 tests were added.

Results:
- Unit suite: 76/76.
- The clock suite on the fixed code reports `GRANT_EXPIRED`.

## 4. Offline activation: prepared vs unprepared (synthetic clock, installed code)

| Node state at the outage | Activation offline | Events |
|---|---|---|
| Prepared: signed snapshot < 72 h old, activator PIN set on Main, live grant for this node | **Works** (refused, timeout and 502 outages all tested) | CONFIRMED_LOCAL while the snapshot is < 12 h old; PROVISIONAL `SNAPSHOT_STALE` from 12 h |
| Snapshot ≥ 72 h old (the signed hard expiry or the local cap, whichever is earlier; boundary exact to the second) | **Refused** `SNAPSHOT_EXPIRED`: use paper | STARTs refused at 72 h, FINISHes of open work still kept (PROVISIONAL) |
| No snapshot ever cached | **Refused** | |
| No grant, or a spent / revoked / other-node grant | Works, ownership UNVERIFIED | Every event PROVISIONAL `OWNERSHIP_UNVERIFIED`, quarantined on Main |
| Grant expires during the emergency | Works | Installed 8fbc63a: wrongly CONFIRMED_LOCAL (B2). Fixed: PROVISIONAL `GRANT_EXPIRED` |
| Wrong PIN ×5 | `ACTIVATOR_LOCKED` for 15 min (verified on the synthetic clock) | |
| Viewer role, or activator revoked in the snapshot | `ACTIVATOR_NOT_AUTHORISED` | |
| No second-path record | `SECOND_PATH_UNVERIFIED` (fail closed) | |

The second path is a **recorded declaration**: `PHONE_4G`, `OTHER_DEVICE` or `ADMIN_CONFIRMED`, plus a note. It needs no OTP and no reachable
admin. Main flags it during review.

The offline credentials are the activator's **username plus standby PIN**. The PIN is set on Main ahead of time and travels to the node only as a PBKDF2 hash inside the signed snapshot. It is not the Main password.

## 5. On-site steps for the owner (exact)

**Ahead of time (Main healthy):**
1. An admin issues a station grant to the laptop node: Main console → Standby → Grants, or
   `POST /api/standby/v1/admin/grants {"node_id": "<node>", "station_id": <id>}`.
   - A grant is valid 30 days. Renew it before it expires.
   - Every approved handback spends it. Issue a new one after each incident.
2. Each supervisor or manager who may activate sets a standby PIN (≥ 8 characters) on Main while logged in.
3. Check on the laptop at `http://127.0.0.1:8765/`. The header must read "Dữ liệu vN · <phút> · mới" and the station must be listed.
4. (Owner decision) Install the launcher `standby/packaging/standby-launcher.sh` and its desktop icon. Install a USB keyboard-wedge
   scanner with an Enter suffix, or plan to type codes on the USB keyboard.

**During an outage:**
1. Confirm that Main is down from a second path: a phone on 4G, another machine, or a call to IT.
2. Double-click the existing **"MESFlow Maintenance"** icon. It stops the kiosk loop and gives the keyboard back.
3. Open **"MESFlow Standby (khẩn cấp)"**. Without the launcher, open Firefox normally and go to `http://127.0.0.1:8765/`.
4. Open "Kích hoạt chế độ khẩn cấp" and fill in:
   - Tài khoản (account);
   - Mã PIN standby (standby PIN);
   - Lý do (reason);
   - the second path and its result;
   - tick the confirmation box.

   Then press "Kích hoạt khẩn cấp".
5. To start work, scan or type the employee QR + Enter, then the operation QR + Enter. To finish, use "Kết thúc" in "Phiên đang mở" with the quantities.
   - "Đã lưu trên máy (tạm)" means it is saved on the laptop only. It is not official yet.

**Recovery (never automatic):**
1. Drain with the PIN, finish the open sessions, then freeze.
2. "Gửi lên staging Main" (send to Main's staging), then reconcile.
3. A second person applies or discards on the Main console.
4. Request the handback. A *different* manager approves it.
5. The page returns to "Thường" (normal). Close it, then double-click **"MESFlow Resume Kiosk"**.

**Physical scanner test (BLOCKED, minimal actions):**
1. Connect a USB HID keyboard-wedge scanner to the laptop.
2. During a DEV drill, a person on site opens the standby page in a separate window and clicks into the scan box.
3. They scan a synthetic employee card and then an operation tag, and check that a "Đã lưu trên máy (tạm)" line appears.

Do not use the production ESP or its scanner for this.

## 6. Design gap: the ESP32 scanner

The GM65 sits behind the ESP32 UART. The ESP32 posts to Main over Wi-Fi, and the standby binds loopback only. Bridging them needs one of:
- (a) a USB HID scanner on the laptop: no code, recommended for now;
- (b) firmware fallback to a hotspot-only standby listener (the laptop's hotspot address) with a device token and TLS/ACL: backlog SB-P1-02 (LAN bind), not implemented;
- (c) a serial bridge on `ttyACM0`: needs root/dialout and firmware that echoes scans.

Do not build (b) or (c) without an ADR. They widen the attack surface.

## 7. Production readiness: NO

Remaining blockers:
- B1 and B2 must reach the installed package: rebuild from this branch after review and QA, then reinstall.
- The scanner path (§6).
- The official root install and the owner's go.
- The launcher is not installed.
- The production supervisor shows only a waiting page; the operator needs the Maintenance step.
- Activators need PINs, and a live grant must be kept.

Evidence: `task-artifacts/standby-20261204h` on Dell. It holds the logs, `results-merged.json`, the clock-suite JSON, the screenshots, the strace logs, the socket samples, the sink log and `SHA256SUMS`.
