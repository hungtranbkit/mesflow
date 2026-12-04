# ADR-002: Normal Main-first + Local Standby/Emergency on-demand

- **Trạng thái:** CHẤP NHẬN bởi admin, 2026-12-03 (PR #79, comment 7376175389).
- **Rev.2 (2026-12-03, sau QA độc lập #82, comment 7379538287):** admin chọn hướng an toàn của #81. Mọi sự kiện Emergency, **kể cả `CONFIRMED_LOCAL`**, vào **staging** ở Main; không tự áp vào sổ chính thức. Bắt buộc bốn mắt; thêm DRAINING/FROZEN. Sửa các phát hiện F1, F2, F4, L06, L07. Xem mục 3, 6, 8 và bảng "Rev.2" cuối file.
- **Thay thế:** quyết định "Local First / edge-first liên tục" của ADR-001 (PR #79 §02, comment 2026-12-03T11:02Z). Phần audit, contract và fault matrix của #79/#80 vẫn là tài liệu tham khảo. Mọi chỗ ở đó nói "mọi sự kiện đi qua LR" **không còn áp dụng**.
- **Phạm vi code:** `standby/` (node), `app/mesflow/{domain/standby_signing.py, db/repositories/standby.py, web/standby.py, web/standby_console/}`, migration `0064_local_standby`.

## Quyết định
1. **Chế độ thường giữ nguyên.**
   - Kiosk (web và ESP) ghi **trực tiếp Main** như hôm nay. Standby **không** relay và **không** ghi từng giao dịch. Không active-active.
   - Standby chỉ **GET** một snapshot đã ký theo chu kỳ. Đây là việc read-only ở cả hai phía; test khẳng định số dòng ở Main không đổi.
2. **Emergency chỉ bật bằng tay.**
   - Người bật phải có vai trò `supervisor` (tổ trưởng), `manager` hoặc `admin`, và nhập **PIN standby** của chính mình (PBKDF2 600k, nằm trong snapshot đã ký). Sai 5 lần thì khóa 15 phút.
   - Node **tự probe Main** trước khi bật. Main còn `ready` thì từ chối.
   - Ngoại lệ phân vùng mạng chỉ dành cho `admin`, và mọi sự kiện khi đó là **PROVISIONAL**.
3. **Một người ghi cho mỗi trạm (fencing).**
   - Main cấp **grant** gồm trạm, node, `epoch` và hạn. Mỗi trạm có tối đa một grant sống (partial unique index). Trên node, mỗi trạm có tối đa một activation mở.
   - Main chỉ áp sự kiện khi nó mang đúng `epoch` của grant chưa thu hồi.
   - Sau handback có duyệt, mọi `seq` lớn hơn `max_seq` đã đối soát bị **FENCED**, bất kể đồng hồ laptop.
4. **Không xác minh được thì không confirmed.** Thiếu grant, snapshot quá hạn mềm, phiên Main không rõ số phận (timeout/lost ACK) hoặc kích hoạt khi Main còn trả lời: sự kiện là **PROVISIONAL** và vào **quarantine** ở Main.
5. **Không bỏ qua QC hay an toàn.** Các trường hợp sau bị **từ chối**, không ghi thành công:
   - có QC inspection mở (`qc_hold`);
   - op chưa startable;
   - nhân viên không có hoặc đã bị thu hồi;
   - snapshot quá hạn cứng (72 h) khi START.
   Khi đó dùng phiếu giấy theo runbook.
6. **Phục hồi: staging trước, người thứ hai áp dụng.**
   - Sau khi Main phục hồi, dữ liệu chỉ đi qua **import API idempotent** (theo `event_id` UUID và `(node, seq)`). Mất ACK thì gửi lại y nguyên.
   - **Import chỉ ghi staging** (`standby_import_events`, trạng thái `STAGED`). Không chạm bảng nghiệp vụ, kể cả với `CONFIRMED_LOCAL`. Main ghi kèm `review_reasons` nhìn thấy được lúc import:
     - cờ provisional;
     - `OWNERSHIP_UNVERIFIED`, `FENCED`, `ACTIVATOR_*`;
     - `POSSIBLE_DUPLICATE_START` / `CONFLICT_OVERLAP` (đối chiếu `work_sessions` của NV);
     - `QC_HOLD_NOW`;
     - `ACTIVATION_MISMATCH`.
   - **Áp dụng** (`decide`): một **người thứ hai** làm theo trình tự sau.
     - Người đó là `admin`/`manager`, khác người bật Emergency (lấy theo `standby_activations`, ghim ở lần import đầu).
     - Bước 1: xem trước. Server tính **manifest SHA-256** trên `event_id`, `payload_hash`, trạng thái, lý do lưu và kiểm tra hiện tại.
     - Bước 2: xác nhận đúng manifest đó, kèm ghi chú bắt buộc khi có cờ hoặc khi huỷ.
     - Server khoá trạm, kiểm lại manifest dưới khoá, rồi áp từng sự kiện qua đúng đường `WorkSessionRepository.start/finish` với `request_id = EMG-<uuid>`. Main kiểm lại QC, NV, startable và chồng lấn **tại thời điểm áp**.
     - Lỗi nghiệp vụ → `REJECTED_ON_APPLY`. Lỗi hạ tầng → `RETRY`. Cả hai vẫn **hành động được** (thử lại / huỷ có lý do, có phân quyền). Lý do "cứng" (`FENCED`, `ACTIVATOR_*`, `STATION_UNKNOWN`, `ACTIVATION_*`) chỉ được **huỷ**.
     - Mọi lỗi điều kiện (vai trò, cùng người, manifest đổi, lý do cứng, sự kiện đã quyết) **từ chối cả lô** trước khi áp bất cứ gì.
   - **Idempotent khi mất ACK:**
     - quyết định có `decision_id`; gửi lại thì nhận kết quả đã lưu;
     - nếu sập giữa hai commit, áp lại trả đúng phiên cũ nhờ `kiosk_idempotency`.
   - **Không xoá gì:** staging, quyết định (`standby_decisions`) và audit (`standby_audit`, trigger chặn UPDATE/DELETE) đều giữ lại.
   - Đối soát manifest gồm `max_seq`, `count`, `missing` và `last_row_hash` của chuỗi hash; có thể giới hạn tới mốc đóng băng (`?upto=`).
   - **Handback:**
     - Node chỉ xin khi trạm đã **FROZEN** (mục 8).
     - Main kiểm: ledger tới mốc đóng băng liền mạch, hash tại mốc khớp, và mọi sự kiện của trạm đã ở `APPLIED`/`DISCARDED`/`LOCAL_REJECTED`.
     - Người duyệt khác người bật và khác người yêu cầu.
     - Duyệt xong, grant bị thu hồi và Main trả biên nhận ký số gắn với mốc. Từ chối (có lý do) thì node về FROZEN.
     - **Không tự failback.**
8. **Dừng ghi có kiểm soát (DRAINING → FROZEN).**
   - Tổ trưởng/quản lý/admin nhập PIN để **dừng nhận việc mới**:
     - START bị từ chối `DRAINING_NO_NEW_START`;
     - FINISH phiên đang mở vẫn được.
   - FINISH đóng phiên mở cuối cùng chốt **mốc đóng băng** (seq + row hash) **trong cùng transaction**, nên không sự kiện nào chen vào giữa.
   - Phiên không thể kết thúc tại máy: **đóng băng ngay** (PIN + lý do). Các phiên đó được ghi `carried_over`: áp START rồi kết thúc trên Main.
   - Sau FROZEN không nhận sự kiện nào nữa. Main khoẻ lại **không** đổi chế độ.
9. **UNKNOWN_PRIOR_OUTCOME** (#81 §6.2, QA L07):
   - **Gắn khi:** START trong `unknown_prior_window_s` (mặc định 15 phút) sau khi bật, hoặc khi người vận hành đánh dấu "lần quét trước chưa rõ kết quả" (`prior_unknown`).
   - **Là cờ tư vấn:** không hạ trạng thái, nhưng là một phần định danh payload.
   - **Ở Main:** tìm phiên của NV trong [activated_at − 30 phút, thời điểm ghi] và gắn `POSSIBLE_DUPLICATE_START` cho người duyệt.
7. **Tách miền lỗi và giảm thay đổi production.**
   - Node không import code MESFlow và có DB, auth, khóa riêng; nó không nằm trong image production.
   - Phía Main **thêm** 8 bảng sau cờ `MESFLOW_STANDBY_ENABLED` (mặc định OFF, mọi route và trang console trả 404).
   - Không đổi bảng hay đường online nào. Không thêm dependency vì chữ ký Ed25519 viết thuần Python, kiểm bằng RFC 8032.

## Hệ quả
- **Có lợi:**
  - Mặc định không có rủi ro split-brain.
  - Chi phí vận hành thường gần 0 (một GET mỗi 5 phút).
  - Rollback Main không làm mất dữ liệu standby, vì outbox được giữ (đã diễn tập).
- **Phải chấp nhận:**
  - Có thời gian chuyển chế độ bằng tay (phút).
  - Dữ liệu offline chỉ tươi bằng snapshot gần nhất. Lượng WIP tiêu thụ trong lúc emergency **không** được theo dõi tại chỗ, nên Main có thể từ chối lúc áp (`REJECTED_ON_APPLY`) để người xử lý.
  - Sản lượng emergency vào sổ chính thức **chậm hơn**, vì cần người thứ hai duyệt. Đây là cái giá admin chấp nhận để đổi lấy an toàn.
- **Ranh giới tin cậy:**
  - Token của node là quyền gửi công khẩn cấp cho các trạm được cấp grant; bảo vệ nó như mật khẩu (`0640`, chỉ service đọc).
  - Main không kiểm được PIN, chỉ kiểm được người kích hoạt còn hợp lệ. Vì vậy một node bị chiếm có thể khai người kích hoạt bất kỳ trong số activator.
    - Bốn mắt giảm thiệt hại: người duyệt phải là một tài khoản Main **khác** người được khai.
    - Activator ghim ở lần import đầu; khai khác về sau thì thành `ACTIVATION_MISMATCH` (chỉ huỷ).
  - Hash PBKDF2 của PIN nằm trên laptop, nên có thể bị dò offline: PIN ≥ 8 ký tự, đổi PIN khi mất laptop.
  - Mất hoặc nghi ngờ laptop: `POST /api/standby/v1/admin/nodes/<id>/revoke`. Lệnh vô hiệu token và thu hồi mọi grant; import sau đó trả 401.
- **Rủi ro còn lại:** xem `BACKLOG.md`.
  - Đĩa đơn chưa mã hóa.
  - ESP chưa tích hợp.
  - Chưa có Windows.
  - Chưa nghiệm thu trên laptop thật.
  - "Đường thứ hai" (F5) là **khai báo bắt buộc** của người bật (4G / máy khác / admin xác nhận + ghi kết quả), không phải bằng chứng máy kiểm chứng được. Xác nhận ngoài băng (điện thoại ký, Main thứ hai) vẫn là SB-P1-10.
  - Cờ compat tokenless trên production chưa xác minh (F6, ngoài code standby).
  - UI admin hiện ở mức tối thiểu: console `/api/standby/v1/admin/console`.

## Thay đổi so với ADR-001 (impact)
| Hạng mục ADR-001 | ADR-002 |
| --- | --- |
| Mọi kiosk luôn ghi qua LR | Chỉ khi emergency được bật tay; bình thường ghi Main |
| Lease gia hạn liên tục 60 s, hết hạn 72 h | Grant có hạn (mặc định 30 ngày), đi trong snapshot; fencing bằng epoch + thu hồi + `max_seq` của handback |
| `POST /api/edge/v1/sync` liên tục | `POST /api/standby/v1/import` chỉ khi Main đã phục hồi; batch 25 |
| Kiosk trỏ về LR thường trực | Firefox kiosk trỏ trang loopback của standby **chỉ trong emergency** (thao tác tay theo runbook); trang cloud giữ nguyên lúc bình thường |
| Mini PC + UPS | Laptop Web Kiosk hiện có (Ubuntu, systemd), pin làm UPS; chưa đo thời gian pin |

## Rev.2: phát hiện QA #82 và cách sửa
| Phát hiện | Tái hiện (QA) | Sửa | Test |
| --- | --- | --- | --- |
| F1 bốn mắt | người bật tự `resolve`/duyệt handback | `FourEyesError` (403). Áp dụng/huỷ/handback cần `admin`/`manager` ≠ người bật (theo `standby_activations`) và ≠ người yêu cầu handback | PG `test_import_is_staging_only_…`, `test_handback_frozen_hwm_…`; QA e2e four-eyes **pass** (bỏ xfail); console spec |
| F2 liveness | lost-ACK web START + nhập lại → `RETRY/RETRYABLE_CONFLICT` không gỡ được, chặn handback | Không còn áp lúc import. Main gắn `POSSIBLE_DUPLICATE_START` lúc staging. Áp thì bị luật chồng lấn của Main từ chối → `REJECTED_ON_APPLY`, **huỷ được** có lý do. `RETRY` hạ tầng thử lại/huỷ được | PG `test_lost_ack_web_start_…`, `test_retry_state_is_terminal_actionable…`; QA `test_e2e_lost_ack_conflict_becomes_reviewable` **pass** (bỏ xfail) |
| F3 / L07 | không có cờ theo cửa sổ thời gian / người vận hành | mục 9 | node `test_unknown_prior_outcome_flag…`; QA L07 **pass** với binding truyền `prior_unknown` |
| L06 drain | không có DRAINING | mục 8 | node `test_drain_blocks_new_start…`, `test_force_freeze…`; QA L06 **pass** (binding `drain` + receipt ký) |
| F4 | EFBIG xếp `STORAGE_ERROR` | `SQLITE_IOERR_WRITE` (778) cũng là `DISK_FULL_READONLY` | node `test_write_failure_eacces_vs_efbig…` |
| F5 | không có đường thứ hai | **Fail-closed mặc định** (admin 2026-12-04): `activate` cần `second_path ∈ {PHONE_4G, OTHER_DEVICE, ADMIN_CONFIRMED}` + `second_path_note` (≥3 ký tự), thiếu → 409 `SECOND_PATH_UNVERIFIED`, không ghi gì. Lưu trong `main_probe.second_path` và gửi lên Main cùng mỗi item import. Chỉ tắt bằng cấu hình tường minh `require_second_path=false` (quyết định owner) | node `test_f5_*` (6); E2E `activation.f5_second_path_required`; Playwright chọn đường thứ hai |
| I7 (QA §13) | `0064.downgrade` DROP vô điều kiện; manifest nói journal "re-import" được nhưng node không gửi lại `STAGED` | Downgrade **khóa 8 bảng → đếm → từ chối** khi có bất kỳ dòng nào (transaction rollback, không mất dữ liệu, không nửa schema). `MESFLOW_STANDBY_DOWNGRADE=archive` chuyển bảng sang `standby_archive_<UTC>` có kiểm số dòng; `packaging/restore-standby-archive.sql` khôi phục. Rollback ưu tiên: giữ 0064, cờ OFF (image `.400` không boot trên DB 0064). Sửa câu re-import trong manifest/RB-8 | PG `test_standby_migration_guard_pg.py` 6/6 (3 test đỏ trên migration cũ `6947be4`); E2E `rollback.*` |
| I8 | `--rollback` chọn release thứ 2 theo mtime, chạy 2 lần thành roll-forward, không kiểm schema journal | Ghi `.rollback-target` lúc cài, dùng một lần; `--rollback <tên>` tường minh; từ chối nếu journal `schema_version` > bản đích | container systemd `rollback.*` (6 mục) |
| I9 | CI không chạy `standby/tests` | `scripts/test/standby-node-tests.sh`: bước bắt buộc trong `run-all.sh` + job CI song song `standby-node`. 0 test hoặc có skip/xfail là đỏ. Timeout job đầy đủ 40 → 60 phút (đo được 22.7–34.3; runner chậm ~54) | CI `standby-node` |
| I5 | DEV bật auto-login + cờ kiosk legacy | `dev-main-stack.sh` mặc định strict (không auto-login, không cờ legacy); `LEGACY_DEV=1` chỉ để debug. Drill: người thứ hai khác (manager 2) duyệt handback. `e2e/dev_acceptance.py` | DEV `sbdev401` acceptance 13/13 |
| F5 nit | giá trị env lạ (ví dụ `on`) làm `require_second_path` tắt | Boolean chặt: giá trị lạ là lỗi cấu hình, node không khởi động | node `test_f5_unknown_boolean…` |
| F6 | snapshot legacy ẩn danh trên API compat | ngoài phạm vi (production flag cần người có quyền xác minh) | — |
