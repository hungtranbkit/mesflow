# 05: Vận hành: backup/restore, RTO/RPO, disk-full, observability, auth, release, threat model, runbook

## 1. Backup / restore
| Đối tượng | Hiện tại (AS-IS) | TO-BE |
| --- | --- | --- |
| Postgres cloud | `pg_dump` hằng ngày 02:17, giữ 14 bản, mặc định **cùng host** (`scripts/backup-db.sh`, `install-backup-db-cron.sh:36`). Có restore drill (`restore-drill.sh`). Production: **CHƯA XÁC MINH** | giữ `pg_dump` hằng ngày + **WAL archiving / PITR** (RPO ≤ 5 phút) + bản sao **off-host** mã hóa (ngoài nhà cung cấp VPS) + restore drill hằng tháng có biên bản |
| Journal LR | chưa có | journal append-only là nguồn sự thật. Snapshot SQLite mỗi giờ + sao chép journal sang **USB/NAS thứ hai trong xưởng** mỗi 15 phút. Cloud là bản sao thứ ba khi đã sync |
| Cấu hình/khóa LR | chưa có | backup mã hóa (khóa riêng tư LR **không** rời thiết bị; nếu mất thì đăng ký LR mới, §5) |
| Snapshot đã ký | không | LR giữ 3 version gần nhất cho mỗi loại |

## 2. RTO/RPO theo mô hình lỗi (mục tiêu TO-BE)
RPO tính cho **sự kiện đã ACK cho người vận hành**.

| Lỗi | RTO sàn xưởng | RPO sự kiện | Ghi chú |
| --- | --- | --- | --- |
| Mất WAN ≤ 72 h | 0 | 0 | LR tự chạy |
| Cloud app chết / release lỗi | 0 (sàn xưởng); cloud: rollback ≤ 30 phút | 0 | outbox giữ |
| Cloud DB hỏng | 0 (sàn xưởng); cloud: restore PITR ≤ 4 h | 0 cho sàn xưởng (LR gửi lại qua reconcile); cloud ≤ 5 phút trước khi có LR replay | dựa vào `generation_id` + reconcile |
| LR chết (phần cứng) | ≤ 15 phút sang thủ công; ≤ 2 h thay LR dự phòng | sự kiện đã `SYNCED`: 0; chưa sync: phục hồi từ bản sao journal thứ hai (≤ 15 phút), và từ journal ESP nếu còn | |
| Mất điện xưởng | theo điện lưới; LR an toàn nhờ UPS + tắt máy | 0 | FI-05 |
| Hỏng một kiosk | ≤ 10 phút (ESP dự phòng / Web kiosk) | phiên mở trên kiosk hỏng: đã ở LR nên 0 | |
| Phân vùng LAN (kiosk ↔ LR) | ESP tự journal; Web kiosk dừng ở vùng bị cắt | 0 với ESP | |

## 3. Disk-full và tài nguyên
| Ngưỡng (LR) | Hành vi |
| --- | --- |
| < 70 % | bình thường |
| ≥ 70 % | cảnh báo; dọn bản sao/snapshot cũ đã sync |
| ≥ 85 % | **chỉ nhận FINISH và sự kiện đóng phiên**; START mới trả `DISK_FULL_READONLY` |
| ≥ 95 % | chế độ chỉ đọc; báo động đỏ; journal dự trữ 1 GB (file đặt sẵn) được giải phóng để ghi sự kiện đóng phiên |

