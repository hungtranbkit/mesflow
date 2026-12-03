# 01: AS-IS audit (bằng chứng + ma trận phụ thuộc/lỗi)

Đường dẫn `B:` = `mesflow@099cfa9`, `E:` = `mesflow-esp32-kiosk@4c86ea6`, `R2:` = `mesflow-kiosk-runtime-v2@bccc1ea`, `A:` = `mesflow-agent@73dad38`.

## 1. Thành phần đang tồn tại
| Thành phần | Vai trò hiện tại | Trạng thái | Bằng chứng |
| --- | --- | --- | --- |
| MESFlow backend (Flask + Postgres 17, Docker compose) | nguồn sự thật duy nhất: master data, PO/op, phiên làm việc, QC, báo cáo | ĐÃ CÓ; production `.398`, `.399` chưa deploy | `B:compose.yml:3` (một container `postgres:17-alpine`), `B:PROJECT_CONTEXT.md:6` |
| ESP32 kiosk legacy (5.6.x) | quét thẻ/QR, START/FINISH, journal offline | ĐÃ CÓ; candidate 5.6.17 chưa nghiệm thu | `E:esp/mesflow_app.cpp` |
| Web kiosk (trình duyệt, camera jsQR) | quét bằng camera, START/FINISH | ĐÃ CÓ, **online-only** | `B:app/mesflow/web/static/kiosk.js:327` (`queue_size:0`), `:356-359` (mất mạng → lỗi), `:722-755` (thử lại thủ công); không có IndexedDB/Service Worker |
| Kiosk runtime v2 (ESP, thin client) | rebuild; journal crash-safe | ĐÃ CÓ ở repo riêng; **"DO NOT DEPLOY TO PRODUCTION"** | `R2:README.md:1-8`, `:202-207` |
| Deploy/OTA Agent | upload/validate/deploy/rollback app; OTA Agent cho ESP | ĐÃ CÓ | `A:deployment_platform.py:268` (`manual_rollback`), `:283` (`_rollback_after_failure`) |
| QA Center | chạy kiểm thử Playwright | ĐÃ CÓ | `mesflow-qa-center@3b90ba8` |
| Máy chủ tại xưởng / dự phòng | không có | **CHƯA CÓ** | không có thành phần, compose hay runbook nào |

