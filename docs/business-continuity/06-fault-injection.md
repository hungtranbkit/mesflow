# 06: Fault injection trên DEV

**Chỉ chạy trên DEV / bench.** Không chạy trên production, không dùng credential production, không flash thiết bị production.

**Mỗi phép thử ghi:** commit/artifact hash, thời điểm UTC, số sự kiện tạo / ACK / sync, tổng sản lượng theo `session_key` trước và sau. **PASS chung:**
- không mất sự kiện đã ACK;
- không nhân đôi phiên/sản lượng;
- không có phiên vi phạm QC hold;
- trạng thái và lý do hiển thị đúng.

| ID | Lỗi tiêm | Cách tiêm (DEV) | Kỳ vọng | Áp dụng được hôm nay? |
| --- | --- | --- | --- | --- |
| FI-01 | Kill app cloud | `docker kill` app DEV giữa batch sync | LR/ESP giữ outbox; khi app lên: `duplicate` cho phần đã commit, `accepted` cho phần còn lại | ESP: có (journal); LR: sau P0-02 |
| FI-02 | DB corruption / restore | restore DEV DB từ dump cũ 2 h + bump `generation_id` | reconcile phát hiện thiếu; LR gửi lại; tổng khớp | backend có reconcile; firmware **chưa** (P0-06) |
| FI-03 | Bad release | deploy DEV image trả 500 cho sync | sàn xưởng không ảnh hưởng; rollback Agent; outbox xả | có (Agent rollback) |
| FI-04 | WAN cut 72 h | chặn egress của LR (firewall DEV) 72 h, tải giả lập 30 kiosk | LR chạy đủ 72 h; snapshot đi đúng soft/hard; QC hold 12 h fail-closed; sync xong sau khi mở | sau P0-02..P0-04 |
| FI-05 | Power loss | cắt điện LR khi đang ghi (relay), 50 lần; cắt điện ESP (ESP #67 G1) | journal không hỏng; sự kiện đã ACK còn nguyên; bản ghi dở bị bỏ sạch (CRC) | ESP: theo #67/#68; LR: sau P0-02 |
| FI-06 | Partition | cắt LAN giữa nhóm kiosk và LR; đồng thời revoke lease thử | ESP journal; không có hai chủ; sự kiện epoch cũ → `FENCED` + quarantine | sau P0-07 |
| FI-07 | Local runtime dead | tắt hẳn LR, chuyển kiosk sang cloud theo RB-4 | phiên mở được đóng đúng chủ; không phiên đôi | sau P0-07 |
| FI-08 | Duplicate / lost ACK | proxy DEV bỏ 30 % response, nhân đôi 10 % request, đảo thứ tự | `duplicate` đúng kết quả gốc; FINISH trước START → `transient` → OK | backend: có (`offline_sync.py`); LR: sau P0-02 |
| FI-09 | Disk full | lấp đĩa LR đến 85/95 % | START bị chặn đúng ngưỡng; FINISH vẫn nhận; không xóa chưa sync | sau P0-02 |
| FI-10 | Clock drift | lệch đồng hồ kiosk ±10 phút, LR ±2 phút | `time_source=EDGE` khi vượt; thứ tự theo sequence | backend có skew policy |
| FI-11 | Snapshot giả / lùi version | đẩy snapshot ký sai, version cũ | bị từ chối, giữ bản cũ, báo động | sau P0-03 |
| FI-12 | Revoke NV giữa ca | thu hồi NV khi đang có phiên mở, WAN mất rồi có | START mới bị chặn ngay khi nhận revoke; phiên mở FINISH được, gắn cờ | sau P0-03 |

**Công cụ:**
- runner trong QA Center (Playwright cho Web kiosk);
- script tải giả lập kiosk (HTTP);
- relay/hub PPPS cho mất điện (ESP #67);
- toxiproxy (hoặc tương đương) cho mất/nhân đôi ACK.
