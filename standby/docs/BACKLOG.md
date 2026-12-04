# Backlog: Local Standby (ADR-002)

**Ký hiệu:**
- DONE = có code + test trên branch `agent/claude/local-standby-mvp-20261203`.
- Ước lượng tính bằng ngày-người.
- "Phụ thuộc" chỉ phần phải xong trước.

## P0: MVP DEV end-to-end
| ID | Hạng mục | Phụ thuộc | Trạng thái | Bằng chứng / tiêu chí |
| --- | --- | --- | --- | --- |
| SB-P0-01 | ADR-002 + contract v1 + runbook | quyết định admin | DONE | `ADR-002-local-standby.md`, `CONTRACTS.md`, `RUNBOOK.md` |
| SB-P0-02 | Node: journal SQLite bền (WAL, FULL, ACK sau COMMIT, hash chain, fail closed), loopback server, web assets cục bộ, systemd | SB-P0-01 | DONE | 47 test node; E2E kill -9 120/120; disk full 507 |
| SB-P0-03 | Snapshot ký/versioned (Main publisher + node verifier), giới hạn soft/hard, PIN offline, thu hồi | SB-P0-02 | DONE | test giả mạo/lùi version/khóa thu hồi; PG test read-only |
| SB-P0-04 | Bảng quyết định offline (QC hold, startable, revoke, ALREADY_OPEN, stale → tạm) | SB-P0-03 | DONE | `test_events_rules.py`; E2E QC hold |
| SB-P0-05 | Kích hoạt tay + probe Main + fencing per station (grant epoch, single writer) | SB-P0-03 | DONE | PG + E2E: refused while healthy, single writer, FENCED |
| SB-P0-06 | Web kiosk offline: USB HID, camera (jsQR), nhập tay; outbox UUID gửi lại tới khi committed | SB-P0-02 | DONE | Playwright 12/12 (lost ACK cùng UUID, 390 px) |
| SB-P0-07 | Main import idempotent + quarantine + resolve + reconcile + handback có duyệt, cờ OFF mặc định, migration 0064 additive | SB-P0-04 | DONE | `test_standby_pg.py` 6 test; E2E không cộng đôi |
| SB-P0-08 | Fault drill DEV: Main crash, DB treo, WAN (probe), mất điện, lost ACK, phân vùng, stale/QC, đĩa đầy, rollback Main, 72 h capacity, không ghi standby lúc thường, đường online giữ nguyên | SB-P0-02..07 | DONE (DEV) | `TEST-MATRIX.md`; số liệu trên Dell, không phải laptop |
| SB-P0-09 | **Nghiệm thu trên laptop Web Kiosk thật** (cài gói, systemd, mask sleep, đo pin, camera thật, máy quét USB thật, Firefox kiosk loopback) | SB-P0-08 + **go của owner + quyền truy cập laptop** | BLOCKED | 2026-12-04: preflight read-only trên laptop thật (đang chạy production, không camera, S-1..S-4 còn mở) → không cài; bench mô phỏng trên Dell PASS (`BENCH-SB-P0-09-20261204.md`); cần máy spare/maintenance window + E-P0-0 + root + người tại xưởng |
| SB-P0-11 | Rev.2: staging-first (cả `CONFIRMED_LOCAL`), bốn mắt (F1), RETRY/REJECTED_ON_APPLY hành động được (F2), DRAINING/FROZEN + mốc đóng băng (L06), `UNKNOWN_PRIOR_OUTCOME` (L07), EFBIG (F4), console admin tối thiểu, audit append-only | QA #82 + quyết định admin | DONE | `TEST-MATRIX.md` mục Rev.2; QA rebind 8/8 e2e + 12/12 laptop |
| SB-P0-12 | F5 mức 1: `second_path` bắt buộc khi bật, fail-closed mặc định; tích hợp `main` sau #73 merge (`e25f3cb`); release `71.0.0.401` + manifest | admin 2026-12-04 | DONE | node `test_f5_*`; E2E; `docs/operations/RELEASE_LOCAL_STANDBY_20261204.md` |
| SB-P0-13 | QA §13 final: I7 downgrade guard + archive/restore, I8 rollback tường minh, I9 node suite vào CI + timeout 60, I5 DEV strict auth + smoke, F5 boolean chặt | QA #82 comment 7399522808 | DONE | TEST-MATRIX § 2026-12-04 (b) |
| SB-P0-10 | Deploy Main có cờ OFF (rồi bật ở PROD-TEST) theo digest; preflight read-only | review PR + go owner (#73 đã merge `e25f3cb`) | BLOCKED | không deploy production; DEV cô lập: xem TEST-MATRIX |

## P1
| ID | Hạng mục | Phụ thuộc | Ước lượng |
| --- | --- | --- | --- |
| SB-P1-01 | UI admin đầy đủ trong app chính (menu, quyền chi tiết, cấp/thu hồi grant, tải lên PIN, lọc/tìm). Console tối thiểu đã DONE ở SB-P0-11 | SB-P0-11 | 2 d |
| SB-P1-10 | F5 mức 2: xác nhận đường thứ hai **kiểm chứng được** (điện thoại ký/Main thứ hai). Mức 1, khai báo bắt buộc fail-closed, đã DONE (SB-P0-12) | quyết định owner | 1 d |
| SB-P1-11 | P1 #81 §6.3: `kiosk.js` lưu `request_id` treo và chuyển sang trang khẩn cấp kèm `prior_request_id`, để Main tra chính xác thay vì theo cửa sổ thời gian | SB-P0-11 | 2 d |
| SB-P1-02 | Bind LAN/hotspot cho ESP và máy khác: TLS (CA nội bộ), ACL, token thiết bị do node cấp; hiện node chỉ cho loopback | SB-P0-02 | 4 d |
| SB-P1-03 | ESP32 DEV integration (sau web MVP): ESP trên hotspot ghi vào node khi emergency, dùng switch có journal (ESP #63) và cơ chế ACK hiện có; **không flash production** | SB-P1-02 + ESP G1–G4 (hardware lane) | 5 d |
| SB-P1-04 | Mã hóa dữ liệu nghỉ (LUKS/fscrypt) + bản sao journal thứ hai (USB/NAS) | SB-P0-09 | 3 d |
| SB-P1-05 | Phiếu giấy: mẫu có mã duy nhất + UI nhập lại 2 người (`MANUAL_ENTRY` idempotent theo `ticket_no`) | SB-P0-07 | 3 d |
| SB-P1-06 | Windows Service (chỉ khi xác minh có laptop Windows; laptop hiện tại là Ubuntu) | xác minh phần cứng | 2 d |
| SB-P1-07 | Theo dõi WIP tiêu thụ cục bộ khi emergency (giảm quarantine `MAIN_REJECTED:*` do hết WIP) | SB-P0-07 | 2 d |
| SB-P1-08 | Đo throughput import ở quy mô 72 h vào Main (hiện đo 125 sự kiện trong E2E) | SB-P0-08 | 1 d |
| SB-P1-09 | Cảnh báo chủ động (snapshot cũ, khóa ghi, backup cũ) lên Main/IT | SB-P0-02 | 2 d |

## Đường phụ thuộc
SB-P0-01 → 02 → 03 → (04 ∥ 05) → 06 → 07 → 08 → **09 (cần laptop + go)** → 10 (cần review + go).
P1-02 → P1-03 (ESP).

## Blocker cần người
1. **Owner/admin:**
   - cho phép cài DEV package lên laptop Web Kiosk thật và có kênh truy cập;
   - chỉ định laptop và trạm dùng để nghiệm thu.
2. **Admin MESFlow:**
   - review và merge PR này (#73 đã merge 2026-12-04, `e25f3cb`);
   - xác nhận ADR-002 rev.2 (staging-first, bốn mắt) như quyết định chính thức;
   - quyết định thời điểm deploy Main có cờ OFF.
3. **Hardware lane:** nghiệm thu ESP G1–G4 trước SB-P1-03.
