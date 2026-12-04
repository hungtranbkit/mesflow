# QA độc lập: Main-first + Local Standby / Emergency (PR #81)

- **Ngày:** 2026-12-03.
- **Lane:** QA độc lập. Branch riêng `qa/standby-emergency-harness-20261203`, base `main@099cfa9`.
- **Không sửa** branch/worktree của lane Dell (implementation: migration 0064 + `/api/standby/v1`).
- **Chỉ dùng DEV/test DB và fixture tổng hợp.** Không dùng production, không merge/deploy/flash.

> **Ngưỡng cache 1 h cảnh báo / 12 h chặn START** chỉ là **mặc định thử nghiệm DEV** (`tests/standby_qa/adapters.py: DEV_THRESHOLDS`). Đây **không phải** giá trị production đã duyệt.

## 1. Cấu trúc
| Thành phần | Vai trò |
| --- | --- |
| `tests/standby_qa/adapters.py` | Contract **trừu tượng** `LocalStore` (laptop) / `MainClient` (Main). Kịch bản **không** chứa route HTTP nào. Binding qua env `STANDBY_QA_MAIN_ADAPTER` / `STANDBY_QA_LOCAL_ADAPTER` = `module:factory`. Chưa có binding thì `PendingIntegration` → SKIP ghi rõ `PENDING_INTEGRATION` |
| `tests/standby_qa/scenarios_local.py` | L01..L10 (laptop) |
| `tests/standby_qa/scenarios_main.py` | M01..M10 (Main) |
| `tests/standby_qa/faults.py` | fault injection: `kill -9` sau K ACK; đầy đĩa bằng `RLIMIT_FSIZE` (EFBIG, không cần root); `lose_ack` / `duplicate` |
| `tests/standby_qa/model.py` | **oracle tham chiếu** (chỉ để test, **không phải sản phẩm**) |
| `tests/standby_qa/discover.py` | quét **source** tìm route/migration `standby`/`emergency` thực có. Không hardcode |
| `tests/test_standby_qa_harness.py` | unit: 20 kịch bản PASS trên oracle + **20 mutant** (lỗi cài cố ý) đều bị phát hiện + test của bộ discover |
| `tests/integration/test_standby_contract_pg.py` | chạy trên API thật trong CI. Một nhóm chạy ngay hôm nay, một nhóm chờ binding (§3) |

## 2. Ma trận truy vết
**Cột "Oracle + mutant":** PASS nghĩa là kịch bản chạy được trên oracle, và mutant tương ứng bị bắt **đúng lý do** (đã in và kiểm từng thông báo lỗi).

| Yêu cầu | Kịch bản | #81 | Oracle + mutant | Implementation thật |
| --- | --- | --- | --- | --- |
| Không ghi khi standby; refresh chỉ GET | L01 | E-01 | PASS (`write_in_standby` bị bắt) | PENDING_INTEGRATION |
| Mặc định OFF, legacy không đổi | M01 + `test_standby_surface_default_off_and_writes_nothing` + 2 test legacy | E-02, E-16 | PASS (`ignore_flag`) | **chạy được hôm nay** trên CI (§3); bound M01: pending |
| Snapshot ký sai / lùi version bị từ chối, giữ bản cũ | L02 | FI-11 | PASS (`skip_sig_check`, `allow_rollback`) | pending |
| Cache cũ: 1 h cờ `SNAPSHOT_STALE`, 12 h chặn START, FINISH vẫn được | L03 | E-10 | PASS (`ignore_expiry`) | pending |
| Revoke / QC hold fail-closed; sự kiện provisional | L04, M07 | E-09 | PASS (`ignore_revoke`, `ignore_qc`, `force_apply`) | pending |
| Emergency chỉ bật tay (vai trò + checklist), không tự bật | L05 | E-03 | PASS (`skip_checklist`) | pending |
| Không tự failback; drain; handback phải được Main xác nhận | L06, M10 | E-04, E-12 | PASS (`auto_failback`, `skip_handback_checks`) | pending |
| Lost ACK lúc chuyển chế độ → `UNKNOWN_PRIOR_OUTCOME` / `POSSIBLE_DUPLICATE_START`, không đếm đôi | L07, M05 | E-05 | PASS (`skip_conflicts`) | pending |
| SQLite bền sau `kill -9`; `local_seq` không tái dùng; `integrity_check` | L08 | E-11 | PASS (`ack_before_commit` → mất ACK) | pending |
| Đầy đĩa: không ACK giả, không ghi dở, ghi lại được khi có chỗ | L09 | FI-09 | PASS (`swallow_write_error`) | pending |
| Import idempotent: lost ACK → `duplicate`; khác hash → `IDEMPOTENCY_PAYLOAD_CONFLICT`, không ghi đè | M02 | E-06 | PASS (`ignore_hash`) | pending |
| Manifest thiếu chặn apply và handback | M03 | E-13 | PASS (`ignore_manifest`) | pending |
| Partition: claim F2 → `CONFLICT_FENCE`; không claim → `OWNERSHIP_UNVERIFIED` + overlap (ESP/thiết bị khác) | M04 | E-07, E-14 | PASS (`skip_conflicts`) | pending |
| Một claim cho mỗi trạm | M06 | E-08 | PASS (`allow_double_claim`) | pending |
| Giữ timestamp gốc (không dùng giờ import) | L10, M08 | — | PASS (`use_import_time`) | pending |
| Apply idempotent khi mất ACK | M09 | E-06 | PASS (`no_apply_idempotency`) | pending |

## 3. Chạy được hôm nay trên API thật (CI `postgres-docker-tests`)
1. **`test_standby_surface_default_off_and_writes_nothing`**
   - Chưa có route nào: các tiền tố ứng viên trả **404**.
   - Khi code của Dell vào: **mọi** route discover được phải **không trả 2xx** khi flag ở mặc định, cho cả admin lẫn ẩn danh.
   - Trong cả hai trường hợp, số dòng `work_sessions` / `kiosk_client_events` / `kiosk_idempotency` không đổi.
2. **`test_legacy_web_start_replay_same_request_id_is_one_session`:** START web gửi lại cùng `request_id` chỉ tạo **1** phiên và **1** dòng `kiosk_idempotency`. Đây là nền tảng của #81 §6.3.
3. **`test_legacy_offline_snapshot_is_read_only_and_token_gated`:** nguồn cache standby từ chối caller không có token và không phải endpoint ghi. Kiểm trên **API strict**, cấu hình kiosk mặc định như production.

**Phát hiện CI** (run `47097222093`, commit `5544c8e`):
- Trên API test **compat**, `GET /api/kiosk/offline-snapshot` **ẩn danh trả 200**. API này bật có chủ đích `MESFLOW_ALLOW_LEGACY_KIOSK_AUTOBIND=1` + `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1`.
- Snapshot chứa tên NV và giá trị QR thẻ. Vì vậy:
  - (a) laptop standby **bắt buộc** dùng kiosk token đã enroll;
  - (b) production **không được** chạy với hai cờ đó bật.
- Giá trị thật trên production: **CHƯA XÁC MINH**, cần người có quyền production kiểm (chỉ đọc tên cờ, không in secret).

## 4. Yêu cầu để bind implementation (phối hợp Dell qua Git)
Cần đúng 1 file adapter (không sửa kịch bản):
- **Main** (`factory(clock=Clock, flag_enabled=bool) -> MainClient`):
  - ánh xạ 6 thao tác logic (`contract.json: logical_operations`) sang route thật;
  - side-channel DEV: `direct_start`, `sessions`, `set_qc_hold` (qua API legacy và DB test).
  - **Cần từ implementation:** **đồng hồ inject được** ở DEV (header/env chỉ có hiệu lực khi `MESFLOW_ENV=test`) cho các kịch bản về thời gian. Không có thì M04/M05/M08 chỉ chạy được bản rút gọn.
- **Laptop** (`factory(path=str, clock=Clock) -> LocalStore`):
  - module kèm `make_snapshot(...)` ký bằng **khóa DEV**;
  - `STANDBY_QA_LOCAL_CHILD` = factory mở lại được chỉ với `path=`, dùng cho L08/L09 trong tiến trình con.
