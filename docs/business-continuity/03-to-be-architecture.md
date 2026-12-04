# 03: Kiến trúc TO-BE: Local Runtime độc lập

> **ĐÃ BỊ THAY THẾ một phần (2026-12-03):** Toàn bộ kiến trúc "Local Runtime là nơi ghi chính" thuộc phương án edge-first, đã bị thay bằng **Main-first + Local Standby / Emergency on-demand** ([09](09-main-first-local-standby.md); hiện thực: [ADR-002](../../standby/docs/ADR-002-local-standby.md)). Giữ lại làm tham khảo.

## 1. Tổng quan
```mermaid
flowchart LR
  subgraph Xuong["Xưởng (LAN riêng, UPS)"]
    ESP["ESP kiosk<br/>+ ESP dự phòng"]
    WEB["Web kiosk<br/>camera / máy quét USB / nhập tay"]
    LR["Local Runtime<br/>mini PC + UPS<br/>HTTPS LAN"]
    J[("Journal append-only<br/>+ SQLite/WAL")]
    S[("Snapshot đã ký<br/>version + hạn dùng")]
    LR---J
    LR---S
    ESP -->|"HTTPS LAN"| LR
    WEB -->|"HTTPS LAN"| LR
  end
  subgraph Cloud["MESFlow trung tâm"]
    API["Sync API v2<br/>(idempotent, ACK)"]
    SNAP["Snapshot publisher<br/>(ký Ed25519)"]
    APP["MESFlow app + Postgres"]
  end
  LR -->|"outbox: events (mTLS)"| API --> APP
  SNAP -->|"signed snapshot"| LR
  APP-->SNAP
```

## 2. Local Runtime (LR): ranh giới độc lập
| Khía cạnh | Thiết kế | Vì sao |
| --- | --- | --- |
| Code | repo/dịch vụ riêng (đề xuất `mesflow-edge`), không import code MESFlow; chỉ chia sẻ **contract** (JSON Schema trong 04) | một bug hay release lỗi của MESFlow không lan sang |
| Lưu trữ | journal append-only (file có CRC từng bản ghi, fsync) + SQLite WAL làm index/trạng thái; **không** Postgres MESFlow | đơn giản, chịu mất điện tốt, khôi phục được từ journal |
| Auth | tài khoản và khóa cục bộ (04 §8, 05 §5); không phụ thuộc đăng nhập cloud | đăng nhập vẫn chạy khi mất WAN |
| Phần cứng | mini PC công nghiệp (SSD có PLP nếu được), **UPS** ≥ 30 phút cho LR + switch + AP, tự tắt an toàn khi UPS yếu | mất điện lưới không làm hỏng journal |
| Mạng | VLAN/LAN riêng cho kiosk; LR có HTTPS bằng CA nội bộ (ESP ghim CA/khóa), DNS cục bộ (`*.local` hoặc tên nội bộ); ra Internet chỉ qua cổng đi (outbound) tới Sync API | ESP đã hỗ trợ HTTP cho LAN private nhưng **yêu cầu HTTPS** ở TO-BE |
| Phát hành | pipeline và artifact riêng, ký số, rollback A/B (05 §6) | release độc lập |
| Dung lượng | 72 h × (≈ số kiosk × sự kiện/giờ); ví dụ 30 kiosk × 120 ev/h × 72 h ≈ 260k bản ghi × ~1 KB ≈ 0,3 GB; dự trữ ≥ 20× | disk-full có ngưỡng (05 §3) |

