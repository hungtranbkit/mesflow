# ADR-001: Chiến lược liên tục sản xuất tại xưởng

- **Trạng thái:** ĐỀ XUẤT (chờ owner/admin duyệt). Ngày 2026-12-03.

> **ĐÃ BỊ THAY THẾ (2026-12-03):** admin chốt **Main-first + Local Standby / Emergency on-demand** trên laptop Web Kiosk (PR #79, comment `7376175389`). Mục "Quyết định" dưới đây (edge-first liên tục) **không còn hiệu lực**. Xem [09-main-first-local-standby.md](09-main-first-local-standby.md). Phần bối cảnh và so sánh vẫn dùng làm tham khảo.
- **Bối cảnh:** xem [01-as-is-audit.md](01-as-is-audit.md) §6 (G1–G8).
  - Yêu cầu: xưởng tiếp tục ghi nhận START/FINISH **72 h** khi không có cloud.
  - Không bỏ qua QC/an toàn.
  - Không mất hoặc nhân đôi công.
  - Không split-brain.
  - Runtime tại xưởng **không dùng chung code/DB/auth/cloud** với MESFlow trung tâm, để một lỗi chung không đánh sập cả hai.

## Phương án
| Tiêu chí | A. Edge-first journal (Local Runtime là nơi ghi chính cho sàn xưởng) | B. Controlled failover (bản sao MESFlow ở xưởng, chuyển vai trò khi cloud chết) | C. Thủ công (giấy/Excel, nhập lại) |
| --- | --- | --- | --- |
| Tiếp tục khi mất WAN | **có, ngay lập tức** (không cần quyết định) | có, sau khi chuyển vai trò (phút, có người quyết) | có, chậm, dễ sai |
| Độc lập khỏi lỗi chung (code/DB/release) | **cao**: code, DB và release riêng | **thấp**: cùng code/schema, một bản release lỗi làm hỏng cả hai | cao |
| Nguy cơ split-brain | thấp: mỗi đối tượng có **một chủ ghi**, ownership/fencing rõ (04 §7) | **cao**: hai DB đầy đủ cùng nhận ghi; cần quorum/fencing toàn cục | không |
| Thực thi QC/an toàn khi offline | có: cache QC/hold/quyền **ký số, có hạn** (03 §4) | có (bản sao đầy đủ), nếu replica mới | dựa vào con người |
| Mất dữ liệu | RPO sự kiện ≈ 0 trên LAN (ACK bền, 04 §3) | phụ thuộc độ trễ replication (async) | cao |
| Failback | **chỉ đồng bộ** (idempotent, đã có nền ở backend) | phức tạp: rebase hai lịch sử | nhập lại tay |
| Chi phí xây | trung bình: dịch vụ nhỏ + cache + sync | cao: replication, promote/demote, kiểm thử DR | thấp |
| Vận hành | thấp sau khi ổn định | cao (diễn tập DR định kỳ) | cao khi sự cố |

## Quyết định (đề xuất)
**Chọn A làm lớp chính**, dùng **B có giới hạn** cho quyền ghi theo đối tượng, và **C làm lớp cuối**:

1. **Local Runtime (LR)** tại xưởng: mini PC + UPS, LAN HTTPS.
   - Nhận mọi sự kiện sàn xưởng: ESP, Web kiosk, nhập tay.
   - ACK chỉ sau fsync vào journal.
   - Áp quy tắc từ **snapshot đã ký** (nhân viên, PO/op, QC/hold, quyền), rồi đẩy lên cloud qua `/station/events/sync` mở rộng (idempotent).
   - LR **không** chứa code MESFlow, không dùng DB MESFlow, không dùng auth cloud. Nó có khóa và tài khoản riêng.
2. **Cloud MESFlow** vẫn là chủ dữ liệu master (NV, PO, op, QC, quyền) và là nơi duy nhất **ra quyết định quản trị**: đóng PO, duyệt QC, sửa số liệu.
3. **Ownership/fencing** (04 §7):
   - Mỗi phiên làm việc thuộc **một** LR, theo `site_id` và `epoch`.
   - Cloud chỉ nhận sự kiện của phiên từ chủ hiện tại.
   - Chuyển chủ cần lease hết hạn cộng một quyết định có fencing token tăng dần.
4. **Thủ công:** khi LR chết, dùng phiếu giấy có mã phiếu duy nhất, rồi nhập lại qua UI có cờ `source=MANUAL` và hai người xác nhận (05 §8).

## Hệ quả
- **Có lợi:**
  - Mất WAN không còn là sự cố sản xuất.
  - Lỗi phát hành cloud không chặn sàn xưởng.
  - Quy tắc được áp **ngay lúc quét** (sửa G3).
- **Phải làm:**
  - Hợp đồng sự kiện v2 (04), snapshot ký số, lease/fencing.
  - ESP và Web kiosk trỏ về LR (cloud làm dự phòng thứ hai hoặc tắt hẳn, theo 03 §6).
  - Vận hành thêm một thiết bị: backup, theo dõi, cập nhật độc lập.
- **Không làm:**
  - Không replicate DB MESFlow xuống xưởng.
  - LR không tự sửa master data.
  - Không có chế độ "LR quyết định thay cloud" cho QC: hết hạn snapshot thì **khóa** (03 §4).

## Các phương án bị loại
- **Chỉ mở rộng cache ESP:** không giải quyết Web kiosk, giới hạn RAM/flash, và không có điểm áp quy tắc chung.
- **Kiosk runtime v2 thay ESP legacy ngay:** repo ghi "DO NOT DEPLOY TO PRODUCTION"; giữ làm hướng dài hạn, khi nó nói chuyện với LR.
