# 09: ADR-001 rev.2: Main-first + Local Standby / Emergency on-demand (laptop Web Kiosk)

- **Trạng thái:** ĐỀ XUẤT rev.2, theo quyết định admin trên PR #79 ngày 2026-12-03 (comment `7376175389`).
  - **Thay thế** phương án edge-first / Local First liên tục ở [02](02-adr-001-continuity-strategy.md) §Quyết định, ở [03](03-to-be-architecture.md) và ở `08-laptop-edge-first.md` (PR #80).
  - Không phải phê duyệt merge/deploy. **Chỉ tài liệu:** không đổi code, laptop, thiết bị hay production.
- **Giữ nguyên giá trị** từ 01 (AS-IS), 04 (contract/idempotency), 05 (backup/threat model), 06 (FI). Từ PR #80 giữ hiện trạng laptop (§1), các phát hiện S-1..S-4 (§2.3), systemd/nguồn/ACL (§4.1, §4.6, §4.9).
- **Bằng chứng code** trong tài liệu này lấy từ `mesflow@099cfa9` (base của PR #79).

> Repo public: không có IP, hostname, SSID, MAC, đường dẫn người dùng hay secret.

> **Đã triển khai (cập nhật 2026-12-04):** quyết định này được hiện thực bởi **ADR-002** ([`standby/docs/ADR-002-local-standby.md`](../../standby/docs/ADR-002-local-standby.md), PR #83, merge `ab309f2`) cùng `standby/docs/CONTRACTS.md`, `RUNBOOK.md`, `TEST-MATRIX.md`. QA độc lập: [qa/standby-emergency-qa.md](qa/standby-emergency-qa.md) (PR #82). **Khi tài liệu này khác ADR-002/CONTRACTS, phần trong `standby/docs/` là chuẩn.** Khác biệt chính (PR #81, comment `7377606107`):
> - route/flag: `/api/standby/v1/*`, `MESFLOW_STANDBY_ENABLED` (không phải `/api/emergency/v1/*`, `EMERGENCY_IMPORT_ENABLED`);
> - cache: snapshot riêng **ký Ed25519** (`/api/standby/v1/snapshot`), không tái dùng `/api/kiosk/offline-snapshot`;
> - fencing: **grant theo trạm có `epoch`** cấp trước + fence `max_seq` sau handback, thay cho claim F2/F3; không đổi hot path;
> - lost ACK trên đường Main: phiên Main còn mở trong snapshot → `MAIN_SESSION_STATE_UNKNOWN` (provisional), không đổi `kiosk.js`.
> - Giữ đúng như tài liệu này: import **chỉ vào staging**, apply **bốn mắt** (`EMG-<id>`), handback có duyệt, không tự failback, không bỏ qua QC.
>
> PR #80 (edge-first trên laptop, `08-laptop-edge-first.md`) đã **đóng vì bị thay thế**, không merge. Các mục "PR #80 §…" bên dưới tham chiếu nội dung đọc được trên PR đó.

## 1. Quyết định (tóm tắt)
| # | Nội dung | Khác với rev.1 (edge-first) |
| --- | --- | --- |
| D1 | **Bình thường = Main-first.** Web Kiosk, ESP và kiosk-mobile ghi thẳng MESFlow Main như hôm nay. **Không** đổi URL, firmware hay đường ghi. | rev.1 chuyển mọi ghi qua edge |
| D2 | Laptop Web Kiosk chạy **Local Standby**: chỉ **cache read-only có tuổi**, làm mới định kỳ bằng scheduled job (systemd timer) hoặc on-demand. **Không** relay hay ghi bản sao từng giao dịch, **không** active-active. | rev.1: outbox mọi giao dịch |
| D3 | **Emergency** chỉ bật **thủ công** bởi tổ trưởng (`supervisor`) hoặc admin. Điều kiện: lỗi Main **đã xác minh** (§4.1). Có nút bật/tắt **độc lập với Main**. | rev.1 tự chạy khi mất WAN |
| D4 | Trong Emergency, sự kiện ghi **cục bộ** và là **provisional**. Chúng không vào số liệu chính thức cho đến khi được import, đối soát và **duyệt**. | |
| D5 | Khi Main phục hồi: **import idempotent** vào vùng staging → báo cáo đối soát/conflict → người duyệt áp dụng → **handback có duyệt**. **Không tự failback.** | rev.1 tự đồng bộ outbox |
| D6 | **Không bỏ qua QC/an toàn.** Thiếu dữ liệu để xác minh quyền/QC/ownership thì sự kiện vẫn là provisional, rồi được kiểm lại bằng chính quy tắc của Main lúc áp dụng. | |
| D7 | **Tối thiểu thay đổi production:** chỉ bảng mới, route mới sau feature flag mặc định OFF. Không ALTER bảng hiện có, không đổi route kiosk/ESP hiện có, **không đổi firmware ESP** ở P0. | |

## 2. Vì sao phương án này hợp lý (và cái giá)
- **Rủi ro production thấp nhất.** Đường ghi hàng ngày không đổi, nên không cần nghiệm thu lại kiosk/ESP. Không có thêm một điểm lỗi nằm giữa kiosk và Main.
- **Ghi song song gần như bằng 0 khi bình thường,** vì local không ghi gì. Rủi ro split-brain chỉ còn trong cửa sổ Emergency, và cửa sổ đó có người bật/tắt, có fencing (§5) và có đối soát (§7).
- **Cái giá:**
  - Có **khoảng hở RTO**: từ lúc Main lỗi đến lúc tổ trưởng bật Emergency (mục tiêu ≤ 10 phút, §9). Trong khoảng này ESP vẫn tự journal (đã có), còn Web Kiosk thì dừng.
  - Số liệu Emergency **trễ**, vì phải chờ duyệt.
  - Cache có thể **cũ**: tuổi cache quyết định mức an toàn (§3.2).

## 3. Local Standby (chế độ bình thường): cache read-only
### 3.1 Nguồn dữ liệu: tái dùng API có sẵn, không đổi Main
- **Laptop** dùng một **kiosk identity** đã enroll theo quy trình hiện có, với `device_uuid` và token riêng. Nó gọi `GET /api/kiosk/offline-snapshot` (`app/mesflow/web/execution.py:640-648`), đúng endpoint ESP đang dùng.
- **Snapshot hiện có** (`app/mesflow/db/repositories/offline_sync.py:119-160`) gồm:
  - NV active (`id`, `employee_no`, `name`, `qr`);
  - op startable của PO `IN_PROGRESS` (`id`, `code`, `qr`, `po`, `part`, `status`);
  - `revision` và `generated_at`.
- **Không có** QC hold, quyền theo công đoạn, chữ ký hay hạn dùng. Vì vậy ở P0, mọi sự kiện Emergency mặc định mang cờ `QC_UNVERIFIED` và `PERMISSION_UNVERIFIED` (§6).
- **Không dùng** stack "HA shadow"/bản sao DB đầy đủ đang có trên laptop (PR #80 §2). Lý do:
  - stack đó cũ ~6,8 ngày, lệch release và không có fencing;
  - nó chứa dump production và secret trên đĩa không mã hóa (S-1).
- **Cache mới chỉ chứa snapshot tối thiểu,** theo nguyên tắc **giảm dữ liệu**:
  - lưu `sha256(qr)` thay QR gốc, khi quét thì so hash;
  - lưu tên NV để hiển thị;
  - không lưu dump, không lưu secret của Main.

### 3.2 Lịch làm mới và tuổi cache
| Tham số | Mặc định đề xuất | Ghi chú |
| --- | --- | --- |
| Chu kỳ | systemd timer **10 phút** trong giờ ca, 60 phút ngoài ca; nút "Làm mới ngay" | tải nhỏ, ~1 request/10 phút |
| Ghi | ghi file tạm → kiểm `schema_version` và `revision` → `fsync` → rename nguyên tử; giữ **3 bản** gần nhất | không bao giờ ghi đè bản tốt bằng bản lỗi |
| Lỗi tải | giữ bản cũ; ghi `last_attempt_at`, `last_ok_at` | không báo động sau một lần lỗi; ≥ 3 lần liên tiếp thì cảnh báo cục bộ |
| **Tuổi cache khi bật Emergency** | `age = now − generated_at` của bản đang dùng | hiển thị to trên màn Emergency, ghi vào mọi sự kiện |
| Ngưỡng | ≤ 1 h: `FRESH`; 1–12 h: `STALE` (cảnh báo, mọi sự kiện thêm cờ `SNAPSHOT_STALE`); > 12 h: `EXPIRED`, **chặn START** mới, chỉ cho FINISH phiên mở trong cửa sổ Emergency và phiếu giấy | 12 h khớp hạn `qc_holds` ở 03 §4; owner chỉnh được |

### 3.3 Dịch vụ trên laptop (ở trạng thái standby)
- **Hai unit systemd** (system service, chạy trước login, theo PR #80 §4.1 với hardening và `MemoryMax`):
  - `mesflow-standby-refresh.timer` + `.service` (oneshot);
  - `mesflow-standby.service` (web server nhỏ trên **loopback**). Ở standby nó chỉ phục vụ trang trạng thái và **từ chối mọi ghi** (`EMERGENCY_OFF`).
- **Bộ nhớ:** SQLite WAL trong thư mục dữ liệu riêng (0700), mã hóa thư mục (PR #80 §4.7).
- **Không mở cổng ra LAN** ở P0, vì Web Kiosk chạy ngay trên laptop. Mở cho máy khác là P1, cần HTTPS với CA nội bộ.

## 4. Bật / tắt Emergency (độc lập với Main)
### 4.1 Điều kiện "lỗi Main đã xác minh" (checklist, không tự động)
Tổ trưởng/admin xác nhận trên màn hình local **tất cả** các mục sau:
1. Health Main từ laptop thất bại liên tục ≥ 3 phút. Dịch vụ standby tự đo và hiển thị.
2. Main **cũng** không truy cập được qua một **đường thứ hai** (điện thoại 4G hoặc máy khác), hoặc admin xác nhận Main sự cố.
3. Ghi lý do: chọn mục (`MAIN_DOWN` / `WAN_DOWN` / `RELEASE_FAULT` / `OTHER`) kèm ghi chú.

**Timeout không phải bằng chứng.** Timeout chỉ là "chưa biết". Nó không chứng minh Main chết, cũng không chứng minh giao dịch trước đó chưa commit (§6.2).

### 4.2 Nút bật/tắt
- **Bật:**
  - trên trang loopback `/standby`, đăng nhập bằng **tài khoản cục bộ** (Argon2, không phụ thuộc auth Main), vai trò `supervisor` hoặc `admin`;
  - nhập lý do theo checklist → tạo **emergency window** cục bộ (§5.1) → trình duyệt kiosk chuyển sang trang `/emergency` loopback.
- **Tắt (dừng ghi):**
  - cùng vai trò → `EMERGENCY_DRAINING`: không nhận START mới; chỉ FINISH phiên mở và nhập phiếu;
  - rồi → `EMERGENCY_CLOSED` khi 0 phiên mở.
  - **Tắt không đồng nghĩa handback.** Handback cần duyệt trên Main (§8).
- **Cờ độc lập ở mỗi phía:**
  - laptop: `standby.emergency_allowed` (cấu hình local, mặc định `true` cho trạm pilot);
  - Main: `EMERGENCY_IMPORT_ENABLED` (env/feature flag, mặc định **OFF** trên production cho đến khi DEV nghiệm thu).
  - Tắt cờ Main thì import bị từ chối an toàn (`FEATURE_DISABLED`); dữ liệu local **không** bị xóa.
- **Trình duyệt chuyển trang:**
  - P0: tổ trưởng bấm trên launcher hoặc trang standby, rồi dùng shortcut mở `http://127.0.0.1:<port>/emergency`. Kiosk Firefox vẫn trỏ Main ở chế độ thường.
  - **Không sửa `kiosk.js` ở P0.**

### 4.3 Hiển thị
- **Banner đỏ cố định:** "CHẾ ĐỘ KHẨN CẤP: dữ liệu tạm, chờ duyệt", kèm tuổi cache, số sự kiện chờ import và tên người bật.
- **Sau mỗi thao tác:** "Đã lưu trên máy (tạm)". **Không** dùng chữ "Thành công" như chế độ thường, để tránh hiểu nhầm là đã ghi chính thức.

## 5. Ownership / fencing theo trạm
### 5.1 Đơn vị sở hữu và token
- **Đơn vị:** **trạm** (`station`) gắn với Web Kiosk của laptop. Ở P0, Emergency chỉ phủ **các trạm của chính laptop đó**.
- **Emergency window** (cục bộ):
  - `window_id` (UUIDv7), `edge_id` (laptop, dùng `device_uuid` của kiosk identity), `station_code`;
  - `local_epoch` (tăng mỗi lần bật trên laptop);
  - `activated_by`, `activated_at`, `reason`;
  - `main_last_ok_at`: lần cuối laptop thấy Main khỏe;
  - `snapshot_revision`, `snapshot_generated_at`.
- **Mỗi sự kiện Emergency** mang `window_id` và `local_epoch`.

### 5.2 Fencing hai lớp
| Lớp | Khi nào | Cơ chế | Thay đổi production |
| --- | --- | --- | --- |
| **F1: Quy trình (P0, bắt buộc)** | luôn | Khi bật Emergency, tổ trưởng xác nhận **các thiết bị khác của trạm không ghi lên Main**: kiosk-mobile của trạm đăng xuất, trình duyệt khác của trạm đóng. Màn hình laptop chỉ hiện trang Emergency, nên **một màn hình không thể ghi hai nơi**. ESP xử lý ở §5.3. | không |
| **F2: Đăng ký claim trên Main (P0, best-effort)** | khi admin **truy cập được** Main admin. Ví dụ: Main sống nhưng xưởng mất WAN, admin ở nơi khác có mạng | admin ghi `emergency_window` lên Main (`POST /api/emergency/v1/windows`, §10). Main lưu `claimed_at`. Lúc import, sự kiện **trực tiếp** của trạm/NV sau `claimed_at` sẽ bị báo **conflict** | bảng mới + route mới, sau flag |
| **F3: Chặn ghi trực tiếp ở hot path (P1, tùy chọn)** | sau DEV nghiệm thu | khi có claim đang hiệu lực, Main trả `STATION_EMERGENCY_FENCED` cho START trực tiếp từ thiết bị của trạm đó | **có chạm hot path START**, nên để P1, sau flag riêng |

- **Không có F2,** tức Main không biết claim (partition đầy đủ). Khi đó mọi sự kiện của window nhận cờ `OWNERSHIP_UNVERIFIED`. Import vẫn chạy, nhưng chỉ phát hiện conflict bằng đối soát chồng lấn (§7.2).
- **Không bao giờ có hai claim cùng hiệu lực cho một trạm.**
  - Main từ chối đăng ký claim thứ hai cho cùng trạm khi claim trước chưa handback (`CLAIM_EXISTS`).
  - Laptop từ chối bật window mới khi window cũ chưa `HANDED_BACK` (trừ lệnh admin "abandon" có lý do).

### 5.3 ESP: không đổi firmware ở P0
- ESP vẫn ghi Main như bình thường. Khi Main lỗi, ESP dùng journal offline sẵn có (500 sự kiện, `01` §2) và tự sync khi Main về, qua `/api/station/events/sync` idempotent.
- Emergency của laptop **không** phủ trạm ESP. **Không** chuyển `SERVER_BASE` của ESP sang laptop: đó là edge-first cũ, cần firmware 5.6.17 đã nghiệm thu.
- **Rủi ro trùng:** cùng một NV có START trên ESP (journal) và trên laptop Emergency trong cùng khoảng thời gian. Đối soát chồng lấn theo NV (§7.2) phát hiện trường hợp này. Quy trình F1: NV đã có phiên trên ESP thì **không** START trên laptop.

## 6. Sự kiện Emergency, provisional và mất ACK
### 6.1 Ghi cục bộ
- **Sự kiện:** `START`, `FINISH` (good/defect/rework), `MANUAL_ENTRY` (phiếu giấy, `ticket_no` duy nhất).
  - **Không** có QC inspection/duyệt QC, sửa master data hay đóng PO trong Emergency.
- **ID:**
  - `client_event_id` = UUIDv7 sinh **trước** khi ghi;
  - `local_seq` tăng đơn điệu theo laptop, bền qua reboot;
  - FINISH tham chiếu `session_key` = `client_event_id` của START (04 §1).
- **ACK cho người vận hành = sau `COMMIT` SQLite** (`synchronous=FULL`). Trang loopback nên không có mất ACK qua mạng. Nếu tab reload, trang đọc lại trạng thái từ service.
- **Quy tắc local tối thiểu,** từ cache:
  - NV có trong cache, NV không có phiên mở **trong window**;
  - op có trong cache (startable lúc chụp);
  - không START khi `EXPIRED`;
  - trong ca làm việc theo lịch ca đã cache.
  - Vi phạm thì từ chối ngay, không ghi.

### 6.2 Cờ provisional (luôn ghi kèm, không bao giờ tự xoá)
| Cờ | Gắn khi | Kiểm lại ở Main lúc áp dụng |
| --- | --- | --- |
| `SNAPSHOT_STALE` | tuổi cache > 1 h | quy tắc START của Main (`repositories/execution.py:851-893`) |
| `QC_UNVERIFIED` | P0: **luôn** (snapshot chưa có QC hold) | trạng thái QC/hold hiện tại trên Main; op đang hold thì **không áp**, chuyển review |
| `PERMISSION_UNVERIFIED` | P0: **luôn** (snapshot chưa có quyền) | NV active + quyền hiện có trên Main |
| `OWNERSHIP_UNVERIFIED` | window chưa có claim F2 trên Main | đối soát chồng lấn §7.2 |
| `UNKNOWN_PRIOR_OUTCOME` | START của NV trong **15 phút đầu** window, hoặc người vận hành chọn "có thao tác trước đó chưa rõ kết quả" | tra `kiosk_idempotency` / `work_sessions` của NV quanh `activated_at` (§6.3) |
| `TIME_UNTRUSTED` | đồng hồ laptop chưa đồng bộ NTP từ khi bật | dùng thời điểm có cờ, người duyệt xác nhận |

- **Provisional nghĩa là:**
  - không vào báo cáo/công chính thức;
  - không tạo `work_sessions` trên Main cho đến khi **APPLIED**.

### 6.3 Mất ACK lúc chuyển chế độ
- **Ca nguy hiểm nhất:** Web Kiosk gửi START/FINISH lên Main, bị timeout, sau đó Emergency được bật.
  - Request đó **có thể đã commit**.
  - Web Kiosk đã có `request_id` sinh một lần và gửi lại idempotent (`app/mesflow/web/static/kiosk.js:537-543`, `:737`). Main có `kiosk_idempotency` theo `request_id` (`repositories/execution.py:820-840`, `:933`).
- **Quy tắc:**
  1. **Không** coi timeout là "chưa commit". Người vận hành **không** nhập lại START đó như mới mà chọn "chưa rõ kết quả", nên sự kiện mang `UNKNOWN_PRIOR_OUTCOME`.
  2. **P0 (không sửa web):** lúc import, Main tìm phiên của NV có `started_at` trong [activated_at − 30 phút, activated_at] chưa FINISH. Có thì đánh **conflict `POSSIBLE_DUPLICATE_START`**, người duyệt chọn.
  3. **P1 (sửa nhỏ `kiosk.js`, additive):** khi request ghi bị lỗi mạng/timeout, lưu `request_id` đang treo, rồi hiện nút "Chuyển khẩn cấp". Nút này mở trang loopback, kèm danh sách `request_id` treo trên URL fragment (không gửi đi đâu). Sự kiện Emergency tương ứng mang `prior_request_id`, và Main tra đúng `kiosk_idempotency` để quyết định chắc chắn.
- **Mất ACK khi import** (laptop → Main): gửi lại nguyên batch, cùng `client_event_id`.
  - Staging trả **cùng kết quả** (`duplicate`).
  - Khác `payload_hash` thì trả `IDEMPOTENCY_PAYLOAD_CONFLICT` → review, không ghi đè (giống `offline_sync.py:250-252`).
- **Mất ACK khi apply:**
  - apply gọi lại đường ghi của Main với `request_id = "EMG-" + client_event_id`, nên `kiosk_idempotency` chặn ghi đôi;
  - bấm apply lần hai trả cùng `server_session_id`.

## 7. Import idempotent và đối soát
### 7.1 Luồng
```mermaid
sequenceDiagram
  participant L as Laptop standby
  participant M as Main (flag ON)
  participant A as Người duyệt (admin/manager)
  L->>M: POST /api/emergency/v1/windows (nếu chưa có claim F2)
  loop batch ≤ 25 theo local_seq
    L->>M: POST /api/emergency/v1/import {window_id, events[]}
    M->>M: staging INSERT ON CONFLICT(client_event_id) + so payload_hash
    M-->>L: per-event {staged|duplicate|rejected(reason)}
  end
  L->>M: POST .../windows/{id}/manifest {local_seq min/max, count, hash}
  M-->>L: missing_seq[] (giống /kiosk/reconcile)
  A->>M: GET .../windows/{id}/reconcile (báo cáo)
  A->>M: POST .../windows/{id}/apply {event_ids, decision}
  M->>M: áp qua WorkSessionRepository (request_id = EMG-…)
  A->>M: POST .../windows/{id}/handback
  M-->>L: HANDED_BACK (laptop về standby)
```
- **Import không tự chạy.** Tổ trưởng/admin bấm "Gửi lên Main" sau khi Main đã ổn định. Hệ thống không tự đẩy khi health xanh.
- **Import chỉ vào staging,** không chạm bảng nghiệp vụ.

### 7.2 Báo cáo đối soát (bắt buộc trước apply)
| Kiểm tra | Kết quả |
| --- | --- |
| Đủ sự kiện: manifest `local_seq` liên tục, đủ `count`, khớp hash | thiếu thì chặn apply |
| Chồng lấn NV: cùng `employee_id` có phiên trên Main (ESP sync, web, mobile) giao với khoảng START–FINISH của Emergency | `CONFLICT_OVERLAP` |
| Sự kiện trực tiếp của trạm sau `claimed_at` (F2) | `CONFLICT_FENCE` |
| Phiên mở trước Emergency có thể đã commit (§6.3) | `POSSIBLE_DUPLICATE_START` |
| QC hold/op không còn startable/PO đóng **hiện tại** | `RULE_REJECT_PENDING` (không áp, chờ người quyết) |
| FINISH không có START trong window hay trên Main | `ORPHAN_FINISH` |
| Tổng theo ca/NV/op: Emergency vs sau áp dụng | hiện chênh lệch |

### 7.3 Áp dụng (apply)
- **Chỉ áp sự kiện "sạch"** (không có conflict), hoặc sự kiện đã được người duyệt chọn rõ quyết định cho từng conflict: áp / huỷ có lý do / sửa tay trên Main rồi đánh dấu huỷ.
- **Áp qua cùng repository và cùng quy tắc của Main.** Không có đường "force".
  - Nếu Main từ chối (ví dụ QC hold) thì sự kiện về `REJECTED_ON_APPLY` kèm lý do, không ép.
- **Thời điểm:** dùng giờ sự kiện local nếu `time_quality=synced` và qua chính sách skew. Lưu ý: chính sách hiện có cho phép quá khứ ≤ 30 ngày, tương lai ≤ 5 phút (`app/mesflow/core/time_policy.py:69-70,86-87`). Ngược lại dùng giờ import, kèm cờ.
- **Hai người:** người áp ≠ người bật Emergency (`activated_by`). Mọi quyết định có audit (actor, thời điểm, lý do).

### 7.4 Trạng thái sự kiện
```mermaid
stateDiagram-v2
  [*] --> LOCAL_CAPTURED: COMMIT SQLite (provisional)
  LOCAL_CAPTURED --> STAGED: import OK
  STAGED --> CONFLICT: đối soát phát hiện
  STAGED --> READY: sạch
  CONFLICT --> READY: người duyệt chọn áp
  CONFLICT --> VOIDED: người duyệt huỷ (lý do)
  READY --> APPLIED: Main chấp nhận (server_session_id)
  READY --> REJECTED_ON_APPLY: quy tắc Main từ chối
  REJECTED_ON_APPLY --> VOIDED: người duyệt
  REJECTED_ON_APPLY --> READY: sau khi sửa master data
```

## 8. Handback có duyệt (không tự failback)
**Điều kiện handback** (Main kiểm, người duyệt bấm):
1. window ở `EMERGENCY_CLOSED`: 0 phiên mở local. Phiên còn mở thì FINISH local trước, hoặc áp START trước rồi FINISH trên Main bằng `server_session_id`;
2. mọi sự kiện ở `APPLIED` hoặc `VOIDED`;
3. manifest khớp (§7.2);
4. người duyệt ≠ người bật.

**Sau handback:**
- Main ghi `HANDED_BACK`, giải phóng claim.
- Laptop nhận xác nhận, về standby. Trình duyệt về URL Main.
- Dữ liệu Emergency local được **giữ ≥ 30 ngày** (mã hóa) rồi mới dọn.

**Main xanh trở lại không thay đổi gì.** Laptop vẫn ở Emergency hoặc Draining, chỉ hiện "Main đã phục hồi, chờ handback". Mọi bước tiếp theo đều do người bấm.

## 9. Ma trận tác động tối thiểu
| Khu vực | P0 | P1 | Không làm |
| --- | --- | --- | --- |
| **API Main** | route **mới** `/api/emergency/v1/*` (§10) sau flag `EMERGENCY_IMPORT_ENABLED` (OFF). **Tái dùng** `GET /api/kiosk/offline-snapshot` không đổi | `STATION_EMERGENCY_FENCED` ở START (F3), sau flag riêng | không đổi `/api/station/events/sync`, `/api/kiosk-web/*`, `/api/kiosk-mobile/*` |
| **Schema Main** | **2 bảng mới:** `emergency_windows`, `emergency_import_events` (staging: `client_event_id` UNIQUE, `payload_hash`, `payload jsonb`, `local_seq`, `flags text[]`, `status`, `conflict jsonb`, `server_session_id`, `decided_by`, `decided_at`, `reason`). Tái dùng `kiosk_idempotency` lúc apply | cột snapshot mới (QC hold, quyền), additive, ESP bỏ qua khóa lạ (`offline_sync.py:124-136`) | không ALTER `work_sessions`, `kiosk_client_events`, `kiosk_identities` |
| **Web Main** | 1 trang admin "Emergency windows": đối soát, apply, handback; role `admin`/`manager`; sau flag | `kiosk.js`: lưu `request_id` treo + nút "Chuyển khẩn cấp" (§6.3) | không đổi luồng kiosk thường |
| **ESP firmware** | **không đổi** | hiển thị "Trạm đang khẩn cấp" từ heartbeat (nếu cần) | không trỏ ESP về laptop |
| **Laptop** | 2 unit systemd mới + thư mục dữ liệu mã hóa; trang `/standby`, `/emergency` loopback; tài khoản cục bộ | mở LAN có HTTPS/CA nội bộ cho máy khác | không dùng stack HA shadow để ghi; không tunnel |
| **Vận hành** | runbook RB-E1..E6 (§12), checklist bật, 2 người duyệt | diễn tập định kỳ hằng quý | không tự failover / failback |

**Tái dùng code:**
- `kiosk.js`/jsQR (UI, giải mã camera), đóng gói lại cho trang loopback;
- idempotency `kiosk_idempotency`, `WorkSessionRepository.start/finish` cho apply;
- mẫu `compute_missing`/`ranges` của reconcile (`offline_sync.py:420-470`) cho manifest;
- kiosk identity, enrollment, token có sẵn cho xác thực laptop → Main.

## 10. API mới (Main, sau flag, đều idempotent)
| Endpoint | Auth | Ghi chú |
| --- | --- | --- |
| `POST /api/emergency/v1/windows` | token thiết bị laptop **hoặc** phiên admin | đăng ký claim (F2): `window_id`, `station_code`, `local_epoch`, `activated_by`, `activated_at`. Trùng `window_id` thì trả bản cũ; trạm đã có claim khác thì `CLAIM_EXISTS` |
| `POST /api/emergency/v1/import` | token thiết bị laptop (phải là `edge_id` của window) | batch ≤ 25; staging `ON CONFLICT(client_event_id)`; per-event `staged/duplicate/rejected` |
| `POST /api/emergency/v1/windows/{id}/manifest` | token thiết bị | `local_seq` min/max/count/hash, trả `missing_seq[]` |
| `GET /api/emergency/v1/windows/{id}/reconcile` | `admin`/`manager` | báo cáo §7.2 (read-only) |
| `POST /api/emergency/v1/windows/{id}/apply` | `admin`/`manager`, ≠ `activated_by`, audit | `request_id = EMG-<client_event_id>`; idempotent |
| `POST /api/emergency/v1/windows/{id}/handback` | `admin`/`manager`, ≠ `activated_by`, audit | kiểm điều kiện §8 |

**Reason code mới:**
- `FEATURE_DISABLED`, `CLAIM_EXISTS`, `WINDOW_UNKNOWN`, `NOT_WINDOW_OWNER`;
- `CONFLICT_OVERLAP`, `CONFLICT_FENCE`, `POSSIBLE_DUPLICATE_START`, `ORPHAN_FINISH`;
- `RULE_REJECT_PENDING`, `HANDBACK_PRECONDITION`.

## 11. Kiểm thử DEV (chỉ DEV/bench; thay T-01..T-18 của PR #80 cho phương án này)
**PASS chung:**
- 0 sự kiện local đã COMMIT bị mất;
- 0 phiên/sản lượng bị đếm đôi sau apply;
- 0 sự kiện vi phạm QC hold được áp;
- không có thay đổi nào ở Main trước khi người duyệt bấm.

| ID | Kịch bản | Cách làm (DEV) | Tiêu chí |
| --- | --- | --- | --- |
| E-01 | Standby refresh | timer 10 phút 24 h; tắt Main DEV giữa chừng | giữ bản cũ, rename nguyên tử, tuổi cache đúng; đúng 0 request ghi tới Main |
| E-02 | Bình thường không ảnh hưởng | chạy kiosk DEV 1 ca, có standby | latency/kết quả kiosk không đổi; flag OFF thì route mới trả `FEATURE_DISABLED` |
| E-03 | Bật Emergency đúng điều kiện | Main DEV chết, thử bật khi checklist thiếu mục | không bật được khi thiếu; bật được khi đủ; audit local |
| E-04 | Không tự failback | bật Emergency, rồi Main DEV sống lại | laptop vẫn Emergency; không import tự động |
| E-05 | Lost ACK lúc chuyển | proxy làm timeout START web sau khi Main đã commit; bật Emergency, START lại NV đó | import ra `POSSIBLE_DUPLICATE_START`; apply sau duyệt không tạo phiên đôi |
| E-06 | Lost ACK khi import/apply | proxy bỏ 30 % response import và apply, nhân đôi 10 % request | `duplicate` đúng; số phiên khớp; payload đổi → `IDEMPOTENCY_PAYLOAD_CONFLICT` |
| E-07 | Partition | xưởng mất WAN, Main DEV sống; một thiết bị khác của trạm và ESP vẫn ghi Main cho cùng NV | F2 có claim → `CONFLICT_FENCE`; không có claim → `OWNERSHIP_UNVERIFIED` + `CONFLICT_OVERLAP` |
| E-08 | Hai claim | bật Emergency trên 2 laptop DEV cho cùng trạm | Main nhận một claim, cái thứ hai `CLAIM_EXISTS` |
| E-09 | QC | đặt QC hold/đóng PO trên Main sau khi chụp cache, START trong Emergency | local nhận (provisional); apply → `REJECTED_ON_APPLY`, không áp |
| E-10 | Cache cũ | đặt tuổi cache 2 h và 13 h | 2 h: `SNAPSHOT_STALE`; 13 h: START bị chặn, FINISH vẫn nhận |
| E-11 | Reboot/mất điện laptop | reboot, kill -9 service, rút AC khi đang ghi | sự kiện đã COMMIT còn; `quick_check` OK; trang phục hồi trạng thái |
| E-12 | Handback | thử handback khi còn phiên mở, còn conflict, cùng người bật | bị chặn `HANDBACK_PRECONDITION`; đủ điều kiện thì OK, laptop về standby |
| E-13 | Manifest thiếu | xóa 1 sự kiện khỏi batch import | `missing_seq` báo đúng; apply bị chặn |
| E-14 | ESP song song | ESP DEV offline-journal cho NV X, laptop Emergency START NV X | sau ESP sync + import: `CONFLICT_OVERLAP` |
| E-15 | Bảo mật | quét cổng LAN/VPN; gọi import bằng token thiết bị khác | chỉ loopback; `NOT_WINDOW_OWNER`; không lộ QR/token trong log |
| E-16 | Flag tắt giữa chừng | tắt `EMERGENCY_IMPORT_ENABLED` khi đang import | `FEATURE_DISABLED`; dữ liệu staging/local còn nguyên; bật lại thì tiếp tục idempotent |

## 12. Runbook (tóm tắt)
| # | Tình huống | Bước |
| --- | --- | --- |
| RB-E1 | Nghi Main lỗi | tổ trưởng xem trang `/standby` (health, tuổi cache) → xác minh đường thứ hai → gọi admin. **ESP: không làm gì** (tự journal) |
| RB-E2 | Bật Emergency | đăng nhập local → checklist + lý do → F1: dừng thiết bị khác của trạm → mở `/emergency` → ghi giờ bật lên sổ ca. Nếu admin truy cập được Main: đăng ký claim (F2) |
| RB-E3 | Trong Emergency | thao tác bình thường; START "chưa rõ" thì chọn cờ; cache `EXPIRED` thì chỉ FINISH + phiếu giấy |
| RB-E4 | Main phục hồi | admin xác nhận Main ổn định ≥ 15 phút → tổ trưởng chuyển Draining → FINISH phiên mở → "Gửi lên Main" (import + manifest) |
| RB-E5 | Đối soát/apply | người duyệt (≠ người bật) xem báo cáo → xử lý conflict từng dòng → apply → kiểm tổng theo ca |
| RB-E6 | Handback | người duyệt bấm handback → laptop về standby → trình duyệt về URL Main → biên bản (số sự kiện, conflict, void, chênh lệch) |

## 13. Backlog (thay L-P0/L-P1 của PR #80 cho phương án này; ngày-người)
| ID | Hạng mục | Phụ thuộc | Ước lượng | Tiêu chí |
| --- | --- | --- | --- | --- |
| E-P0-0 | Owner xử lý S-1..S-4 của PR #80 (secret/dump production trên laptop, tunnel, shadow restore) | — | 1 d (owner) | biên bản; không còn dump/secret production trên đĩa không mã hóa |
| E-P0-1 | Dịch vụ standby: refresh timer (tái dùng `offline-snapshot`), cache hash QR, 3 bản, tuổi cache, trang `/standby` read-only | E-P0-0, kiosk identity DEV | 4 d | E-01/E-02 |
| E-P0-2 | Emergency local: tài khoản cục bộ, checklist bật/tắt, window/epoch, SQLite ghi + cờ provisional, trang `/emergency` (tái dùng UI/jsQR) | E-P0-1 | 7 d | E-03/04/10/11 |
| E-P0-3 | Main: 2 bảng staging + `POST windows/import/manifest`, flag OFF | — | 4 d | E-06/08/13/16 (phần import) |
| E-P0-4 | Main: báo cáo đối soát (overlap, fence, possible-duplicate, rule, orphan) + apply qua repository hiện có + handback, 2 người, audit; trang admin | E-P0-3 | 7 d | E-05/07/09/12/14 |
| E-P0-5 | Runbook RB-E1..E6 + diễn tập DEV đầy đủ E-01..E-16 có biên bản (SHA/hash artifact) | E-P0-1..4 | 3 d | 16/16 PASS |
| E-P0-6 | Laptop: systemd hardening, mask sleep, pin cạn tắt sạch, ufw chỉ loopback, mã hóa thư mục dữ liệu (theo PR #80 §4.1/4.6/4.9) | E-P0-0 | 2 d | E-11/E-15 |
| E-P1-1 | `kiosk.js`: lưu `request_id` treo + nút chuyển khẩn cấp (§6.3) | E-P0-4 | 2 d | E-05 cho kết quả chắc chắn (không cần người chọn) |
| E-P1-2 | Snapshot additive: QC hold + quyền → bỏ cờ `QC_UNVERIFIED`/`PERMISSION_UNVERIFIED` khi dữ liệu có | E-P0-1 | 4 d | E-09 chặn ngay tại local |
| E-P1-3 | F3: fence hot path START theo claim (flag riêng) | E-P0-4 | 3 d | E-07 trả `STATION_EMERGENCY_FENCED` trực tiếp |
| E-P1-4 | Nhiều laptop/máy khác qua LAN (HTTPS, CA nội bộ) | E-P0-6 | 5 d | camera máy khác chạy; ACL |
| E-P1-5 | Backup PITR/off-host Main (P0-09 cũ, vẫn cần, độc lập) | — | 5 d | drill có biên bản |

- **Tổng E-P0 ≈ 28 d** (so với ≈ 44 d của L-P0 và ≈ 79 d của mini PC).
- Thay đổi production ở P0 gồm 2 bảng mới, route mới sau flag OFF và 1 trang admin. Không chạm đường ghi hiện có.
- **Hạng mục của rev.1 bỏ hoặc hoãn:** P0-02 (LR outbox mọi sự kiện), P0-08 (web kiosk qua LR), lease 72 h toàn site, ESP trỏ về LR (L-P1-1).
- **Vẫn giữ:** P0-09 (backup), P0-10 (nghiệm thu ESP 5.6.17, lane phần cứng riêng), P1-06 (#69/#66), contract v2 (dài hạn).

## 14. Blocker / cần quyết định
1. **Owner xử lý S-1..S-4** trên laptop (PR #80 §2.3; chi tiết đã báo riêng ngoài Git) trước khi đặt cache/dữ liệu Emergency lên máy.
2. **Ngưỡng:** tuổi cache (1 h / 12 h), cửa sổ `UNKNOWN_PRIOR_OUTCOME` (15/30 phút), chu kỳ refresh (10 phút). Owner duyệt.
3. **Phạm vi trạm P0:** chỉ trạm Web Kiosk của laptop (đề xuất). Có cần phủ trạm ESP không? Nếu có thì cần firmware, nên không còn là P0.
4. **Vai trò:** `supervisor` có được **bật** Emergency (đề xuất: có); **apply/handback** chỉ `admin`/`manager` và khác người bật (đề xuất).
5. **DEV:** cần kiosk identity DEV cho laptop/VM test và một MESFlow DEV để chạy E-01..E-16. Không dùng production.