## 2. Năng lực liên tục hiện có (đã xác minh trong code)
### ESP offline (PR #17 `898e356`, #18 `cb1cd1a`, #24 `777145c`)
| Năng lực | Trạng thái | Bằng chứng / giới hạn |
| --- | --- | --- |
| Journal offline bền (LittleFS), START/FINISH local-first | ĐÃ CÓ | `E:esp/mesflow_app.cpp:1345` `MAX_OFFLINE_EVENTS=500`, `:1348` `MAX_OFFLINE_SESSIONS=80` (không có PSRAM: 64/16, `:1601-1602`) |
| Cache offline nhân viên/công đoạn | ĐÃ CÓ, **giới hạn** | `:1346-1347` **160 nhân viên / 320 công đoạn**. Production nạp 1.185 op, chỉ 320 vào cache (ESP issue #50, bình luận 2026-12-03) |
| ID sự kiện + `local_sequence` + `boot_id` + `time_quality` | ĐÃ CÓ | payload sync `E:esp/mesflow_app.cpp:2269` |
| Gửi **ID bất biến** (`operation_id`/`employee_id`) | **CHƯA CÓ** ở firmware | `:2269` chỉ gửi `worker_qr`/`operation_qr`. Backend đã sẵn sàng nhận (`B:app/mesflow/db/repositories/offline_sync.py:296-297`) |
| ACK theo từng sự kiện, kiểm `event_id` khớp | ĐÃ CÓ | `:2281-2283` (`ACK_MISSING`, `ACK_ID_MISMATCH`), `:2316` (trạng thái lạ → giữ lại) |
| Hiện từ chối nghiệp vụ lên màn hình/thông báo | ĐÃ CÓ | `:2283-2300` |
| QR dài bị cắt im lặng (≥ 96 byte) | lỗi đã biết | ESP issue #69 |
| DR `generation_id` / RECONCILING | **CHƯA CÓ** ở firmware | chỉ một chú thích (`:2304`); backend có (mục 3) |
| Kiểm QC/hold/sẵn sàng/quyền khi offline | **CHƯA CÓ** | snapshot không chứa dữ liệu này (mục 3) |

### Backend sync
| Năng lực | Trạng thái | Bằng chứng |
| --- | --- | --- |
| Idempotency theo `client_event_id` + hash payload | ĐÃ CÓ | `offline_sync.py:84` (hash canonical), `:191` (`ON CONFLICT`), `:252` (`IDEMPOTENCY_PAYLOAD_CONFLICT`), `:267` (`duplicate` → trả lại `server_session_id`) |
| Thứ tự theo `local_sequence`, chống xung đột sequence | ĐÃ CÓ | `B:app/mesflow/web/execution.py:629` (sắp xếp batch), `offline_sync.py:274` (`LOCAL_SEQUENCE_CONFLICT`) |
| Batch ≤ 25 sự kiện | ĐÃ CÓ | `execution.py:628` |
| Mất ACK an toàn (advisory lock + `kiosk_idempotency`) | ĐÃ CÓ | docstring `offline_sync.py:111-117` |
| Thời gian thiết bị chỉ tin khi `synced`; skew tương lai ≤ 5 phút, quá khứ ≤ 30 ngày | ĐÃ CÓ | `offline_sync.py:94-108`, `B:app/mesflow/core/time_policy.py:69-70,86-87` |
| Snapshot offline có `revision` (sha256[:20]) | ĐÃ CÓ, **không ký**, không hạn dùng, không QC/quyền | `offline_sync.py:119-160`, `:145` |
| Quy tắc START (NV active, PO `IN_PROGRESS`, op tiền nhiệm, sẵn sàng WIP) | ĐÃ CÓ, **chỉ ở server** | `B:app/mesflow/db/repositories/execution.py:851-893` |
| QC | ĐÃ CÓ dạng **kiểm sau** (`qc_inspections`), không chặn START | `execution.py:1165-1178` |
| DR: `cluster_id`/`generation_id`, `/kiosk/reconcile` (đọc-only) | ĐÃ CÓ ở backend | `B:app/mesflow/db/repositories/server_generation.py`, `execution.py:596-618`. Tài liệu được trích `reports/KIOSK_OFFLINE_DR_SYNC_AUDIT.md` **không tồn tại** trong repo |
| Backup DB | ĐÃ CÓ: `pg_dump` hằng ngày 02:17, giữ 14 bản, **cùng host** mặc định | `B:scripts/backup-db.sh:1-30`, `B:scripts/install-backup-db-cron.sh:36`. Không thấy rsync/rclone/S3 |
| Restore drill (container tạm, so số đếm manifest) | ĐÃ CÓ | `B:scripts/restore-drill.sh:1-20` |
| Rollback ứng dụng | ĐÃ CÓ | `B:scripts/deploy-rollback.sh`, `A:deployment_platform.py:268,283` |
| Backup production thực sự chạy / được drill | **CHƯA XÁC MINH** | không có quyền đọc production |

### Phát hành ESP liên quan
| Mục | Trạng thái |
| --- | --- |
| Rollback ESP: `docs/release` post-soak, tiêu chí soak/rollback (ESP PR #53) | **mở**, chưa merge; bị #67/#68 thay thế một phần |
| Bằng chứng phần cứng trên board dự phòng (ESP PR #67), runbook bench Dell (ESP PR #68) | **mở**; G1–G4 chưa chạy |
| Rollback OTA đã diễn tập trên DEV (batch về `geaa90418e2` rồi tiến lên `g6724e1e357`) | ĐÃ CÓ bằng chứng trong ESP issue #36 (2026-12-02) |

## 3. Snapshot offline: những gì có và chưa có
Hàm `OfflineSyncRepository.snapshot` (`offline_sync.py:119-160`) trả về:

| Trường | Có | Thiếu cho liên tục kinh doanh |
| --- | --- | --- |
| employees (active) | id, employee_no, name, qr | quyền/kỹ năng theo công đoạn, ca, revoke list |
| operations (PO `IN_PROGRESS`, startable) | id, code, name, qr, po, part, status | trạng thái hold QC, op tiền nhiệm/WIP, giới hạn số lượng, chỉ dẫn an toàn |
| revision / generated_at | sha256[:20], UTC | **chữ ký**, `expires_at`, ID khóa ký, version schema theo loại |

## 4. Ma trận phụ thuộc AS-IS
```mermaid
flowchart LR
  subgraph Xuong["Xưởng / LAN"]
    ESP["ESP kiosk<br/>journal 500 ev<br/>cache 320 op"]
    WEB["Web kiosk<br/>online-only"]
    AP["Wi‑Fi AP/switch"]
  end
  WAN[("Internet/WAN")]
  subgraph Cloud["Máy chủ MESFlow"]
    GW["Reverse proxy/TLS"]
    APP["MESFlow app"]
    DB[("Postgres<br/>một instance")]
    BK[("pg_dump hằng ngày<br/>cùng host")]
    AG["Deploy/OTA Agent"]
  end
  ESP-->AP-->WAN-->GW-->APP-->DB
  WEB-->AP
  DB-.->BK
  AG-->APP
  AG -.->|"OTA"| ESP
```

## 5. Ma trận lỗi AS-IS
Ý nghĩa: **Tiếp tục SX?** = công nhân còn START/FINISH được không; **Mất dữ liệu?** = sự kiện đã xác nhận có thể mất không.

| Sự cố | ESP kiosk | Web kiosk | Tiếp tục SX? | Mất dữ liệu? | Phục hồi hiện nay |
| --- | --- | --- | --- | --- | --- |
| Mất WAN / Internet | offline, journal | **dừng** | một phần (chỉ ESP, chỉ op có trong cache 320) | không, nếu journal đủ chỗ | tự sync khi có mạng |
| App/proxy cloud chết | như trên | dừng | một phần | không | restart/rollback qua Agent (CHƯA XÁC MINH RTO) |
| DB hỏng / mất | sync thất bại, journal giữ | dừng | một phần | **có**: mất dữ liệu sau bản `pg_dump` gần nhất (≤ 24 h); nếu backup cùng host thì có thể mất cả backup | restore thủ công; reconcile DR **firmware chưa hỗ trợ** |
| Bản phát hành lỗi (backend) | sync bị từ chối/transient | lỗi | một phần | rủi ro từ chối hàng loạt sau đó | rollback Agent |
| Firmware ESP lỗi | — | — | phụ thuộc lỗi | có thể (#60/#57 đã sửa ở candidate) | rollback OTA (đã diễn tập trên DEV) |
| Mất điện xưởng | tắt | tắt | không | journal ESP bền; ghi dở → `CHƯA XÁC MINH` trên phần cứng (G1) | tự khởi động |
| Op/NV không có trong cache | không quét được khi offline | — | **không** cho op đó | — | không có |
| Hết chỗ journal ESP (500) | ngừng nhận sự kiện | — | không | không (chặn ghi) | phải có mạng |
| PO bị đóng/hold khi offline | vẫn START (không biết) | — | có, nhưng **sai** | sự kiện bị **từ chối** khi sync, công không được ghi | xử lý tay |
| Đồng hồ lệch | `time_quality` ≠ synced → giờ server | — | có | thời gian không chính xác | không |
| Phân vùng mạng/hai server cùng nhận | không có server thứ hai | — | — | — | không áp dụng (chưa có failover) |
| Thiết bị kiosk hỏng | thay ESP dự phòng (thủ công, cần enroll) | đổi trình duyệt | có, chậm | phiên mở trên thiết bị hỏng có thể mất | re-enroll |

## 6. Khoảng trống chính (đầu vào cho TO-BE)
1. **G1:** Không có tầng thực thi tại xưởng; WAN là điểm lỗi đơn của mọi thứ trừ ESP.
2. **G2:** Cache ESP không chứa đủ dữ liệu: 320/1.185 op, không QC/hold/quyền, không ký, không hạn dùng.
3. **G3:** Quy tắc nghiệp vụ chỉ chạy lúc sync, nên phát hiện sai muộn (từ chối sau nhiều giờ).
4. **G4:** Web kiosk không có offline.
5. **G5:** Backup DB hằng ngày, cùng host; RPO server ≤ 24 h; off-host CHƯA XÁC MINH.
6. **G6:** DR `generation_id` chưa đi hết đến firmware; tài liệu DR được trích dẫn bị thiếu.
7. **G7:** Firmware chưa gửi ID bất biến; dễ sai khi mã op đổi tên trong lúc offline.
8. **G8:** Không có fencing/ownership, vì chưa có failover. Phải thiết kế trước khi có máy chủ thứ hai, để tránh split-brain.
