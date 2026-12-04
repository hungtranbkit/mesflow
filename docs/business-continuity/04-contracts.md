# 04: Event / API / state contracts

## 1. Định danh ổn định
| ID | Sinh ở | Dạng | Bất biến |
| --- | --- | --- | --- |
| `site_id` | cloud khi đăng ký LR | `SITE-<ulid>` | không đổi trong đời LR |
| `edge_id` | LR, lần cài đầu | ULID + khóa Ed25519 của LR | đổi khi thay LR → đăng ký lại |
| `device_id` | thiết bị (ESP: UUID đã có; Web: UUID lưu bền) | UUID | gắn với credential thiết bị |
| `event_id` | **nơi phát sinh** (kiosk) | UUIDv7 (ESP hiện dùng ID riêng: giữ tương thích, map 1-1) | không bao giờ tái dùng |
| `device_seq` | kiosk, tăng đơn điệu, bền qua reboot | u64 | (device_id, device_seq) duy nhất |
| `edge_seq` | LR, tăng đơn điệu | u64 | thứ tự gửi cloud |
| `session_key` | kiosk lúc START | `device_id:event_id(START)` | FINISH tham chiếu cái này, không tham chiếu ID server |
| `employee_id`, `operation_id`, `production_order_id` | cloud | integer PK | **bắt buộc** trong sự kiện v2; QR chỉ là bằng chứng phụ |
| `snapshot_version` | cloud | per-type u64 | chỉ tăng |
| `lease_epoch` | cloud | u64 | fencing token (§7) |

## 2. Sự kiện sàn xưởng v2 (JSON Schema rút gọn)
```json
{
  "schema": "mesflow.floor_event/2",
  "event_id": "0192…uuidv7",
  "event_type": "START | FINISH | PAUSE | RESUME | SCRAP | MANUAL_ENTRY | DEVICE_ERROR",
  "site_id": "SITE-…", "device_id": "…", "device_seq": 1234, "boot_id": "…",
  "session_key": "device:event",
  "employee_id": 51, "operation_id": 3730, "production_order_id": 812,
  "evidence": {"employee_qr_sha256": "…", "operation_qr_sha256": "…", "source": "SCANNER|CAMERA|USB_HID|MANUAL"},
  "quantities": {"good": 0, "defect": 0, "rework": 0},
  "time": {"device_utc": "2026-12-03T08:00:00Z", "quality": "synced|estimated|unknown", "edge_utc": "…"},
  "snapshot": {"employees": 41, "permissions": 9, "orders_ops": 210, "qc_holds": 77},
  "edge": {"edge_id": "…", "edge_seq": 99881, "accepted_at": "…", "lease_epoch": 7},
  "manual": {"ticket_no": null, "entered_by": null, "verified_by": null}
}
```
- QR gốc **không** gửi lên cloud: chỉ gửi hash, kèm ID đã resolve tại LR. Không có dữ liệu cá nhân thừa.
- `payload_hash = sha256(canonical JSON trừ trường edge.*)`. Đây là khóa so sánh idempotency, như backend đang làm (`offline_sync.py:84`).

## 3. ACK bền
| Chặng | ACK nghĩa là | Điều kiện |
| --- | --- | --- |
| Kiosk → LR | `ACCEPTED_LOCAL`: sự kiện **đã fsync** vào journal LR và **đã qua quy tắc** | journal append + fsync thành công |
| LR → Cloud | `accepted`/`duplicate` per event: **đã commit** vào DB cloud | giống backend hiện tại |
| Kiosk xóa bản ghi khỏi journal riêng | chỉ sau `ACCEPTED_LOCAL` | ESP giữ đến khi có ACK |
| LR đánh dấu synced | chỉ sau `accepted`/`duplicate` từ cloud | outbox giữ đến lúc đó |

**Mất ACK:** người gửi không nhận được phản hồi thì **gửi lại nguyên văn** cùng `event_id`. Bên nhận trả về **cùng kết quả** (`duplicate` + kết quả gốc). Khác `payload_hash` thì trả `IDEMPOTENCY_PAYLOAD_CONFLICT` và đưa vào **quarantine**; không ghi đè.

