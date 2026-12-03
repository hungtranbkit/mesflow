# ADR-002: Normal Main-first + Local Standby/Emergency on-demand

- **Trạng thái:** CHẤP NHẬN bởi admin, 2026-12-03 (PR #79, comment 7376175389).
- **Thay thế:** quyết định "Local First / edge-first liên tục" của ADR-001 (PR #79 §02, comment 2026-12-03T11:02Z). Phần audit, contract và fault matrix của #79/#80 vẫn là tài liệu tham khảo. Mọi chỗ ở đó nói "mọi sự kiện đi qua LR" **không còn áp dụng**.
- **Phạm vi code:** `standby/` (node), `app/mesflow/{domain/standby_signing.py, db/repositories/standby.py, web/standby.py}`, migration `0064_local_standby`.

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
6. **Phục hồi.**
   - Sau khi Main phục hồi, dữ liệu chỉ đi qua **import API idempotent**, theo `event_id` UUID và `(node, seq)`. Mất ACK thì gửi lại y nguyên.
   - Sự kiện CONFIRMED được áp qua `OfflineSyncRepository` hiện có, nên Main kiểm tra lại mọi quy tắc và không bao giờ cộng sản lượng hai lần.
   - Đối soát manifest gồm `max_seq`, `count`, `missing` và `last_row_hash` của chuỗi hash.
   - **Handback** cần admin duyệt khi ledger khớp và không còn RETRY/QUARANTINED. Duyệt xong, grant bị thu hồi và Main trả biên nhận ký số. **Không tự failback.**
7. **Tách miền lỗi và giảm thay đổi production.**
   - Node không import code MESFlow và có DB, auth, khóa riêng; nó không nằm trong image production.
   - Phía Main **thêm** 5 bảng sau cờ `MESFLOW_STANDBY_ENABLED` (mặc định OFF, mọi route trả 404).
   - Không đổi bảng hay đường online nào. Không thêm dependency vì chữ ký Ed25519 viết thuần Python, kiểm bằng RFC 8032.

## Hệ quả
- **Có lợi:**
  - Mặc định không có rủi ro split-brain.
  - Chi phí vận hành thường gần 0 (một GET mỗi 5 phút).
  - Rollback Main không làm mất dữ liệu standby, vì outbox được giữ (đã diễn tập).
- **Phải chấp nhận:**
  - Có thời gian chuyển chế độ bằng tay (phút).
  - Dữ liệu offline chỉ tươi bằng snapshot gần nhất. Lượng WIP tiêu thụ trong lúc emergency **không** được theo dõi tại chỗ, nên Main có thể từ chối khi import và sự kiện đó vào quarantine để người xử lý.
- **Ranh giới tin cậy:**
  - Token của node là quyền gửi công khẩn cấp cho các trạm được cấp grant; bảo vệ nó như mật khẩu (`0640`, chỉ service đọc).
  - Main không kiểm được PIN, chỉ kiểm được người kích hoạt còn hợp lệ. Vì vậy một node bị chiếm có thể khai người kích hoạt bất kỳ trong số activator.
  - Hash PBKDF2 của PIN nằm trên laptop, nên có thể bị dò offline: PIN ≥ 8 ký tự, đổi PIN khi mất laptop.
  - Mất hoặc nghi ngờ laptop: `POST /api/standby/v1/admin/nodes/<id>/revoke`. Lệnh vô hiệu token và thu hồi mọi grant; import sau đó trả 401.
- **Rủi ro còn lại:** xem `BACKLOG.md`. Đó là đĩa đơn chưa mã hóa, ESP chưa tích hợp, chưa có UI admin quarantine (mới có API), chưa có Windows, và chưa nghiệm thu trên laptop thật.

## Thay đổi so với ADR-001 (impact)
| Hạng mục ADR-001 | ADR-002 |
| --- | --- |
| Mọi kiosk luôn ghi qua LR | Chỉ khi emergency được bật tay; bình thường ghi Main |
| Lease gia hạn liên tục 60 s, hết hạn 72 h | Grant có hạn (mặc định 30 ngày), đi trong snapshot; fencing bằng epoch + thu hồi + `max_seq` của handback |
| `POST /api/edge/v1/sync` liên tục | `POST /api/standby/v1/import` chỉ khi Main đã phục hồi; batch 25 |
| Kiosk trỏ về LR thường trực | Firefox kiosk trỏ trang loopback của standby **chỉ trong emergency** (thao tác tay theo runbook); trang cloud giữ nguyên lúc bình thường |
| Mini PC + UPS | Laptop Web Kiosk hiện có (Ubuntu, systemd), pin làm UPS; chưa đo thời gian pin |