- **Hình dạng sự kiện:** harness dùng dạng chuẩn của oracle (`client_event_id`, `window_id`, `local_seq`, `event_type`, `employee_id`, `operation_id`, `session_key`, `device_utc`, `time_quality`, `flags`, `quantities`). Adapter chịu trách nhiệm chuyển đổi.

## 5. Giới hạn fault injection (nói thẳng)
- **`kill -9`** chỉ chứng minh độ bền khi **tiến trình** chết. Mất điện/kernel crash làm mất page cache, nên cần bước bench E-11: rút AC + pin, hoặc hard reset VM DEV với `synchronous=FULL`.
- **`RLIMIT_FSIZE`** tạo EFBIG theo từng file, gần giống ENOSPC. Kiểm ENOSPC thật trên VM DEV: mount loop fs nhỏ (ví dụ 8 MB) làm thư mục dữ liệu, lấp đầy, rồi chạy L09 với `STANDBY_QA_LOCAL_CHILD`.
- **Oracle** chỉ chứng minh kịch bản chạy được và bắt được lỗi. Nó **không** chứng minh implementation đúng.

## 6. Runbook bench Web Kiosk laptop P0 (chỉ laptop/VM DEV, không phải máy xưởng)
1. Cài implementation (commit/hash ghi vào biên bản) lên **VM/laptop DEV**, trỏ **MESFlow DEV**. Kiosk identity DEV, fixture tổng hợp.
2. Chạy harness local: `pytest -q tests/test_standby_qa_harness.py`. Khi đã có binding: thêm `STANDBY_QA_LOCAL_ADAPTER=… STANDBY_QA_LOCAL_CHILD=… pytest -q tests/integration/test_standby_contract_pg.py -k local`.
3. **Thủ công trên trình duyệt kiosk** (Firefox `--kiosk`, loopback):
   - camera + máy quét USB HID: START/FINISH trong Emergency;
   - banner "dữ liệu tạm";
   - reload tab giữa phiên.
4. **E-11:** rút AC khi đang ghi (10 lần); hard reset VM (10 lần). Kiểm `PRAGMA integrity_check` và đối chiếu danh sách ACK.
5. **E-04:** khởi động lại MESFlow DEV khi đang Emergency. Laptop **phải** ở Emergency.
6. **E-05:** dùng proxy DEV làm timeout START web sau khi commit, bật Emergency, START lại.
7. Import → đối soát → apply (người khác) → handback. Lập biên bản: số sự kiện, conflict, void, chênh lệch.

## 7. Bảo mật laptop S-1..S-4 (PR #80 §2.3): thiết kế khắc phục, kiểm tra read-only
**Không đọc/in giá trị secret, không sửa máy xưởng.** Mọi lệnh bên dưới chỉ in **metadata** (tên unit, trạng thái, loại FS, số lượng). Kết quả có đường dẫn/tên máy thì báo **riêng** cho owner, không đưa vào Git.

| # | Rủi ro | Khắc phục đề xuất (owner thực hiện, có biên bản) | Kiểm tra read-only sau khắc phục |
| --- | --- | --- | --- |
| S-1 | secret cấp production + dump production trên đĩa không mã hóa, kèm autologin | (1) **xoay vòng** mọi credential production từng nằm trên laptop (DB, token Agent/tunnel, khóa ký), coi như đã lộ; (2) xóa an toàn dump/secret khỏi laptop; nếu cần giữ thì chuyển lên kho mã hóa off-host; (3) dữ liệu standby chỉ là snapshot tối thiểu (hash QR), thư mục dữ liệu mã hóa; LUKS khi cài lại máy; (4) tách tài khoản autologin kiosk khỏi tài khoản có quyền | `lsblk -o NAME,TYPE,FSTYPE` (có `crypto_LUKS`?); `find <thư mục đã thống nhất> -name '*.dump' -o -name '*.sql*' \| wc -l` = 0; `id <user kiosk>` không thuộc sudo/docker |
| S-2 | cấu hình tunnel có thể xuất bản bản sao cũ ra Internet đang enabled | disable + xóa unit tunnel standby/"direct origin"; **thu hồi** tunnel/credential ở phía nhà cung cấp; edge/standby **không** có tunnel (09 §9) | `systemctl --user is-enabled <unit>` = disabled/not-found; phía provider: tunnel đã xóa |
| S-3 | stack standby lệch release, không fencing | dừng và gỡ stack HA shadow (Postgres 18 + app 390). Standby mới **không** chứa app/DB MESFlow | `systemctl --user list-units --state=running \| wc -l` theo danh sách cho phép; không còn tiến trình postgres/waitress của stack cũ |
| S-4 | tiến trình restore shadow chạy dù unit đã tắt | tìm **nguồn kích hoạt** (timer, cron, path unit, linger) trước khi gỡ; tắt mọi nguồn | `systemctl --user list-timers --all`, `crontab -l \| wc -l` (chỉ đếm dòng), `loginctl show-user <u> -p Linger` |

**Thứ tự:** S-2 → S-1 (xoay vòng credential) → S-4 → S-3. Đây là blocker E-P0-0 của #81 trước khi đặt cache/dữ liệu Emergency lên máy xưởng.

## 8. Lưu ý cho implementation
- `tests/test_no_sqlite.py` cấm `sqlite3`/`PRAGMA` trong `app/mesflow/**`. Dịch vụ standby SQLite trên laptop phải nằm **ngoài** `app/mesflow` (package/repo riêng), hoặc sửa test đó có chủ đích trong PR implementation.

- Snapshot hiện có lộ được khi bật cờ compat (§3). Implementation standby nên kiểm token và **từ chối chạy** nếu Main báo đang ở chế độ tokenless.

## 9. Kết quả trên implementation thật (PR #83, ADR-002)
- **Nhánh tích hợp riêng của QA:** `qa/standby-integration-269ce8b` = Dell `446b2c9` + harness. Không sửa branch Dell.
- **CI hosted:** run **47108209820** (commit `e6d10fe`): **success**. Gồm Python/PostgreSQL 761 passed + 2 xfailed, và Playwright 623 passed.
- **Discover** trên code Dell: 15 route `/api/standby/v1/*` và migration `0064_local_standby`. `test_standby_surface_default_off_and_writes_nothing` probe **cả 15 route** trên API mặc định (flag unset), admin và ẩn danh: **không route nào trả 2xx, không ghi bảng nghiệp vụ.**

### 9.1 Laptop: node thật (`tests/test_standby_qa_bound_dell_local.py`, ngưỡng DEV 1 h/12 h qua `Config`)
| Kịch bản | Kết quả |
| --- | --- |
| L01 no writes in standby, refresh chỉ GET | PASS |
| L02 snapshot ký sai / lùi version / key lạ | PASS |
| L03 stale 1 h → `SNAPSHOT_STALE`; 12 h → START bị chặn, FINISH được | PASS |
| L04 revoke / QC hold fail-closed; ownership chưa xác minh → provisional | PASS |
| L05 bật Emergency chỉ bằng tay (vai trò + PIN + Main probe fail) | PASS |
| L06 không tự failback | `446b2c9`: PASS phần không-failback (chưa có drain). **`49b7232`: PASS đầy đủ** (drain → DRAINING → FROZEN → receipt) |
| L07 `UNKNOWN_PRIOR_OUTCOME` theo cửa sổ thời gian | `446b2c9`: XFAIL (độ lệch F3). **`49b7232`: PASS** (cửa sổ 15 phút + `prior_unknown`), đã bỏ xfail |
| L08 `kill -9` sau ACK: không mất ACK, `seq` không tái dùng, `integrity_check` ok | PASS |
| L09 đầy đĩa (`RLIMIT_FSIZE`): không ACK giả, fail-closed `JOURNAL_READ_ONLY`, ghi lại được sau khi có chỗ | PASS |
| L10 giữ timestamp lúc ghi | PASS |
| grant hợp lệ → `CONFIRMED_LOCAL`; không grant → `PROVISIONAL(OWNERSHIP_UNVERIFIED)` | PASS |

