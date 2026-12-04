# 07: Backlog P0/P1

> **ĐÃ BỊ THAY THẾ một phần (2026-12-03):** Các hạng mục P0-02/P0-08 (outbox mọi sự kiện, web kiosk ghi qua LR) thuộc phương án edge-first, đã bị thay bằng **Main-first + Local Standby / Emergency on-demand** ([09](09-main-first-local-standby.md); hiện thực: [ADR-002](../../standby/docs/ADR-002-local-standby.md)). Giữ lại làm tham khảo.

**Ước lượng:** ngày-người (d), cho một kỹ sư đã quen codebase.

**Định nghĩa ưu tiên:**
- **P0** = cần cho mục tiêu "72 h không cloud, không bỏ QC, không mất/đôi dữ liệu".
- **P1** = cần trước khi coi là vận hành ổn định.

## Trạng thái hiện có (tóm tắt)
| Hạng mục | ĐÃ CÓ | CHƯA CÓ | CHƯA XÁC MINH |
| --- | --- | --- | --- |
| Journal + idempotent sync (ESP ↔ cloud) | ✅ | | hành vi mất điện trên phần cứng (ESP G1) |
| Server switch có journal (ESP #63) | ✅ | | phần cứng |
| DR generation/reconcile | backend ✅ | firmware | |
| Local Runtime | | ❌ | |
| Snapshot ký / QC / quyền offline | | ❌ | |
| Web kiosk offline | | ❌ | |
| Backup DB hằng ngày + drill | ✅ (script) | PITR, off-host | production đang chạy backup? |
| Fencing / lease | | ❌ | |

## P0
| ID | Hạng mục | Phụ thuộc | Ước lượng | Tiêu chí nghiệm thu |
| --- | --- | --- | --- | --- |
| P0-01 | ADR-001 được duyệt + chọn phần cứng LR (mini PC, UPS, switch) | — | 2 d | biên bản duyệt; BOM; sơ đồ mạng xưởng (lưu riêng, không public) |
| P0-02 | Local Runtime lõi: journal append-only + fsync + CRC/hash chain, `POST /edge/v1/events`, ACK bền, outbox, health | P0-01 | 15 d | FI-01/05/08/09 PASS trên DEV; 0 mất/0 đôi qua 10.000 sự kiện có lỗi tiêm |
| P0-03 | Snapshot v1 có chữ ký (cloud publisher + LR verifier) gồm employees/permissions/orders_ops/qc_holds/revocations, soft/hard expiry, quarantine | P0-02 | 12 d | FI-11/12 PASS; snapshot giả/lùi bị từ chối; QC hold fail-closed |
| P0-04 | Áp quy tắc tại LR (NV active/revoke, quyền, PO/op startable, op tiền nhiệm, QC hold) dùng **cùng bảng quyết định** với cloud (bộ test contract dùng chung) | P0-03 | 10 d | cùng 200+ ca test cho kết quả giống nhau ở LR và cloud |
| P0-05 | Sự kiện v2 + `POST /api/edge/v1/sync` (cloud), chấp nhận N/N−1; ESP gửi `operation_id`/`employee_id` (backend đã sẵn sàng) | P0-02 | 8 d (cloud 5, firmware 3) | contract test; ESP replay không đổi kết quả cũ |
| P0-06 | DR end-to-end: generation bump → LR (và ESP) reconcile → gửi lại phần thiếu | P0-05 | 6 d | FI-02 PASS: tổng phiên/sản lượng khớp 100 % |
| P0-07 | Lease + fencing (`lease_epoch`, revoke, `FENCED`, quarantine) | P0-05 | 8 d | FI-06/07 PASS; không bao giờ hai chủ cùng epoch |
| P0-08 | Web kiosk phục vụ từ LR (HTTPS, camera/USB HID/nhập tay) | P0-02, P0-04 | 8 d | chạy khi WAN cắt; nhập tay có xác nhận 2 bước |
| P0-09 | Backup cloud: WAL archiving/PITR + bản sao off-host mã hóa + drill hằng tháng | — | 5 d | drill PITR có biên bản; RPO ≤ 5 phút đo được |
| P0-10 | Nghiệm thu ESP 5.6.17 (G1–G4, ESP #67/#68), điều kiện để dùng switch có journal chuyển kiosk sang LR | phần cứng + go của owner | theo lane phần cứng | G1–G4 ký |
| P0-11 | Runbook RB-1..RB-9 + diễn tập 72 h trên DEV (FI-04) | P0-02..P0-08 | 5 d | diễn tập 72 h PASS, biên bản |

## P1
| ID | Hạng mục | Phụ thuộc | Ước lượng | Tiêu chí |
| --- | --- | --- | --- | --- |
| P1-01 | Observability: cảnh báo cục bộ + cloud, dashboard LR | P0-02 | 4 d | mọi cảnh báo §4 (05) được kích hoạt trong FI |
| P1-02 | Auth cục bộ (tài khoản LR, 2 người cho phiếu, enroll thiết bị vật lý) | P0-02 | 5 d | pentest nội bộ cơ bản; không có mật khẩu mặc định |
| P1-03 | Phát hành LR độc lập: artifact ký, A/B rollback, migrate tương thích ngược | P0-02 | 5 d | rollback 1 bước không cần cloud (FI-03 cho LR) |
| P1-04 | Disk-full ngưỡng 70/85/95 + dự trữ | P0-02 | 2 d | FI-09 PASS |
| P1-05 | Bản sao journal thứ hai trong xưởng (USB/NAS) + khôi phục | P0-02 | 3 d | RB-4 diễn tập: RPO ≤ 15 phút |
| P1-06 | ESP: sửa cắt QR ≥ 96 byte (#69), token label atomic (#66); cache lớn hơn hoặc dùng LR lookup thay cache | P0-10 | 5 d | test biên; không truncation |
| P1-07 | Phiếu giấy: mẫu có mã duy nhất, UI nhập lại `MANUAL_ENTRY` | P0-05 | 3 d | idempotent theo `ticket_no` |
| P1-08 | Tài liệu DR bị thiếu (`reports/KIOSK_OFFLINE_DR_SYNC_AUDIT.md`) được khôi phục hoặc thay bằng 04 | — | 1 d | không còn tham chiếu gãy |
| P1-09 | Kiosk runtime v2 nói chuyện với LR (dài hạn) | P0-05 | ước lượng sau | theo repo v2 |

## Đường găng
P0-01 → P0-02 → (P0-03 → P0-04) ∥ P0-05 → P0-06/P0-07 → P0-08 → P0-11. P0-09 và P0-10 chạy song song.

Tổng P0 (không tính P0-10): **≈ 79 d**. Với 2 kỹ sư song song: ≈ 8–10 tuần lịch, chưa tính rủi ro.

## Blocker / cần quyết định
1. **Duyệt ADR-001** (owner/admin): chọn edge-first và phạm vi failover.
2. **Phần cứng và mạng xưởng:** mini PC, UPS, VLAN; quyền truy cập mạng xưởng.
3. **Chính sách QC:** danh sách op `requires_qc_release`, hạn 12 h có phù hợp không.
4. **Production:** xác minh backup production đang chạy và có bản off-host (cần người có quyền production).
5. **Nghiệm thu phần cứng ESP** (G1–G4) cần board dự phòng + go của owner.