## 4. Idempotency, trùng lặp, thứ tự
- **Khóa:**
  - `event_id` (toàn cục);
  - `(device_id, device_seq)` (chống tái dùng sequence; backend đã có `LOCAL_SEQUENCE_CONFLICT`);
  - `(edge_id, edge_seq)`.
- **Trùng do quét hai lần:** LR từ chối START thứ hai cho cùng `employee_id` khi phiên đang mở, với `ALREADY_OPEN`, trả `session_key` hiện có. Đây là trùng nghiệp vụ, khác với trùng truyền tải.
- **Thứ tự:**
  - cloud áp theo `edge_seq` trong một `edge_id`;
  - FINISH trước START (do mất gói) → `transient` (chờ), không `rejected`;
  - tối đa N lần hoặc T giờ, rồi quarantine `ORPHAN_FINISH`.
- **Batch:** giữ giới hạn 25/lần như hiện tại (`execution.py:628`). Một sự kiện lỗi không chặn sự kiện sau, **trừ** khi cùng `session_key`.

## 5. Thời gian và lệch đồng hồ
- LR là nguồn thời gian LAN: NTP server nội bộ. LR tự đồng bộ NTP Internet khi có mạng, và giữ RTC.
- Mỗi sự kiện mang `device_utc` + `quality` và `edge_utc` (giờ LR lúc nhận).
- **Cloud dùng `device_utc` nếu `synced`** và nằm trong [edge_utc − 5 phút, edge_utc + 5 phút]. Ngược lại dùng `edge_utc`, gắn `time_source=EDGE`.
- Quy tắc skew hiện có (`time_policy.py:69-70`: tương lai ≤ 5 phút, quá khứ ≤ 30 ngày) vẫn áp ở cloud.
- Thứ tự logic **không** dựa vào đồng hồ, chỉ dựa vào `device_seq`/`edge_seq`.

## 6. Snapshot có chữ ký
```json
{
  "schema": "mesflow.edge_snapshot/1",
  "site_id": "SITE-…", "type": "qc_holds", "version": 77,
  "issued_at": "…", "soft_expires_at": "…", "hard_expires_at": "…",
  "key_id": "snap-2026-12", "items": ["…"],
  "sig": "base64(Ed25519(canonical(payload without sig)))"
}
```
- **LR chấp nhận** khi:
  - chữ ký hợp lệ với khóa trong trust store, và khóa chưa bị thu hồi;
  - `site_id` khớp;
  - `version` > version hiện tại;
  - `issued_at` ≤ giờ LR + 5 phút.
- **Không thỏa:** quarantine snapshot, giữ bản cũ, báo động.
- **Xoay khóa:** hai khóa song song trong một chu kỳ; danh sách thu hồi đi kèm.

## 7. Ownership và fencing (chống split-brain)
- **Đơn vị sở hữu:** `session_key`, tức một phiên làm việc. Chủ = `edge_id` đã nhận START.
- **Lease:** LR giữ `site lease` từ cloud: `lease_epoch`, `valid_until` (gia hạn mỗi 60 s khi có mạng, hết hạn sau **72 h** không gia hạn).
- **Fencing:** cloud ghi nhận sự kiện của phiên **chỉ khi** `event.edge.lease_epoch` ≥ epoch đã ghi cho phiên và `edge_id` = chủ. Sự kiện epoch cũ bị trả `FENCED` và vào quarantine.
- **Chuyển chủ** (LR chết, kiosk chuyển thẳng cloud, hoặc thay LR):
  1. Admin bấm "Thu hồi lease site X" trên cloud. Cloud tăng `lease_epoch` và đánh dấu mọi phiên mở của LR cũ `FENCED_PENDING`.
  2. Phiên mở được **đóng có kiểm soát**: nhập FINISH thủ công có xác nhận, hoặc LR cũ đồng bộ nốt nếu sống lại. Sự kiện LR cũ có epoch cũ bị FENCED, và chỉ được nhập qua đường reconciliation có người duyệt.
  3. Không bao giờ có hai chủ cùng epoch. **Không tự động failover theo heartbeat** (tránh phân vùng mạng tạo hai chủ).