### 9.2 Main ↔ laptop end-to-end (`tests/integration/test_standby_e2e_qa_pg.py`)
| Test | Kết quả |
| --- | --- |
| Luồng confirmed. Gồm: chỉ GET ở chế độ thường; `STANDBY_NOT_ACTIVE`; `MAIN_REACHABLE` chặn bật; lost-ACK kiosk → `duplicate`; khác hash → `IDEMPOTENCY_PAYLOAD_CONFLICT`; import mất ACK sau commit rồi gửi lại → **1 phiên**, good=5; **timestamp gốc** (sai lệch < 1 s, import trễ ≥ 3 s); reconcile khớp; **không tự failback**; handback chặn ghi; người duyệt thứ hai approve → receipt ký → NORMAL | PASS |
| Partition (admin override khi Main còn sống) → `PROVISIONAL_ONLY` → QUARANTINED, không tạo phiên; approve bị **409** cho tới khi resolve/discard | PASS |
| Lost-ACK web START (đã commit) rồi nhập lại trong Emergency → **không đếm đôi** | PASS |
| Lost-ACK đó phải đưa ra review được | XFAIL tại `e6d10fe`; nay thay bằng `r5` (fail thật, §10), xem F2 |
| Sự kiện ghi **sau** khi grant bị thu hồi → `FENCED`; sự kiện trước thu hồi vẫn áp dụng (đúng thiết kế) | PASS |
| QC hold thật trong snapshot ký → START bị `QC_HOLD` | PASS |
| Người bật Emergency **không** được tự duyệt handback | XFAIL tại `e6d10fe`; nay thay bằng `r2a`–`r2c` (fail thật, §10), xem F1 |

### 9.3 Phát hiện (đã báo trên PR #83)
- **F1 (trung bình), bốn mắt:**
  - `approve_handback` / `resolve` **không** kiểm `approver ≠ activated_by`;
  - người bật Emergency bằng PIN có thể tự resolve quarantine và tự duyệt handback;
  - #81 §7.3/§8 yêu cầu hai người.
- **F2 (trung bình), liveness:**
  - xung đột phiên trùng operation (lost-ACK) được Main trả `RETRY/RETRYABLE_CONFLICT`, không phải `QUARANTINED`;
  - `resolve` chỉ nhận `QUARANTINED`, còn handback cần `RETRY` = 0;
  - kết quả: trạm **kẹt Emergency**, chỉ gỡ được bằng sửa dữ liệu tay;
  - đề xuất: sau N lần thử, hoặc ngay khi là conflict nghiệp vụ, chuyển sang QUARANTINED.
  - **An toàn dữ liệu vẫn đạt** (không đếm đôi).
- **F3 (thấp, độ lệch):**
  - không có cờ `UNKNOWN_PRIOR_OUTCOME` theo cửa sổ thời gian hay do người vận hành khai báo;
  - ADR-002 dựa vào `MAIN_SESSION_STATE_UNKNOWN` (snapshot) và guard chồng lấn của Main. Guard này **chỉ cùng operation**, vì nhiều operation song song là hợp lệ từ 0054.
- **F4 (thấp):** EFBIG được xếp `STORAGE_ERROR` thay vì `DISK_FULL_READONLY`. Vẫn fail-closed. ENOSPC thật cần bench (§5).
- **F5 (thông tin):**
  - Emergency dựa trên probe của chính node (cộng PIN, vai trò), không có xác nhận "đường thứ hai" như #81 §4.1;
  - override khi Main còn sống chỉ cho admin, và luôn provisional.
- **F6:** snapshot legacy ẩn danh trên API compat (§3). Cờ production **CHƯA XÁC MINH**.
- **Ngoài phạm vi QA:** test migration của #73 fail trên Dell `269ce8b` (run 47104169848); Dell đã sửa ở `446b2c9`.

### 9.4 Ánh xạ kịch bản trừu tượng phía Main (#81) sang ADR-002
ADR-002 **không có bước staging/apply thủ công**: `CONFIRMED_LOCAL` có grant hợp lệ được import và **áp dụng ngay** qua `OfflineSyncRepository`; phần còn lại vào quarantine.

| Kịch bản #81 | Được kiểm bởi |
| --- | --- |
| M02 | test confirmed path |
| M03 | reconcile `max_seq/count/last_row_hash` trước handback, trong cùng test |
| M04 | partition + fenced |
| M05 | lost-ACK |
| M07 | QC (chặn ngay tại laptop) |
| M08 | timestamp gốc |
| M10 | handback có duyệt + F1 |
| M06 | một activation/trạm phía laptop (unique index), cộng grant theo trạm của Dell (`test_standby_pg.py`) |
| M09 | apply thủ công **N/A**, thay bằng import idempotent |

