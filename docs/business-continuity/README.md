# MESFlow Business Continuity: phân tích và thiết kế (audit/design only)

**Phạm vi:** phân tích AS-IS và thiết kế TO-BE để xưởng (site pilot) **tiếp tục sản xuất và ghi nhận đúng** khi máy chủ MESFlow trung tâm, Internet, DB hoặc bản phát hành gặp sự cố.

Ngày 2026-12-03. **Chỉ tài liệu:** không có thay đổi code, deploy, flash, production hay secret.

> **Hướng đã chốt (2026-12-03):** **Main-first + Local Standby / Emergency on-demand** ([09](09-main-first-local-standby.md)), đã hiện thực ở [ADR-002](../../standby/docs/ADR-002-local-standby.md) (PR #83). Đề xuất edge-first ở 02 §Quyết định, 03 và mục 3 "Kết luận ngắn" dưới đây **đã bị thay thế**; phần AS-IS, contract, vận hành và fault injection vẫn dùng làm tham khảo.

> Repo này PUBLIC. Tài liệu chỉ nêu lớp lỗi/kiến trúc. Không có IP, hostname nội bộ, tên tunnel, MAC/UUID thiết bị, SSID hay credential.

## Tài liệu
| # | File | Nội dung |
| --- | --- | --- |
| 1 | [01-as-is-audit.md](01-as-is-audit.md) | Bằng chứng (commit/path/line), ma trận phụ thuộc/lỗi AS-IS, trạng thái deploy đọc được |
| 2 | [02-adr-001-continuity-strategy.md](02-adr-001-continuity-strategy.md) | ADR: edge-first journal vs controlled failover vs manual; quyết định |
| 3 | [03-to-be-architecture.md](03-to-be-architecture.md) | Kiến trúc TO-BE: runtime cục bộ độc lập (mini PC + UPS, LAN HTTPS), thiết bị (ESP, Web kiosk camera/USB/thủ công, ESP dự phòng), cache có version, 72 h |
| 4 | [04-contracts.md](04-contracts.md) | Event/API/state contracts: stable ID, durable ACK, idempotency, ordering/time, signed snapshot, fencing, failover/failback, reconciliation |
| 5 | [05-operations.md](05-operations.md) | Backup/restore, RTO/RPO theo mô hình lỗi, disk-full, observability, local auth, release độc lập, threat model, runbook |
| 6 | [06-fault-injection.md](06-fault-injection.md) | Kế hoạch fault injection trên DEV |
| 7 | [07-backlog.md](07-backlog.md) | Backlog P0/P1: phụ thuộc, ước lượng, tiêu chí nghiệm thu |
| 9 | [09-main-first-local-standby.md](09-main-first-local-standby.md) | **ADR-001 rev.2 (hiệu lực):** Main-first + Local Standby / Emergency on-demand |
| QA | [qa/standby-emergency-qa.md](qa/standby-emergency-qa.md) | Kế hoạch/kết quả QA độc lập Local Standby (PR #82) |
| Impl | [`standby/docs/`](../../standby/docs/) | ADR-002, CONTRACTS, RUNBOOK, TEST-MATRIX, BACKLOG của bản hiện thực |

## Nhãn trạng thái dùng xuyên suốt
- **ĐÃ CÓ:** có trong code `main`, kèm commit/path/line.
- **CHƯA CÓ:** đã tìm và không có trong code.
- **CHƯA XÁC MINH:** không đọc được bằng chứng (production, phần cứng, cấu hình máy chủ) hoặc chưa chạy thử.

## Snapshot các repo đã audit (đọc-only, clone mới)
| Repo | Commit | Ghi chú |
| --- | --- | --- |
| `mesflow` (backend/web) | `099cfa9` (71.0.0.399, đã merge, **chưa deploy**) | production đang chạy `.398` theo handoff repo |
| `mesflow-esp32-kiosk` | `4c86ea6` (5.6.17 candidate `g4c86ea6fc9`, **chưa nghiệm thu**) | kiosk field chạy `g6724e1e357` |
| `mesflow-kiosk-runtime-v2` | `bccc1ea` | Phase 1, README ghi "DO NOT DEPLOY TO PRODUCTION" |
| `mesflow-agent` | `73dad38` (2.24.49) | deploy/rollback/OTA Agent |
| `mesflow-qa-center` | `3b90ba8` (1.22.14) | QA runner (Playwright) |

## Kết luận ngắn
1. **Hôm nay, khi mất máy chủ trung tâm, xưởng chỉ "sống" ở mức từng kiosk ESP.** ESP có journal offline bền (≤ 500 sự kiện, ≤ 80 phiên mở), nhưng:
   - cache chỉ chứa **≤ 320 công đoạn / 160 nhân viên**, trong khi production có ~1.185 op;
   - không có kiểm tra QC/sẵn sàng/quyền khi offline;
   - **Web kiosk hoàn toàn online.**
   - Mọi quy tắc nghiệp vụ được áp **lúc sync**, nên công đã làm có thể bị từ chối sau nhiều giờ.
2. **Không có máy chủ dự phòng tại xưởng, không có failover.**
   - Backup DB là `pg_dump` hằng ngày lên cùng host (RPO ≤ 24 h), không thấy bản sao off-host trong script.
   - Cơ chế DR `generation_id`/`/kiosk/reconcile` có ở backend nhưng **firmware ESP chưa dùng**.
3. **Đề xuất (ADR-001): edge-first.** Một **Local Runtime độc lập** tại xưởng (mini PC + UPS, LAN HTTPS) là **nguồn ghi nhận chính** cho sự kiện sàn xưởng. Nó giữ journal bền, cache có chữ ký và có version, chạy được **72 h** không cần cloud. Cloud MESFlow là **hệ thống quản trị/báo cáo** nhận sự kiện qua đồng bộ idempotent.
   - Failover có kiểm soát (fencing token) chỉ áp dụng cho **quyền ghi** đối với từng đối tượng.
   - Sổ giấy/thủ công là lớp cuối, có quy trình nhập lại.