Không bao giờ xóa bản ghi journal **chưa sync**.
- ESP: journal 500 sự kiện; khi gần đầy thì hiển thị và từ chối START mới. Cơ chế này đã có một phần; cần xác minh trên phần cứng (G1 ESP #67).
- Cloud: theo dõi dung lượng volume Postgres và backup (CHƯA XÁC MINH trên production).

## 4. Observability
- **LR `GET /edge/v1/health`:**
  - trạng thái chế độ, `outbox_depth`, `oldest_unsynced_age`;
  - tuổi và hạn từng loại snapshot, `lease_valid_until`;
  - dung lượng journal, lỗi fsync, độ lệch NTP;
  - số kiosk online.
- **Cảnh báo:**
  - outbox > 0 quá 30 phút khi có WAN;
  - snapshot quá soft-expiry;
  - lease < 12 h;
  - disk ≥ 70 %;
  - sự kiện quarantine mới;
  - kiosk mất heartbeat > 5 phút.
- **Kênh cảnh báo:**
  - **cục bộ** (màn hình LR, đèn/còi tùy chọn), vì phải chạy khi mất WAN;
  - cloud (dashboard kiosk-management đã có).
- **Nhật ký có cấu trúc:** không chứa token, QR gốc hay dữ liệu cá nhân, chỉ hash/ID.

## 5. Auth cục bộ
| Chủ thể | Cơ chế |
| --- | --- |
| Kiosk → LR | credential thiết bị do LR cấp lúc enroll (USB/QR có mặt vật lý), lưu cục bộ; LR ghi `device_id` ↔ token hash; thu hồi trên LR |
| Người vận hành tại LR | tài khoản cục bộ (giám sát ca, bảo trì); mật khẩu băm Argon2; không đồng bộ mật khẩu từ cloud; quyền nhỏ: xem trạng thái, nhập phiếu (2 người), tạm khóa kiosk |
| LR → cloud | mTLS bằng khóa riêng của LR (sinh trên máy, không xuất), chứng chỉ do CA của cloud cấp khi đăng ký site; thu hồi = revoke lease + chứng chỉ |
| Công nhân | thẻ QR NV như hiện nay; quyền thao tác theo snapshot `permissions` |

## 6. Phát hành độc lập
- **LR:**
  - artifact ký số;
  - phân vùng A/B hoặc container có tag bất biến;
  - **rollback 1 bước** cục bộ không cần cloud;
  - migrate journal/SQLite chỉ **forward-compatible + đọc được bởi bản trước** (như journal ESP #63).
- **Phát hành độc lập:**
  - LR, cloud và firmware có lịch riêng, ràng buộc chỉ qua **contract version** (`schema` trong 04);
  - cloud phải chấp nhận **N và N−1** của `floor_event`.
- **Cổng phát hành:** fault-injection 06 phải PASS trên DEV với artifact đúng hash.

## 7. Threat model (rút gọn, STRIDE)
| Mối đe dọa | Vector | Kiểm soát |
| --- | --- | --- |
| Giả mạo kiosk | thiết bị lạ trên LAN gửi sự kiện | credential thiết bị + enroll có mặt vật lý; VLAN kiosk; allowlist |
| Giả mạo LR / snapshot | LR giả đẩy sự kiện; snapshot sửa đổi | mTLS LR; snapshot ký Ed25519, version tăng; batch ký |
| Sửa đổi journal | truy cập vật lý mini PC | đĩa mã hóa (TPM/khóa máy), CRC + chuỗi hash journal, tủ khóa |
| Chối bỏ | công nhân chối thao tác | journal append-only có hash chain, `evidence.source`, nhật ký người nhập phiếu |
| Lộ thông tin | QR/NV trên log, token trong log | chỉ hash/ID; quét log định kỳ; repo public không chứa cấu hình site |
| DoS | flood từ LAN, disk-full | rate limit theo thiết bị, ngưỡng §3 |
| Leo quyền | tài khoản cục bộ làm thay quản trị | LR không sửa master data; quyết định QC chỉ ở cloud |
| Split-brain | hai chủ ghi cùng phiên | lease + fencing (04 §7), không tự failover |
| Replay | phát lại sự kiện cũ | idempotency `event_id` + payload hash + `device_seq` |
| Chuỗi cung ứng | artifact LR/firmware bị thay | build tái lập + ký + kiểm hash trước cài (như ESP #67) |

## 8. Runbook (tóm tắt; mỗi bước có người chịu trách nhiệm)
| # | Tình huống | Bước |
| --- | --- | --- |
| RB-1 | Mất WAN | xác nhận LR `WAN_DOWN`; **không làm gì với kiosk**; theo dõi tuổi snapshot; nếu > 48 h thì chuẩn bị làm mới snapshot qua USB có chữ ký (RB-6) |
| RB-2 | Cloud lỗi sau release | rollback cloud qua Agent (`manual_rollback`); xác nhận outbox LR giảm; kiểm quarantine |
| RB-3 | Cloud DB restore | restore PITR → bump `generation_id` → LR reconcile → so tổng phiên/sản lượng theo ca với báo cáo LR |
| RB-4 | LR chết | (a) ESP tự journal; (b) mở phiếu giấy cho Web kiosk; (c) thay LR dự phòng: khôi phục journal từ bản sao thứ hai → đăng ký `edge_id` mới → revoke lease cũ → kiosk enroll lại; (d) nhập phiếu |
| RB-5 | Mất điện | UPS giữ LR; khi UPS < 20 % thì LR tự tắt; khi có điện lại thì kiểm `health`, fsync OK, outbox |
| RB-6 | Làm mới snapshot không có WAN | admin xuất snapshot ký từ cloud (nơi khác có mạng) sang USB → nạp vào LR → LR kiểm chữ ký/version |
| RB-7 | Quarantine | người duyệt xem lý do → sửa master data trên cloud → phát lại; hoặc hủy có lý do (audit) |
| RB-8 | Disk ≥ 85 % | dọn bản sao cũ đã sync; nếu outbox lớn và không có WAN thì gắn ổ ngoài làm bản sao, **không xóa** chưa sync |
| RB-9 | Thay kiosk ESP | lấy ESP dự phòng đã enroll với LR → xác minh danh tính (MAC qua udev, như ESP #68) → đặt vào trạm; ESP cũ: giữ nguyên để lấy journal |