Việc chọn áp dụng ngay `CONFIRMED_LOCAL` (thay cho "duyệt trước khi áp" của #81) là **quyết định của owner/admin**, cần ghi nhận khi duyệt ADR-002.

## 10. Regression cho các fix PR #83 (task Dell dt_a8161d8789114bfe)
File: `tests/integration/test_standby_regress_qa_pg.py`.
- **Không xfail.** Trên `446b2c9` (trước fix) các test phải **FAIL**, đó là bằng chứng test bắt được lỗi.
- **Không hardcode route duyệt lô:** route được dò trong `app/mesflow/web/standby.py`. Chưa có route thì test fail với `NOT_IMPLEMENTED`. Có route mà QA chưa bind thì fail với `QA BINDING PENDING`. Không bao giờ skip.

| Test | Yêu cầu | Nguồn |
| --- | --- | --- |
| `r1` | mọi sự kiện Emergency vào staging; không có `work_sessions` trước khi người duyệt | auto-apply (§9.4) |
| `r2a` | người kích hoạt không tự duyệt handback; người khác duyệt được (handback rỗng, nên lý do từ chối chỉ có thể là SoD) | F1 |
| `r2b` | người kích hoạt không tự resolve sự kiện quarantine | F1 |
| `r2c` | người kích hoạt không tự duyệt lô | F1 |
| `r3` | duyệt lô gắn với manifest; có sự kiện mới sau khi đọc manifest → 409, không áp dụng gì | manifest |
| `r4` | duyệt lô lặp lại cùng `request_id` (mất ACK) → 1 phiên | idempotency |
| `r5` | conflict trùng START (mất ACK web) resolve được; sau đó handback duyệt được | F2 |
| `r6` | `DRAINING` đóng băng high-water mark khi có 4 luồng ghi đồng thời; không ACK nào vượt HWM | L06 |
| `r7` | yêu cầu handback mất ACK → gửi lại trả **cùng** handback/HWM; trong lúc đó không ghi mới | L06, mất ACK |
| `r8` | không tự failback cho tới khi có receipt duyệt (guard, kỳ vọng pass cả trước fix) | L06 |
| default OFF | `test_standby_surface_default_off_and_writes_nothing` tự dò **mọi** route mới | §3 |

**Kết quả trước fix** (Dell `446b2c9` + harness, nhánh `qa/standby-regress-446b2c9` @ `b974ca8`, **CI run 47137200605**: failure như kỳ vọng):
- Integration 763 passed, **9 failed**, 23 skipped. Unit/static/behavior pass. Playwright không chạy vì stage integration fail trước.
- 9 test fail đúng lý do:
  - `r1`: 2 sự kiện `APPLIED`, phiên đã tạo không cần duyệt.
  - `r2a`: activator duyệt handback → 200 (`approved_by: admin`).
  - `r2b`: activator resolve → 200 `DISCARDED`.
  - `r2c`/`r3`/`r4`: `NOT_IMPLEMENTED` (chưa có route duyệt lô).
  - `r5`: resolve → 409 `only QUARANTINED … (state=RETRY)`.
  - `r6`: `mode=HANDBACK_REQUESTED`, không phải `DRAINING`.
  - `r7`: sau khi mất ACK yêu cầu handback, node **vẫn nhận ghi** (DID NOT RAISE).
- **Pass:** `r8` (guard), test migration 0063→0064, 5 test e2e §9.2.

**Phân tách nhiệm vụ "người capture":** node hiện không ghi user capture (chỉ `activated_by`). Khi fix thêm trường này, QA bind thêm kiểm `approver ≠ captured_by`.

**L07**: contracts v1.1 thêm cờ advisory `UNKNOWN_PRIOR_OUTCOME` (START trong 15 phút sau khi kích hoạt, hoặc `prior_unknown` do người vận hành khai báo). L07 pass trên `49b7232`, không còn xfail.

### 10.1 Kết quả trên SHA fix `49b7232` (contracts v1.1)
- **Nhánh QA:** `qa/standby-fix-49b7232` @ `1e706ed` = **đúng** Dell `49b7232` + harness #82. **CI run 47145049582: success.** CI của Dell trên cùng SHA: run 47143993928, success.
- **Toàn suite:** unit 594 passed; static 1221 passed; behavior 45 passed; integration 779 passed, 23 skipped; Playwright 624 passed. **0 failed, 0 xfail.**
- **Regression:** `r1`, `r2a`, `r2b`, `r2c`, `r3`–`r8`, **10/10 PASS**. Đây là các test đã FAIL trên `446b2c9`.
  - Binding: `GET /admin/preview` → `manifest_sha256`; `POST /admin/decisions {decision_id, …}`; node `drain()` / `freeze()`.
  - `r2c` nhận **403** (`FOUR_EYES`) cho activator.
  - `r3`: thêm event ngoài manifest, hoặc đổi action → 409; event ngoài manifest không bị áp dụng.
  - `r4`: replay cùng `decision_id` → `duplicate:true`, vẫn 1 phiên; cùng id nhưng body khác → 409.
  - `r5`: conflict trùng START được gắn review; thử apply không tạo phiên thứ hai; discard được; handback duyệt được.
  - `r6`: không START nào được nhận sau khi `drain()` trả về; FINISH phiên cuối → FROZEN, `hwm_seq` = dòng cuối journal = `max_seq` gửi cho Main.
  - `r7`: mất ACK khi yêu cầu handback → vẫn đóng băng; gửi lại trả cùng `handback_id`/HWM.
- **E2E 5/5:**
  - import mất ACK → Main có đúng 2 dòng staged, gửi lại không thêm dòng;
  - chỉ có phiên sau khi người thứ hai duyệt, good=5, timestamp gốc;
  - `FENCED` là xung đột *hard* (chỉ discard được), sự kiện trước thu hồi grant được áp dụng.
- **Laptop 12/12** (gồm L06 drain/receipt và L07): không skip, không xfail. Receipt dùng Main giả ký bằng key QA; đối soát thật được kiểm ở e2e.
- **Default OFF:** `test_standby_surface_default_off_and_writes_nothing` tự dò **mọi** route mới (`/admin/preview`, `/admin/decisions`, `/admin/console`, …): PASS.
- **Còn skip (không phải pass):** 20 kịch bản trừu tượng M/L trong `test_standby_contract_pg.py` là `BOUND ELSEWHERE` (đã chạy qua binding trên); 2 test của Dell cần `cryptography`.

### 10.2 Ghi chú sau fix
- **Migration sửa tại chỗ:** `0064_local_standby` được sửa tại chỗ (5 → 8 bảng) chứ không thêm revision mới. Chấp nhận được vì chưa merge và production chưa chạy. Nhưng DB DEV nào đã upgrade lên 0064 cũ sẽ **thiếu** 3 bảng mới (alembic không chạy lại). Phải downgrade về 0063 (xóa dữ liệu standby DEV) rồi upgrade lại.
- **SoD "người capture":** Main từ chối activator **và** người yêu cầu handback. Node không ghi user capture, vì capture là quét của công nhân, không có tài khoản. Nếu owner muốn tách thêm người vận hành kiosk standby thì cần trường mới.
- **`standby_audit` append-only** (trigger chặn UPDATE/DELETE). Fixture QA không xóa audit; dữ liệu test tích lũy trong DB test là chấp nhận được.

## 11. Review read-only PR #73 và thứ tự migration 0063 → 0064
- **#73** (`agent/claude/kiosk-details-20261203`, head `6262423`): migration `0063_kiosk_device_details`, `down_revision 0062`. CI xanh (run 47078471162, 47078482030).
- **#83 xếp chồng trên #73:** `0064_local_standby.down_revision = 0063_kiosk_device_details`. Toàn bộ commit của #73 nằm trong #83, base vẫn là `main`. Merge #83 trước sẽ kéo theo #73 chưa được duyệt. **Thứ tự bắt buộc: #73 → rebase #83 → #83.** Nếu #73 squash-merge, #83 cần rebase để bỏ các commit trùng.
- **Tương thích:** `446b2c9` đổi test migration của #73 từ `upgrade head` sang `upgrade 0063_kiosk_device_details`. Nếu thiếu thay đổi này thì `head` = 0064 làm test của #73 fail (run 47104169848 trên `269ce8b`). Sau khi #73 merge một mình, test vẫn đúng.
- **Test mới của QA** `tests/integration/test_standby_migration_order_qa_pg.py` (DB scratch):
  - 0063 → 0064 chỉ thêm đúng 5 bảng `standby_*`;
  - không đổi cột hay hàng của `kiosk_identities` (#73);
  - downgrade về 0063 là nghịch đảo chính xác; upgrade lại được; chỉ có **một head**.
- **Lưu ý:** downgrade 0064 `DROP TABLE` toàn bộ dữ liệu standby (ledger import, handback). Chỉ được downgrade khi đã handback và xuất ledger. Nên ghi vào runbook rollback.

## 12. Checklist bench laptop Ubuntu (DEV) — **CHƯA CHẠY**, không claim phần cứng
Chỉ laptop/VM **DEV**, Main **DEV**, dữ liệu tổng hợp. Ghi commit SHA, phiên bản gói, model máy (không ghi IP/hostname/MAC/serial vào Git).

**A. systemd** (`standby/packaging/mesflow-standby.service`)
- [ ] `systemd-analyze verify` sạch; `systemd-analyze security mesflow-standby` ghi điểm (kỳ vọng `NoNewPrivileges`, `ProtectSystem=strict`, `ReadWritePaths` chỉ `/var/lib` + `/var/backups`).
- [ ] Unit chạy bằng `User=mesflow-standby` (không phải user kiosk autologin); thư mục state `0700`; file token node `0600`.
- [ ] `ss -ltnp` chỉ thấy `127.0.0.1:8765` (không bind LAN); `config verify` từ chối `bind_host` khác loopback.
- [ ] `ExecStartPre=verify` fail (config sai, key lạ) → unit **không** start và log lý do; `Restart=on-failure` không vòng lặp quá nhanh.
- [ ] `systemctl kill -s KILL` khi đang ghi → tự khởi động lại, **mode Emergency giữ nguyên** (không failback), `integrity_check` ok.
- [ ] Reboot khi `DRAINING` → vẫn `DRAINING`, không nhận ghi mới.
- [ ] Không có timer/cron/path unit nào khác chạm thư mục standby (liên quan S-4).

**B. Camera / USB HID trên trình duyệt kiosk**
- [ ] Máy quét USB HID (bàn phím ảo): START/FINISH; quét nhanh 2 lần cùng mã → 1 sự kiện (`duplicate`).
- [ ] Camera (`getUserMedia` trên `http://127.0.0.1` là secure context): cấp quyền một lần, reload tab, cấp lại; từ chối quyền → vẫn dùng được USB HID.
- [ ] Rút/cắm lại máy quét giữa ca; đổi cổng USB.
- [ ] Banner "dữ liệu tạm / Emergency" luôn hiển thị; tab NORMAL không có nút ghi.

**C. ENOSPC thật** (ngoài `RLIMIT_FSIZE` của CI)
- [ ] Loop fs 8–16 MB (`fallocate` + `mkfs.ext4` + `mount`) làm `data_dir` của **instance DEV riêng**; lấp đầy bằng file đệm.
- [ ] Ghi → `507 JOURNAL_READ_ONLY`, **không** ACK giả; các ACK trước còn đủ sau khi remount.
- [ ] Xóa đệm → ghi lại được, `seq` liên tục, `integrity_check` ok. Ghi nhận mã lỗi (`DISK_FULL_READONLY` hay `STORAGE_ERROR`, F4).

**D. Mất điện** (E-11)
- [ ] 10 lần rút AC **và** pin khi có luồng ghi liên tục (script quét giả lập); 10 lần hard-reset VM.
- [ ] Sau mỗi lần: `integrity_check`; mọi sự kiện đã ACK có trong journal; `seq` không tái dùng; sự kiện không được ACK thì hoặc có hoặc không, **không** nửa vời.
- [ ] Kiểm tra cache ghi của đĩa (`hdparm -W` chỉ đọc) và ghi nhận. `synchronous=FULL` không bảo vệ nếu đĩa nói dối về flush.

**E. Luồng đầy đủ:** Emergency → import (staging) → manifest → duyệt bởi người thứ hai → `DRAINING` → handback → receipt → NORMAL. Biên bản: số sự kiện, conflict, discard, chênh lệch.

## 13. Review tích hợp main (sau #73) + #83 (task dt_7e7c797b695c483e) — QA độc lập, chỉ DEV synthetic

**Commit được test:**
- `main` = `e25f3cb` (merge #73). #83 head = `49b7232`, chưa có commit tích hợp nào từ Dell trên GitHub.
- QA tự dựng bản tích hợp trên nhánh `qa/standby-int-e25f3cb-49b7232` (chỉ để test, không merge):
  - `3c6b65c` = `e25f3cb` + merge `49b7232`, không conflict. **Tree giống hệt `49b7232`** (`554fa04…`), vì #73 đã nằm trong #83. Delta merge = đúng 11 commit của #83, không có thay đổi nào khác.
  - `2b4bb2c` = `3c6b65c` + harness #82 `2f3bb4a`.
- **CI hosted (`postgres-docker-tests`, gate duy nhất đang chạy; `ci-standard` chỉ `workflow_dispatch`; `main` không có branch protection):** run **47244349167** trên `2b4bb2c`: **success**.
  - unit 594 passed (12 skip);
  - static 1221 (50 skip), behavior 45 (2 skip), integration 779 (23 skip);
  - Playwright 624 passed;
  - **0 failed, 0 xfail/xpass**.
  - Theo JUnit, phần standby:
    - regress QA 10/10, e2e QA 5/5, migration order 1/1;
    - laptop bound L01–L12 12/12, harness 41/41;
    - Dell `test_standby_pg` 14/14, `test_standby_main_unit` 34 pass + 2 skip.
  - Skip standby (có giải thích):
    - 20 kịch bản trừu tượng #81 `BOUND ELSEWHERE` (§9.4), đã được L01–L12 + e2e thay thế;
    - 2 test đối chiếu `cryptography` (xem dưới).
  - Các skip còn lại không liên quan standby, đã có từ trước trên `main`: node/ffmpeg/docker CLI không có trong image test.
- **Local synthetic (không PG, không Docker):**
  - `standby/tests` 52 passed;
  - unit Main + harness QA + kiosk-details 192 passed, 1 skipped;
  - test skip là phép đối chiếu Ed25519 với `cryptography` (image test không có wheel). QA chạy riêng bằng `cryptography` hệ thống: 150/150 chữ ký khớp. Vector RFC 8032 vẫn chạy trong CI.
- **#82 với `main`:** `MERGEABLE`/`CLEAN`, chỉ thêm 19 file test/docs. Khi #82 vào trước #83, test standby trên `main` skip vì chưa có implementation. Khi #83 vào trước, run tích hợp ở trên chính là bằng chứng.

**Migration 0063 → 0064:** `0064.down_revision = 0063_kiosk_device_details`, một head. Test QA `test_standby_migration_order_qa_pg` (scratch DB: upgrade → downgrade → upgrade) và test 0062→0063 của #73, được #83 sửa để upgrade tới `0063` thay vì `head`, đều chạy trong run trên.

**Review độc lập (code tại `49b7232`):**

| # | Mục | Kết luận | Cần sửa |
| --- | --- | --- | --- |
| I1 | Auth/SoD | PASS: route admin cần `admin`/`manager` + same-origin JSON; activator/requester bị 403 ở decide/resolve/handback (r2a–c). Node route dùng bearer token, lưu SHA-256. | — |
| I2 | Staging-only | PASS: import chỉ ghi `standby_import_events` (r1, e2e). | — |
| I3 | Idempotency | PASS: `decision_id` replay → `duplicate:true`; dùng lại với body khác → 409 (r4); import mất ACK → không đếm đôi. | — |
| I4 | F5 kích hoạt khi Main còn sống | **Fail-closed có điều kiện:** probe `ready` → `MAIN_REACHABLE` 409; override chỉ admin và mode `PROVISIONAL_ONLY`. Vẫn **không có xác nhận đường thứ hai**: nếu chỉ đường mạng của laptop tới Main hỏng, một supervisor + PIN là kích hoạt được `CONFIRMED`. Staging-first + duyệt bốn mắt trên Main nên không có dữ liệu nào tự thành chính thức. | Owner chấp nhận rủi ro **hoặc** thêm xác nhận thứ hai (ví dụ PIN người thứ hai trong snapshot) trước production. Không chặn DEV. |
| I5 | F6 cờ bảo mật | Flag standby mặc định OFF (chỉ `"1"` mới bật; 15 route → 404). `bind_host` node bắt buộc loopback. `dev-main-stack.sh` bật `MESFLOW_ALLOW_LEGACY_TOKENLESS_KIOSK=1`, `ALLOW_LEGACY_KIOSK_AUTOBIND=1`, `KIOSK_TOKEN_ENFORCEMENT=observe` và **`MESFLOW_TEST_AUTO_LOGIN=1`** (ai gọi `/api/auth/test-auto-login` cũng thành admin). | DEV chỉ trong docker bridge/loopback, không publish port ra LAN. Nghiệm thu bốn mắt trên DEV phải dùng API **không** auto-login với 2 tài khoản thật. Các cờ này không bao giờ vào cấu hình production. |
| I6 | Version/release | **FAIL (phải sửa trước khi build release):** #83 thêm migration `0064` nhưng `VERSION.txt`/`release.json` vẫn `71.0.0.400`. Đây là số của #73 với schema `0063` (theo `d4dbebd`: bản đã build thì không rebuild cùng số). | Bump `71.0.0.401` + manifest phát hành: verify, rollback (flag OFF → downgrade `0063` → image `.400` theo digest). Không chặn DEV nếu DEV gắn nhãn theo SHA. |
| I7 | Rollback Main | **Rủi ro:** `0064.downgrade` DROP cả 8 bảng vô điều kiện, gồm `standby_audit` (append-only) và `standby_decisions`. Phiên đã APPLY vẫn còn trong bảng nghiệp vụ nhưng mất bằng chứng ai duyệt. Sự kiện đã import ở `STAGED` mà chưa quyết định cũng mất phía Main, còn node không gửi lại vì chỉ resend `PENDING`/`RETRY` (`service.py` `refresh_sync_states`). Token node cũng mất → 401. | Downgrade nên từ chối khi còn activation mở / event chưa terminal / có decision, trừ khi có cờ rõ ràng; hoặc rename sang bảng `_archive` thay vì DROP. RB-8 thêm điều kiện tiên quyết: mọi trạm đã handback APPROVED, đã xuất ledger/audit. |
| I8 | Rollback node | `install-dev.sh --rollback` chọn thư mục mới thứ 2 theo mtime (`ls -dt`), không theo release đang chạy. Chạy 2 lần sẽ quay lại bản mới, tức roll-forward. Không kiểm tra tương thích `schema_version` của journal khi xuống bản cũ. | Ghi `readlink` của release trước vào file trạng thái; từ chối rollback nếu journal `schema_version` > bản đích. Hiện chỉ DEV, chưa có bản node cũ nào được cài, nên mức thấp. |
| I9 | CI coverage | **Thiếu:** `run-all.sh` **không chạy** `standby/tests` (52 test node: journal, durability, sync server, rules). Run 47244349167 không có test nào của thư mục này. QA chạy local: 52 passed. | Thêm `standby/tests` vào `scripts/test/run-all.sh` (rootdir riêng vì `conftest` trùng tên) để gate thật sự cover node. |

**DEV endpoint:** đến thời điểm viết, Dell **chưa công bố DEV URL đã verify** (không có comment #83, không có GitHub deployment). QA **không** tự deploy và không smoke endpoint nào. **Thiếu nghiệm thu:** smoke DEV (flag ON, `/api/system/ready` đúng version/`migration_head=0064_local_standby`, 15 route OFF trên API strict, luồng Emergency → staging → duyệt bởi người thứ hai → drain → handback).

**Kế hoạch regression khi merge #83** (bắt buộc xanh trên commit merge thực tế, 0 xfail):
1. Toàn suite `postgres-docker-tests` (unit, static, behavior, integration, Playwright).
2. `tests/integration/test_standby_regress_qa_pg.py` r1–r8 (10 test).
3. `tests/integration/test_standby_e2e_qa_pg.py` (5) + `test_standby_migration_order_qa_pg.py`.
4. `tests/test_standby_qa_bound_dell_local.py` (L01–L12, `DEVIATIONS = {}`).
5. `tests/integration/test_standby_pg.py`, `test_standby_main_unit.py` (Dell); `standby/tests` hiện chỉ chạy tay cho tới khi sửa I9.
6. `test_kiosk_device_details_*` (#73, có sửa ở #83).
7. Sau khi sửa I7: thêm test "downgrade từ chối khi còn ledger chưa terminal". Test này phải đỏ trên `49b7232`.

**Go/No-go:**
- **DEV deploy: GO có điều kiện.** Code tích hợp giống hệt bản đã QA; CI 47244349167 xanh; I5 áp dụng cho cách dựng DEV; ghi nhận I6 bằng nhãn SHA.
- **Merge #83 vào `main`: GO kỹ thuật**, owner quyết. Nên sửa I6 trước hoặc cùng merge.
- **Production: NO-GO** cho tới khi có: I9 node tests vào CI; I6 bump version + manifest; I7 guard downgrade; quyết định owner về I4; smoke DEV có verify; bench laptop §12.

### 13.1 Commit tích hợp của Dell `5a092f2` (#83 head mới, release `71.0.0.401`, contracts v1.2 F5)

**Commit:** Dell đã merge `origin/main` (`e25f3cb`) vào #83 (`1a93fe1`, không conflict), rồi thêm 4 commit:
- `42e5049`: F5 fail-closed + bump `.401`;
- `531b04f`: docs, DEV loopback ports;
- `6947be4`: Main gắn cờ `SECOND_PATH_UNVERIFIED`;
- `5a092f2`: docs handoff.

**Thay đổi harness #82** (QA không sửa branch Dell):
- `f227304`: `_activate` ghi `second_path` khi node hỗ trợ (tương thích ngược qua `inspect.signature`). Thêm hai test:
  - **r9**: node từ chối kích hoạt khi thiếu second path hoặc giá trị lạ (`SECOND_PATH_UNVERIFIED`), không nhận ghi nào; có second path thì kích hoạt `CONFIRMED`.
  - **r10**: node cấu hình tắt check → mọi event trên Main có `SECOND_PATH_UNVERIFIED`, không nằm trong `clean`. Activator vẫn bị 403; người thứ hai apply (kèm note) mới tạo phiên.
- `355e0a5`: L05 chấp nhận mã từ chối v1.2 `SECOND_PATH_UNVERIFIED`. Trường hợp "Main chưa fail" được kiểm riêng, vẫn `MAIN_REACHABLE`.

**Bằng chứng:**

| Commit được test | CI | Kết quả |
| --- | --- | --- |
| `49b7232` + harness (`7468b77`, nhánh `qa/standby-int-e25f3cb-49b7232`): trước F5 | 47249517317 | **Đúng 2 fail: r9, r10**, đúng lý do ("second-path check must default ON", "pre-v1.2"). Integration còn lại 779 passed. |
| `5a092f2` + harness (`9712694`, nhánh `qa/standby-fix-5a092f2`) | 47249497424 | **Python/PG: 0 fail, 0 xfail.** unit 603, static 1230, behavior 45, integration 782, "All suites passed". Theo JUnit: regress **12/12 (r9, r10 PASS)**, e2e 5/5, migration 1/1, laptop L01–L12 12/12, harness 41/41, Dell `test_standby_pg` 15/15, `test_standby_main_unit` 52 + 2 skip (`cryptography`). Job bị **cancel do `timeout-minutes: 40`** ngay khi Playwright vừa bắt đầu (runner chậm, 3 run song song). Playwright cho cùng app code `5a092f2` lấy từ run 47247961146 của Dell: **624 passed**. Diff harness chỉ thêm `tests/` + docs, không chạm UI/e2e. **Không** tính đây là một run hoàn chỉnh. |
| `5a092f2` (CI của Dell, push) | 47247961146 | success: integration 761, Playwright 624 passed |
| Local synthetic trên `5a092f2` | — | `standby/tests` 58 passed; unit Main + harness + kiosk 201 passed, 1 skip (`cryptography`, đã đối chiếu riêng 150/150). Harness mới chạy với `49b7232`: bound 53 passed (tương thích ngược). |

**Trạng thái các phát hiện §13 trên `5a092f2`:**
- **I6: ĐÃ SỬA.** `VERSION.txt`/`release.json`/`compose.yml` = `71.0.0.401`; có manifest `docs/operations/RELEASE_LOCAL_STANDBY_20261204.md` kèm rollback.
- **I4 (F5): ĐÃ SỬA, fail-closed.**
  - Node: `require_second_path=True` mặc định. Từ env chỉ `1/true/yes` mới bật; giá trị lạ (ví dụ `on`) → **tắt** (nit: nên coi giá trị lạ là lỗi cấu hình), nhưng khi đó Main vẫn gắn cờ.
  - Main: `SECOND_PATH_UNVERIFIED` là lý do cần review, chưa phải hard conflict. Apply cần note và người thứ hai.
  - Còn lại (owner quyết): second path là **tự khai** (enum + note), chưa có xác thực độc lập.
- **I7: SỬA MỘT PHẦN (chỉ docs).**
  - Manifest yêu cầu `pg_dump -t 'standby_*'` và không downgrade khi còn event `STAGED`/`RETRY`/`REJECTED_ON_APPLY` hoặc handback pending.
  - Nhưng `0064.downgrade` vẫn DROP vô điều kiện, chưa có guard trong code.
  - Câu "laptop journals … can be re-imported idempotently" **không đúng** cho event node đã đánh dấu `STAGED`: `pending_upload` chỉ lấy `PENDING`/`RETRY`. Cần lệnh reset/re-import trên node, hoặc sửa câu chữ.
- **I9: CHƯA SỬA.** `scripts/test/run-all.sh` vẫn không chạy `standby/tests`.
- **I5: CẢI THIỆN.** `dev-main-stack.sh` publish port chỉ trên `127.0.0.1` (`PORT_ON`/`PORT_OFF`). Auto-login và các cờ legacy vẫn bật trên API flag-ON, nên bốn mắt trên DEV vẫn phải kiểm bằng 2 tài khoản thật.
- **I8: không đổi** (thấp).

**DEV endpoint:**
- Dell báo stack cô lập `sbdev401` (flag ON `127.0.0.1:18401`, flag OFF `127.0.0.1:18400`, Postgres riêng, synthetic).
- Đó là **loopback trên máy của Dell**, máy lane QA không tới được: `curl` → connection refused. QA không có Docker để dựng lại và **không** tự deploy.
- **Thiếu nghiệm thu độc lập** cho smoke DEV. Bằng chứng DEV hiện chỉ là tự báo cáo của Dell: e2e 45/45, console 10/10, systemd container 17/17.
- Smoke cần QA tự chạy khi có quyền truy cập:
  1. `GET /api/system/ready` cả hai port: `71.0.0.401`, `0064_local_standby`.
  2. Port OFF: `/api/standby/v1/snapshot` → 404.
  3. Port ON: snapshot không token → 401.
  4. `tests/integration/test_standby_regress_qa_pg.py` với `MESFLOW_STANDBY_BASE_URL` trỏ port ON.
- Shared DEV `mesflow-dev-app` (`.398`, DB `0054`) không bị chạm, đúng như nên làm.

**Go/No-go trên `5a092f2`:**
- **DEV:** GO. Dell đã dựng stack cô lập, loopback, synthetic; smoke độc lập của QA vẫn thiếu vì endpoint không truy cập được từ lane QA.
- **Merge #83:** GO kỹ thuật, owner quyết. Nên kèm I9 (thêm `standby/tests` vào gate) và sửa câu re-import trong manifest (I7).
- **Production:** NO-GO cho tới khi có:
  - I7 guard downgrade trong code (hoặc archive thay vì DROP);
  - I9;
  - owner chấp nhận second path tự khai;
  - smoke DEV được QA kiểm độc lập;
  - bench laptop §12;
  - `timeout-minutes` của CI đủ cho suite đầy đủ (run 47249497424 chạm trần 40 phút).
- Production cũng cần owner go theo SB-P0-10; flag vẫn OFF.

### 13.2 Regression độc lập cho các fix I7 / I9 / F5-bool / I8 / I5 (task Dell dt_18c599edc50f4b1c; QA dt_059b3403587743a1)

**Test mới trên #82** (`4755f9f`, `cea7c22`; không xfail):

| Test | Hợp đồng kiểm tra |
| --- | --- |
| `tests/integration/test_standby_downgrade_guard_qa_pg.py` (scratch DB) | **I7.** Có ≥1 dòng ở `standby_audit` / `standby_decisions` / `standby_import_events` / `standby_activations` / `standby_handbacks` → `alembic downgrade 0063` exit ≠ 0, version giữ `0064`, đủ 8 bảng, số dòng và audit **y hệt** (từ chối theo transaction, không xóa dở). Schema rỗng → downgrade thành công rồi upgrade lại được. **Race:** writer giữ transaction có 1 dòng audit, downgrade chạy, writer commit → downgrade phải từ chối và dòng phải còn. Kiểu check-then-DROP không lock sẽ fail ở đây. |
| `tests/test_standby_qa_gates_unit.py` | **F5-bool:** giá trị lạ (`on`, `ON`, `maybe`, `""`, `2`, `enable`, `tru`; JSON `"on"`, `2`, `null`, `[]`, `"off "`) cho `require_second_path` / `tls_verify` → `ValueError` hoặc giữ mặc định an toàn `True`; `1/true/0/false` vẫn hoạt động. **I9:** `scripts/test/*.sh` chạy `standby/tests`; `timeout-minutes` ≥ 60. **I8:** nhánh `--rollback` không chọn theo mtime (`ls -t`), có kiểm `schema`. **I5:** **chạy thật** `dev-main-stack.sh up` với `docker`/`curl` giả trên PATH; mọi container API không có `MESFLOW_TEST_AUTO_LOGIN=1` (hay auto-login khác) và chỉ publish `127.0.0.1`. Guard của tool smoke. |
| `test_standby_regress_qa_pg.py::test_r11_…` | API flag-ON trả 403 cho `/api/auth/test-auto-login`; `/admin/preview` ẩn danh → 401/403. Bốn mắt chỉ có nghĩa khi cần 2 danh tính thật. r2a–c kiểm activator ≠ approver. |
| `tests/standby_qa/dev_smoke.py` (công cụ, không phải test CI) | Smoke DEV chỉ-đọc cho người sở hữu stack DEV cô lập chạy **tại chỗ** rồi dán JSON: ready/version/`migration_head` hai port; route OFF → 404; snapshot không token → 401; preview ẩn danh → 401/403; test-auto-login → 403. Với `--identities`: 2 tài khoản khác nhau đăng nhập, vai trò admin/manager (mật khẩu đọc từ env, không in ra). Từ chối URL không phải loopback/private và mọi `mesflow.net`. |

**Tái hiện trên `5a092f2`:**
- **Local:** `test_standby_qa_gates_unit.py` 24 fail đúng lý do / 11 pass.
- **CI targeted** (`qa/standby-targeted-5a092f2` @ `e2075de` = `5a092f2` + #82 `4755f9f` + commit QA-only thu hẹp `run-all.sh` vào các file standby QA, bỏ Playwright, **không bao giờ merge**): **run 47257860733: 30 failed, 84 passed, 0 skip.**
  - 30 fail đúng như mong đợi: 19 F5-bool, I9 ×2, I8 ×2, I5, I7 nonempty ×5 (`downgrade DROPPED a non-empty standby ledger (…)`), I7 race (`downgrade succeeded although a ledger row was committed meanwhile`).
  - Pass: I7 empty, r1–r11, e2e 5, migration order, laptop L01–L12, harness.
- Đây chỉ là bằng chứng "test bắt được lỗi", **không** thay cho full CI.

**Bind SHA fix:**
- Đến lúc ghi, #83 head vẫn `5a092f2`; Dell chưa push fix (dt_18c599edc50f4b1c).
- **Điều kiện tiên quyết:** khi có SHA mới `X`, chạy full CI trên `X` + #82 (nhánh `qa/standby-fix-<X>`). Toàn bộ test trên phải xanh, 0 xfail, và `timeout-minutes` mới phải đủ để Playwright chạy hết.
- Nếu Dell chọn hợp đồng khác (ví dụ downgrade chỉ chặn ledger nhưng cho xóa config node/grant, hoặc cờ override rõ ràng), QA điều chỉnh test theo hợp đồng **đã ghi trong manifest**, không nới lỏng tiêu chí "không mất audit/ledger".

**Go/No-go merge (hiện tại):**
- **#83 @ `5a092f2`: NO-GO merge** cho tới khi Dell push fix và full CI xanh. Theo yêu cầu admin, I7/I9/F5-bool/I8/I5 là điều kiện. Các test trên đang đỏ trên `5a092f2`.
- **#82 @ `cea7c22`:** merge sạch sau #83 (merge-tree không conflict; diff chỉ `tests/` + QA docs). Nhưng **không được merge trước khi #83 chứa fix**: các test mới sẽ đỏ trên `main` ngay khi #83 `5a092f2` vào. **GO cho #82 chỉ khi** full CI xanh trên commit `main` + #83 (fix) + #82.
- **DEV smoke độc lập:** vẫn thiếu. DEV `sbdev401` là loopback trên máy Dell. Cách hợp lệ: Dell chạy `dev_smoke.py` tại chỗ (kể cả `--identities` với 2 tài khoản thật, sau khi stack bỏ auto-login) rồi dán JSON lên #83. QA **không** yêu cầu publish service loopback ra mạng.
- **Production:** NO-GO (không đổi). Không deploy, không flash, không đụng laptop xưởng.

### 13.3 Bind SHA fix `120a8a3` → head hiện tại `e43842b` (#83: `879a207` fix + `120a8a3` test seed + `e43842b` chỉ docs)

**Review diff `5a092f2..120a8a3`** (15 file, +637/−41):

| Phát hiện | Fix | Kết luận QA |
| --- | --- | --- |
| I7 downgrade | Downgrade lock `ACCESS EXCLUSIVE` cả 8 bảng **trước** khi đếm. Có bất kỳ dòng nào (kể cả node/grant/activator) → `StandbyDowngradeRefused`, transaction rollback. `MESFLOW_STANDBY_DOWNGRADE=archive` chuyển bảng sang `standby_archive_<UTC>` và kiểm lại số dòng. Giá trị mode khác → từ chối. Có `restore-standby-archive.sql` (một transaction, từ chối ghi đè dữ liệu live, kiểm số dòng, `DROP SCHEMA` RESTRICT). | ✅ Đúng hợp đồng QA; chặt hơn QA yêu cầu (cả dữ liệu cấu hình cũng chặn). Manifest/RUNBOOK đã sửa câu re-import: event `STAGED` không tự gửi lại. |
| I9 gate | `scripts/test/standby-node-tests.sh` (rootdir riêng; fail khi 0 test hoặc **có bất kỳ** skip/xfail); gọi trong `run-all.sh` + job riêng `standby-node` (10 phút); `test` job `timeout-minutes: 60`. | ✅ Node suite 72 passed (local + CI). |
| F5-bool | `_strict_bool`: chỉ `1/true/yes`, `0/false/no`; còn lại `ValueError`. | ✅ |
| I8 rollback | Target ghi khi cài (`.rollback-target`) hoặc truyền tên; dùng xong thì xóa (rollback lần 2 từ chối); kiểm SHA256SUMS; từ chối khi journal schema > schema của bản đích. | ✅ Kiểm tĩnh; chưa chạy thật (cần root + systemd, mục bench §12). |
| I5 DEV | Mặc định strict: không auto-login, không legacy tokenless/autobind, không force-delete-PO. `LEGACY_DEV=1` mới bật lại, ghi rõ "không dùng làm bằng chứng nghiệm thu". `dev_acceptance.py` của Dell kiểm env/route/port. | ✅ Chạy thật script với `docker` giả: không cờ cấm, chỉ `127.0.0.1`. |

**Điều chỉnh test QA theo bản fix** (không nới tiêu chí):
- I7 nonempty cho audit/decisions **không** chèn node, để chắc chắn lý do từ chối là chính dòng ledger đó.
- Race test không có dòng nào khác ngoài dòng race.
- Thêm test archive: mọi dòng sang schema archive với số dòng và audit y hệt; audit đã archive vẫn append-only; upgrade lại được. Thêm test mode lạ → từ chối.
- `32fe721`: harness chạy được trong image test.
  - Shim cần `python3` trong PATH.
  - `dev_smoke` được nạp theo đường dẫn file.
  - Check timeout workflow skip **có giải thích** trong image vì `Dockerfile.test` không COPY `.github`. Check này chạy và pass trên checkout local.

**Bằng chứng:**

| Commit được test | CI | Kết quả |
| --- | --- | --- |
| `5a092f2` + #82 (targeted `e2075de`) | 47257860733 | 30 fail đúng lý do / 84 pass (§13.2) |
| `120a8a3` + #82 (targeted `2b952f4`) | 47259091196 | 10 fail, **đều do harness QA không chạy được trong image** (không phải lỗi Dell). Mọi test I7 PG pass. Đã sửa ở `32fe721`. |
| `120a8a3` + #82 `32fe721` (targeted `a82dc0b`) | 47259751842 | **success: 129 passed, 1 skip có giải thích, 0 fail**; standby-node 72 passed |
| `120a8a3` + #82 `32fe721` (full, `e102964`) | 47259746396 | QA tự **hủy** khi head chuyển sang `e43842b` (chỉ docs) để bind đúng SHA hiện tại |
| **`e43842b` + #82 `32fe721` (full, `qa/standby-fix-e43842b` @ `28a9504`)** | 47262300012 | **success.** standby-node 72 (job riêng + trong `run-all`); unit 603, static 1272, behavior 45, integration 798, **Playwright 624**; **0 fail, 0 xfail**. Theo JUnit: downgrade guard QA 9/9, regress QA 13/13 (r1–r11), e2e 5/5, migration order 1/1, gates 42 + 1 skip có giải thích, laptop L01–L12 12/12, harness 41; Dell `test_standby_migration_guard_pg` 6/6, `test_standby_pg` 15/15. Skip standby: 20 `BOUND ELSEWHERE` (§9.4), 2 `cryptography` (đối chiếu riêng 150/150), 1 check timeout workflow (`.github` không có trong image; **chạy trên checkout `e43842b`: 43/43 gates pass**). |
| `120a8a3` (CI của Dell) | 47258841103 / 47258846946 | bị hủy do Dell push `e43842b` |
| `e43842b` (CI của Dell, push) | 47261136480 | success |
| Local `120a8a3` | — | gates + bound + harness + Main unit: 122 passed, 1 skip (`cryptography`; đã đối chiếu riêng 150/150); `standby-node-tests.sh`: 72 passed |

**Smoke DEV (phối hợp, bằng chứng tại chỗ của Dell, không kiểm độc lập được):** theo `standby/docs/TEST-MATRIX.md` @ `e43842b`, trên `sbdev401` strict auth, image có label revision `120a8a3`:
- `dev_acceptance.py` 13/13;
- e2e 49/49 với `four_eyes.distinct_real_accounts`: activator ≠ người apply ≠ người duyệt handback, tất cả đăng nhập bằng mật khẩu;
- rollback: downgrade thường bị từ chối; archive giữ đúng số dòng; restore cho dòng y hệt.

Dell cũng tự báo rằng các lần drill trước (`531b04f`, `6947be4`) dùng downgrade cũ **đã làm mất** dòng standby của DEV. Đúng lỗi I7; dữ liệu còn trong dump.

QA **không** tự chạy lại được (loopback máy Dell, không route riêng được duyệt), nên đây vẫn là **nghiệm thu do Dell tự báo cáo**. Để độc lập hơn mà không publish service: Dell chạy `tests/standby_qa/dev_smoke.py … --identities` tại chỗ và dán JSON, hoặc admin cấp một route riêng được duyệt (ví dụ SSH tunnel do admin cấp quyền). Chưa có quyền này; **không có link phê duyệt chính thức nào** để báo.

**Go/No-go (head `e43842b`, theo bằng chứng ở trên):**
- **#83 @ `e43842b26…`: GO kỹ thuật cho merge** (owner/admin quyết, QA không merge).
  - Full CI xanh trên `e43842b` + #82 và trên `e43842b` riêng (CI của Dell).
  - Mọi regression I7/I9/F5-bool/I8/I5: fail trên `5a092f2` (run 47257860733), pass trên SHA này.
  - #83 merge sạch lên `main` `e25f3cb` (`main` không có commit mới).
- **#82 @ `32fe721`, merge NGAY SAU #83**, rồi chạy lại CI trên commit merge thực tế. Merge-tree sạch; diff chỉ gồm `tests/` + QA docs. Merge #82 trước #83 thì các test standby chỉ skip, không gây hại, nhưng mất ý nghĩa gate.
- **Điều kiện merge:** chỉ khi CI trên chính commit merge của `main` xanh. Nếu head #83 đổi, phải bind lại SHA mới.
- **DEV:** GO. Bằng chứng tại chỗ của Dell cho thấy strict auth và hai tài khoản thật. Smoke độc lập của QA vẫn thiếu: không có route riêng được duyệt, và QA không publish loopback.
- **Production: NO-GO**, giữ nguyên. Cần:
  - owner go theo SB-P0-10;
  - bench laptop §12 (`install-dev.sh --rollback` thật, systemd, ENOSPC, mất điện);
  - owner chấp nhận second path tự khai.
  
  Không deploy, không flash, không đụng laptop Kimex.

### 13.4 Baseline sau khi #83 merge (QA task dt_a640f56b5f994ac2)

- **#83 đã merge** vào `main` bằng `ab309f244681fe11b37cd65197b09d955e519c9b` (cha `e25f3cb` + `e43842b`, đúng head đã QA). **Tree của `ab309f2` = tree của `e43842b`** (`git diff` rỗng).
- **#82 tích hợp `main`:** merge `origin/main` vào nhánh QA, không conflict, không có thay đổi nào ngoài harness. So với `main`, #82 chỉ chứa `tests/` + `docs/business-continuity/qa/` (22 file, chỉ thêm).
- **So với tree đã pass ở run 47262300012** (`28a9504` = `e43842b` + #82 `32fe721`): khác duy nhất ở file QA docs này (`1f4e631`, §13.3/§13.4). Code và test giống hệt.
- **CI trên head cuối của #82:** xem comment trên PR #82 (run trên đúng SHA head; điều kiện: standby-node 72 passed không skip, mọi suite regression QA xanh, 0 fail, 0 xfail).
- **Smoke DEV:** đã đề nghị Dell chạy `tests/standby_qa/dev_smoke.py` tại chỗ (comment #82 7401770445, #83 7401770934). QA review độc lập JSON đã làm sạch khi nhận được. Không tunnel, không publish.
- **Phát hiện đã đóng** (I4–I9, F1, F2, F5, L06, L07): không mở lại khi không có regression cụ thể.
- **Production:** vẫn NO-GO cho tới khi có owner go theo SB-P0-10, bench laptop §12, và owner chấp nhận second path tự khai.

## 14. Còn pending
- **Bench phần cứng/VM DEV** (§12): chưa chạy, vì lane này không có thiết bị DEV. **Không** có nghiệm thu vật lý; không chạm laptop xưởng hay production.
- **Merge:** chờ owner/admin. Thứ tự #83 (`e43842b`) → #82 (§13.3). QA không merge.
- **Smoke DEV độc lập:** cần route riêng được duyệt hoặc JSON từ `dev_smoke.py --identities` do Dell chạy tại chỗ.