## 3. Thiết bị tại sàn
| Thiết bị | Vai trò TO-BE | Ghi chú |
| --- | --- | --- |
| ESP kiosk (5.6.x) | trỏ `SERVER_BASE` về LR; giữ journal riêng như lớp đệm khi LR chết; gửi `operation_id`/`employee_id` (backlog P0-05) | cơ chế đổi server có journal (#63) dùng được để chuyển cloud ↔ LR có kiểm soát |
| ESP dự phòng | đã enroll sẵn với LR (credential riêng), cất kho; thay trong ≤ 10 phút | checklist phần cứng ESP #67/#68 |
| Web kiosk | trang do **LR phục vụ** (không phải cloud); máy quét USB (bàn phím HID) hoặc camera; **nhập tay** có xác nhận | camera cần HTTPS (secure context) nên LR phải có HTTPS |
| Phiếu giấy | lớp cuối khi LR chết; mã phiếu in sẵn duy nhất | 05 §8 |

## 4. Cache có version: dữ liệu và chính sách
Snapshot do cloud phát hành, **ký Ed25519**, chia theo loại; mỗi loại có `version` tăng dần, `issued_at`, `expires_at`, `key_id`:

| Loại | Nội dung tối thiểu | Hết hạn mặc định | Khi quá hạn |
| --- | --- | --- | --- |
| `employees` | `employee_id`, mã, tên, QR hash, `active`, `revoked_at` | 72 h | NV mới không thêm được; NV có trong cache vẫn dùng đến **hard-expiry 96 h**, rồi khóa |
| `permissions` | `(employee_id, operation_family/op_id) → allowed`, chứng chỉ/kỹ năng có hạn | 72 h | **fail-closed**: START cần quyền sẽ bị từ chối |
| `orders_ops` | PO/op startable, `operation_id`, QR alias, op tiền nhiệm, trạng thái, hạn mức số lượng | 24 h (soft) / 72 h (hard) | soft: cảnh báo; hard: chỉ cho FINISH phiên đang mở, không START mới |
| `qc_holds` | op/PO đang **HOLD**, yêu cầu kiểm đầu (first-article), chặn an toàn | **12 h** | **fail-closed** cho op có cờ `requires_qc_release`; op khác chạy tiếp |
| `revocations` | thiết bị, nhân viên, khóa bị thu hồi | đẩy ngay khi có mạng; không có hạn | áp dụng ngay, không bao giờ "hết hạn để mở lại" |

**Quy tắc bất biến:**
- **Không bao giờ bỏ qua QC/an toàn.** Thiếu dữ liệu QC hợp lệ thì khóa op đó; không "cho qua rồi sửa sau".
- **Stale:**
  - quá soft-expiry: hiện cảnh báo trên kiosk và LR;
  - quá hard-expiry: theo bảng trên;
  - hết 72 h: chỉ còn FINISH phiên đang mở và nhập phiếu giấy.
- **Revoke:** có hiệu lực ngay khi nhận; phiên đang mở của NV bị thu hồi được phép FINISH nhưng bị gắn cờ xem xét.
- **Quarantine:**
  - snapshot ký sai, version lùi, hoặc `site_id` khác: **bỏ**, giữ bản cũ, báo động;
  - sự kiện cloud từ chối (`rejected`) vào hàng **quarantine** có lý do, không xóa (04 §6).

## 5. Luồng chính
```mermaid
sequenceDiagram
  participant K as Kiosk (ESP/Web)
  participant L as Local Runtime
  participant C as Cloud Sync API
  K->>L: POST /edge/v1/events (event_id, seq, ids, t_device)
  L->>L: validate theo snapshot ký (NV, quyền, op, QC hold)
  alt hợp lệ
    L->>L: append journal + fsync
    L-->>K: 201 ACK {event_id, edge_seq, status: ACCEPTED_LOCAL}
  else vi phạm quy tắc
    L-->>K: 409 {reason_code} (không ghi)
  end
  loop outbox (khi có WAN)
    L->>C: POST /api/edge/v1/sync (batch theo edge_seq, lease epoch)
    C-->>L: per-event {accepted|duplicate|rejected|transient}
    L->>L: đánh dấu synced / quarantine / thử lại
  end
```

## 6. Chế độ vận hành
```mermaid
stateDiagram-v2
  [*] --> NORMAL
  NORMAL --> WAN_DOWN: mất cloud (outbox tăng)
  WAN_DOWN --> NORMAL: sync xong (outbox = 0)
  WAN_DOWN --> DEGRADED_STALE: snapshot quá soft-expiry
  DEGRADED_STALE --> LOCKED_NEW_WORK: quá hard-expiry / 72 h
  LOCKED_NEW_WORK --> NORMAL: snapshot mới hợp lệ
  NORMAL --> LR_DOWN: LR chết
  LR_DOWN --> DIRECT_CLOUD: (tùy chọn) kiosk chuyển cloud có kiểm soát, cần chuyển chủ (04 §7)
  LR_DOWN --> MANUAL: không có cloud: phiếu giấy
  DIRECT_CLOUD --> NORMAL: failback (04 §9)
  MANUAL --> NORMAL: LR phục hồi + nhập phiếu
```

## 7. Độ bao phủ 72 h
| Điều kiện | Kiểm tra |
| --- | --- |
| Journal + dung lượng | ngưỡng disk-full (05 §3), test 72 h trong 06 (FI-09) |
| Snapshot | hard-expiry ≥ 72 h trừ `qc_holds` (12 h, fail-closed), có quy trình làm mới snapshot qua USB/offline có chữ ký (05 §8) |
| Điện | UPS + tự tắt; journal chịu mất điện (FI-05) |
| Thời gian | LR làm nguồn thời gian LAN (NTP nội bộ, có giờ RTC); ghi `time_quality` (04 §5) |
