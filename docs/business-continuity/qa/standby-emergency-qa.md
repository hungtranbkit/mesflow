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

## 9. Còn pending
- Implementation của Dell (migration 0064, `/api/standby/v1`) **chưa được push** khi viết tài liệu này. Bound M01..M10 / L01..L10 đang SKIP `PENDING_INTEGRATION`.
- Khi PR xuất hiện: chạy `python tests/standby_qa/discover.py` trên commit đó, viết adapter, cập nhật `contract.json` (`status: bound`, SHA), rồi chạy CI hosted.