## 8. API
| Endpoint | Ai gọi | Auth | Ghi chú |
| --- | --- | --- | --- |
| `POST /edge/v1/events` | kiosk → LR | credential thiết bị do LR cấp (token + device_id), HTTPS LAN | trả `ACCEPTED_LOCAL` / 409 `reason_code` |
| `GET /edge/v1/session/{session_key}` | kiosk → LR | như trên | phục hồi trạng thái sau reboot |
| `GET /edge/v1/health` | giám sát | read-only token | trạng thái, outbox, tuổi snapshot, lease |
| `POST /api/edge/v1/sync` | LR → cloud | mTLS (chứng chỉ LR) + chữ ký batch | per-event kết quả như `/station/events/sync` |
| `GET /api/edge/v1/snapshots?type=&since=` | LR → cloud | mTLS | trả snapshot ký |
| `POST /api/edge/v1/lease/renew` | LR → cloud | mTLS | trả `lease_epoch`, `valid_until` |
| `POST /api/admin/sites/{id}/lease/revoke` | admin | đăng nhập + 2FA, audit | fencing |
| `POST /api/edge/v1/reconcile` | LR → cloud | mTLS | so manifest `edge_seq` min/max + danh sách `event_id` gần nhất, mở rộng `/kiosk/reconcile` hiện có (`execution.py:596`) |

**Reason code tối thiểu:**
- `EMPLOYEE_UNKNOWN`, `EMPLOYEE_REVOKED`, `NO_PERMISSION`;
- `OP_NOT_STARTABLE`, `QC_HOLD`, `QC_RELEASE_REQUIRED`;
- `SNAPSHOT_EXPIRED`, `ALREADY_OPEN`, `SESSION_UNKNOWN`;
- `FENCED`, `IDEMPOTENCY_PAYLOAD_CONFLICT`, `LOCAL_SEQUENCE_CONFLICT`, `DISK_FULL_READONLY`.

## 9. Failover / failback / reconciliation
| Tình huống | Trình tự |
| --- | --- |
| WAN mất | không cần failover; LR chạy tiếp; outbox tăng |
| WAN về | LR gia hạn lease → tải snapshot mới → gửi outbox theo `edge_seq` → reconcile manifest → cảnh báo nếu chênh |
| Cloud restore từ backup (DR) | admin bump `generation_id` (đã có) → LR thấy generation đổi → **reconcile**: cloud báo các `event_id` nó thiếu trong khoảng `edge_seq` → LR gửi lại từ journal (LR giữ journal ≥ thời hạn backup + 7 ngày) |
| LR chết, có cloud | (tùy chọn) revoke lease (§7) → kiosk chuyển `SERVER_BASE` sang cloud bằng cơ chế switch có journal (ESP #63) → làm việc trực tiếp |
| Failback về LR | LR mới đăng ký (`edge_id` mới), nhận lease epoch mới → kiosk chuyển lại → phiên mở trên cloud được đóng trên cloud; phiên mới mở trên LR. **Không di chuyển phiên đang mở giữa hai chủ.** |
| Phiếu giấy | nhập `MANUAL_ENTRY` qua LR (hoặc cloud nếu LR chết) với `ticket_no` duy nhất (idempotency) + 2 người |

## 10. Trạng thái sự kiện
```mermaid
stateDiagram-v2
  [*] --> CAPTURED: kiosk tạo (journal kiosk)
  CAPTURED --> ACCEPTED_LOCAL: LR fsync + quy tắc OK
  CAPTURED --> REJECTED_LOCAL: vi phạm quy tắc (không ghi)
  ACCEPTED_LOCAL --> SYNCED: cloud accepted/duplicate
  ACCEPTED_LOCAL --> RETRY: transient / mạng
  RETRY --> SYNCED
  ACCEPTED_LOCAL --> QUARANTINED: rejected / FENCED / payload conflict
  QUARANTINED --> RESOLVED: người duyệt (sửa master data rồi phát lại, hoặc huỷ có lý do)
```
