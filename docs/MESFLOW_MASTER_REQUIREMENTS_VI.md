# MESFlow — Yêu Cầu Tổng (Bản Tiếng Việt, Tự Đầy Đủ, Độc Lập Với Agent)

Phiên bản nguồn đối chiếu: `71.0.0.221` (bản gốc tiếng Anh
`docs/MESFLOW_MASTER_REQUIREMENTS.md`, viết 2026-09-04) · Bản dịch
tiếng Việt này viết: 2026-09-05 · Nguồn sự thật (source of truth) để
sinh testcase QC, dành cho agent/LLM chỉ đọc tiếng Việt.

## 0. Cách dùng tài liệu này (đọc mục này trước)

**Tài liệu này tự đầy đủ (self-contained).** Nó được viết để một agent
QC hoặc LLM **không có quyền truy cập mã nguồn MESFlow, không có
quyền truy cập hệ thống MESFlow đang chạy, và không nhớ bất kỳ hội
thoại nào trước đó** vẫn có thể chỉ đọc riêng file này và sinh ra một
bộ testcase đầy đủ, hợp lệ cho toàn hệ thống. Mọi thông tin một testcase
cần — tên field, công thức, mã lỗi, quy tắc chuyển trạng thái chính
xác, dữ liệu mẫu — đều được viết ra đầy đủ ngay bên dưới, không tham
chiếu kiểu "xem mã nguồn" hay "hành vi hiện tại". Nếu bạn thấy một
yêu cầu vẫn ghi "xem implementation" hoặc không tự đầy đủ, đó là lỗi
của tài liệu này — hãy gắn cờ (flag), không được đoán và tự suy diễn.

**Đây là bản dịch/biên soạn tiếng Việt song hành với bản gốc tiếng
Anh** `docs/MESFLOW_MASTER_REQUIREMENTS.md`. Hai file giữ **cùng một bộ
ID** (`REQ-*`, `BR-*`, `NFR-*`, `REQ-UI-*`) — không tạo ID mới, không
đánh số lại. Khi hai bản có mâu thuẫn về nội dung diễn giải (không
phải ID), bản tiếng Anh là bản gốc kỹ thuật (được viết trực tiếp từ đọc
mã nguồn); bản tiếng Việt này là bản diễn giải đầy đủ ý nghĩa cho agent
chỉ đọc được tiếng Việt — nếu phát hiện sai khác, coi đó là lỗi cần báo
cáo (§21), không tự ý sửa một bên mà không đối chiếu bên kia.

**File đồng hành**: `docs/MESFLOW_QC_AGENT_TESTCASE_INPUT.md` là ghi
chú bàn giao ngắn cho agent chuẩn bị sinh testcase (bản tiếng Anh) —
đọc tài liệu này trước, file đó đọc sau.

**Bản đồ tài liệu** (giữ đúng thứ tự và số phần như bản gốc):
- **Phần A (§1–§14)**: đặc tả tham chiếu — danh mục module, ma trận
  RBAC, entity, state machine, luồng kiosk, vòng đời session, công
  thức KPI, quy tắc ngoại lệ (exception), schema import/export, danh
  mục lỗi, ma trận môi trường, persona/dữ liệu mẫu QC, tiêu chí NFR,
  giới hạn đã biết. Đọc các mục này trước — mọi phần sau chỉ trỏ lại
  đây thay vì lặp lại.
- **Phần B (§15)**: yêu cầu chức năng (`REQ-*`), mỗi khối một yêu cầu,
  mọi field đều điền đầy đủ hoặc ghi rõ N/A kèm lý do một dòng.
- **Phần C (§16)**: quy tắc nghiệp vụ (`BR-*`).
- **Phần D (§17)**: yêu cầu UI/UX.
- **Phần E (§18)**: hành trình người dùng đầu-cuối (end-to-end journey).
- **Phần F (§19)**: ma trận truy vết (traceability) đối chiếu với bộ
  test tự động hiện có.
- **Phần G (§20)**: hướng dẫn sinh testcase QC và schema output bắt
  buộc.
- **Phần H (§21)**: các khoảng trống/câu hỏi mở đã biết, tách riêng để
  không bị nhầm là hành vi đã đặc tả.

**Tính ổn định của ID yêu cầu**: ID giữ nguyên qua các phiên bản tài
liệu — một khi đã gán, ID không bao giờ được dùng lại cho một yêu cầu
khác, kể cả khi yêu cầu đó sau này bị loại bỏ (sẽ đánh dấu
`DEPRECATED` tại chỗ, không xóa và cấp lại số).

**Đính chính (2026-09-05, đã xác minh với mã nguồn)**: mọi path
**Kích hoạt bởi** cho một API nghiệp vụ ở Phần B (ví dụ `GET
/reports/employee-productivity`, `POST /work-sessions/start`, `POST
/production-orders/<id>/start`) đều **thiếu tiền tố `/api` thật** —
xác nhận trực tiếp qua `url_prefix='/api'` của mọi Blueprint nghiệp vụ
trong `app/mesflow/web/*.py` (analytics.py, execution.py,
master_data.py, exceptions.py, trace.py, users.py, và nhiều file khác
đều khai báo). **Path thật gọi được luôn có thêm `/api` ở đầu** so với
những gì Phần B hiển thị, trừ các trường hợp sau vốn đã đúng như đã
viết (không có tiền tố `/api`): các route trang (`/login`, `/app`,
`/kiosk`, `/dashboard`, `/tutorials/<filename>`), và bất kỳ path nào đã
hiển thị bắt đầu bằng `/api/` (một số route Kiosk v2 dạng
`/api/kiosk/v2/*` đã viết đúng sẵn). Lượt này không sửa từng chỗ một
trên toàn bộ 161 dạng path thiếu tiền tố (rủi ro sửa hàng loạt gây lỗi
mới nhanh hơn sửa lỗi cũ); xem `mesflow/docs/qc/API_MAP.yaml` để có
path chính xác, đã xác minh từ mã nguồn cho toàn bộ 183 route thật, và
`mesflow/docs/qc/REQUIREMENT_CODE_GAPS.md` để có phát hiện đầy đủ.

---

# PHẦN A — Đặc Tả Tham Chiếu

## 1. Phạm vi & thuật ngữ

### 1.1 MESFlow là gì

MESFlow là hệ thống điều hành và giám sát sản xuất (production
execution & monitoring) cho một xưởng cơ khí. Hệ thống theo dõi công
việc từ một Lệnh sản xuất (Production Order) đã phát hành xuống tới
từng phiên làm việc (Work Session) có tính giờ của từng công nhân trên
sàn xưởng, hiển thị các ngoại lệ (exception) và điểm nghẽn WIP
(work-in-progress), và báo cáo năng suất nhân viên. Đây là web app
render phía server (Flask/Jinja + JavaScript thuần) trên nền
PostgreSQL. Viewport desktop mục tiêu chính: 1366×768; **ngôn ngữ giao
diện là tiếng Việt xuyên suốt**.

### 1.2 Đối tượng người dùng và vai trò (role)

MESFlow có **đúng 6 role** — không có role nào khác. (Một tài liệu sản
phẩm cũ chỉ nhắc tới 3 role; tài liệu đó đã lỗi thời — danh sách dưới
đây là danh sách hiện hành, đã xác minh.)

| Mã role | Tên tiếng Việt | Đối tượng thực tế điển hình |
|---|---|---|
| `super_admin` | Super Admin / IT | Nhân sự IT/vận hành bảo trì chính hệ thống (health, chẩn đoán, restart dịch vụ) |
| `admin` | Quản trị viên | Quản trị viên nghiệp vụ toàn quyền |
| `manager` | Quản lý | Quản lý sản xuất — cấu hình dữ liệu nghiệp vụ, role nghiệp vụ có phạm vi quyền rộng nhất |
| `supervisor` | Quản đốc | Giám sát sàn xưởng — vận hành session, ngoại lệ, kiosk hàng ngày |
| `operator` | Vận hành | Công nhân sàn xưởng — chỉ xem trong app quản trị; công việc thật thực hiện qua Kiosk |
| `viewer` | Chỉ xem | Chỉ đọc trên hầu hết màn hình nghiệp vụ |

**Không có** role "QA Inspector", "Maintenance" hay "Kiosk User". Một
persona/tài khoản tên `maintenance` hay `kiosk01` trong dữ liệu seed
luôn thuộc một trong 6 role trên (thường là `operator`) — username
không phải là role.

### 1.3 Phân cấp dữ liệu

```
Sales Order (tùy chọn)
  └─ Production Order (PO — Lệnh sản xuất)
       └─ Part (Chi tiết/bộ phận)          (thuộc đúng 1 PO)
            └─ Operation (Công đoạn)        (thuộc đúng 1 Part)
                 └─ Work Session (Phiên làm việc — 1 nhân viên, 1 khoảng thời gian, 1 Operation)
                      ├─ QC Inspection (Kiểm tra chất lượng, tùy chọn)
                      ├─ Operation Adjustment (nhật ký sửa số lượng)
                      └─ Quantity Movement (sổ cái GOOD / DEFECT / REPAIRABLE)

Template (Mẫu quy trình) → khởi tạo (instantiate) thành một PO hoàn toàn mới với Part+Operation
  (một PO KHÔNG BAO GIỜ được tạo trực tiếp — chỉ được tạo bằng cách khởi tạo từ Template)

Employee (Nhân viên) — entity độc lập, được Work Session tham chiếu
Station / thiết bị Kiosk — entity độc lập, được Work Session tham chiếu
Exception (Ngoại lệ) — HAI hệ thống độc lập, không được nhầm lẫn:
  - session_exception_reviews  (hệ cũ, màn hình Quản lý Session)
  - exception_records          ("Trung tâm ngoại lệ" — hệ chính)
```

### 1.4 Bảng thuật ngữ (mọi thuật ngữ dùng ở nơi khác trong tài liệu)

| Thuật ngữ | Định nghĩa |
|---|---|
| **PO** | Production Order — Lệnh sản xuất — một lượt sản xuất một `product`, với `planned_quantity` (số lượng kế hoạch) đơn vị. |
| **Part** | Một chi tiết/bộ phận con thuộc 1 PO; có thể kèm file bản vẽ (`drawing_path`). |
| **Operation** | Một bước quy trình thuộc 1 Part — đơn vị mà công nhân quét/thao tác tại kiosk. |
| **Work Session** | Một phiên làm việc có tính giờ của 1 nhân viên trên 1 Operation. Đơn vị dữ liệu sản xuất nguyên tử (atomic). Chỉ có `status` = `OPEN` hoặc `CLOSED`. |
| **good_qty** | Số lượng sản phẩm đạt. Số nguyên, luôn ≥ 0. |
| **defect_qty** | Số lượng sản phẩm lỗi/NG. Số nguyên, luôn ≥ 0. |
| **rework_qty** | Trong `defect_qty`, bao nhiêu cái có thể sửa được (repairable). Số nguyên, luôn ≥ 0, luôn ≤ `defect_qty` cùng session. Do công nhân khai lúc kết thúc session ("Lỗi sửa được") và không bao giờ bị ghi đè sau đó — một lần sửa cộng vào `repaired_qty`, không phải cột này. |
| **repaired_qty** | Trong `rework_qty`, bàn SỬA HÀNG đã phục hồi được bao nhiêu cái. Những sản phẩm đó cũng được cộng vào `done_qty` của Operation. Xem REQ-RWK-001. |
| **scrap_qty** | Trong `rework_qty`, bàn SỬA HÀNG đã loại bỏ bao nhiêu cái sau khi xem xét. Tổng Phế là `(defect_qty − rework_qty) + scrap_qty` — phần chưa bao giờ được khai là sửa được, cộng với phần này. |
| **Chờ sửa** | `rework_qty − repaired_qty − scrap_qty`, chặn dưới ở 0. Suy ra mỗi lần đọc, không lưu trữ. REQ-RWK-001. |
| **quantity_confirmed** | Boolean. `TRUE` sau bất kỳ lần finish thật của operator hoặc bất kỳ lần admin/supervisor sửa (correction). Chỉ `FALSE` ngay sau khi auto-close, cho tới khi có người sửa xác nhận lại. |
| **excluded_from_reports** | Boolean. Khi `TRUE`, số liệu của session này bị loại khỏi mọi tổng hợp KPI/tiến độ/phát hiện ngoại lệ, nhưng bản ghi không bao giờ bị xóa và trạng thái `OPEN`/`CLOSED` của nó không đổi. |
| **Reportable session** (session được tính vào báo cáo) | Bộ lọc dùng chung cho mọi truy vấn KPI/báo cáo/phát hiện ngoại lệ: `status = 'CLOSED' AND excluded_from_reports = FALSE`. |
| **Input flow / material flow** (dòng vật tư) | Một Operation có thể được cấu hình để lấy trần nguyên liệu từ sản lượng của một Operation "nguồn" phía trên (loại GOOD hoặc REWORK). Xem công thức §8 và REQ-SESS-004/005. |
| **Auto-close** (tự động đóng) | Job chạy theo lịch, ép đóng một Work Session còn `OPEN` quá giờ kết thúc ca (shift) + thời gian ân hạn (grace period). Là luồng mã riêng biệt so với finish thủ công — xem §6. |
| **Kiosk v1** | Giao diện kiosk chạy trên trình duyệt (`/kiosk`, `/api/kiosk-web/*`). Dùng để test thủ công/demo trên trình duyệt. |
| **Kiosk v2** | Giao thức phần cứng ESP32 thật (`/api/kiosk/v2/*`), xác thực theo thiết bị, kiến trúc event-sourced. Đây là thứ phần cứng sàn xưởng thật giao tiếp. Xem §5. |
| **Trung tâm ngoại lệ (Exception Center)** | Bảng `exception_records` — bản ghi sự cố bền vững, khử trùng lặp theo `fingerprint`, có mức độ nghiêm trọng (severity) và vòng đời thật. Hệ thống ngoại lệ chính. |
| **Session Exceptions (hệ cũ)** | Bảng `session_exception_reviews` — luồng review theo từng session đơn giản hơn, cũ hơn, vẫn đang chạy trên màn hình Quản lý Session. |
| **Persona (chỉ dùng để test)** | `?persona=admin|manager|supervisor|operator|viewer` trên route autologin — **chỉ dùng để kiểm thử**, không bao giờ là khái niệm của môi trường production thật. Xem §11.4/§12.2. |
| **Trường PII** | Field chứa dữ liệu cá nhân của một người thật (số CMND/CCCD, địa chỉ, số điện thoại, v.v.) — xem entity employee ở §4.5 để có danh sách chính xác. |

---

## 2. Danh mục module & bản đồ điều hướng (navigation)

Đây là **sidebar điều hướng chính xác, hiện hành** (nguồn: định nghĩa
nav-menu của chính app), kèm `page` id nội bộ của từng màn hình, mã
quyền (permission) yêu cầu, và nhóm nav chứa nó. Một role không có
quyền được liệt kê sẽ **không thấy** mục sidebar đó — không hiển thị ở
dạng mờ/disable, mà biến mất hoàn toàn.

| Nhóm nav | Nhãn trang (tiếng Việt) | `page` id | Quyền yêu cầu | Ghi chú |
|---|---|---|---|---|
| *(cấp cao nhất)* | Tổng quan sản xuất | `overview` | `overview.view` | Trang đích sau khi đăng nhập |
| *(cấp cao nhất)* | Dashboard theo ngày | `dashboard` | `dashboard.view` | |
| Kế hoạch | Production Order | `production-orders` | `po.view` | |
| Kế hoạch | Template | `templates` | `template.view` | |
| Điều hành | Quản lý Session | `session-management` | `session.view` | "50 OP gần nhất, xem session, lọc và chỉnh sửa" |
| Điều hành | Trung tâm ngoại lệ | `session-exceptions` | `exceptions.view` | Exception Center |
| Điều hành | Gantt & Material Flow | `production-schedule` | `material_flow.view` | |
| Điều hành | Trạm kiosk | `kiosk-management` | `kiosk.view` | Đăng ký/health/log thiết bị |
| Điều hành | Báo cáo năng suất nhân viên | `employee-productivity` | `session.view` | KPI: % hoàn thành trung bình theo từng nhân viên |
| Danh mục | Nhân viên | `employees` | `employees.view` | Hồ sơ nhân viên + QR |
| Danh mục | Danh sách QR Code | `qr-print` | `qr.view` | Lọc/chọn/in hàng loạt nhãn QR |
| Danh mục | Thiết bị | `equipment` | `equipment.view` | |
| Quản trị | Người dùng | `users` | `users.view` | Tài khoản, role, mật khẩu |
| Quản trị | Lịch làm việc | `working-calendar` | `calendar.view` | Ca làm và thời gian nghỉ |
| Quản trị › Theo dõi & Nhật ký | Truy vết sản xuất | `production-trace` | `session.view` | Production Trace — dòng thời gian: PO, Session, số lượng, thay đổi |
| Quản trị › Theo dõi & Nhật ký | Nhật ký nghiệp vụ | `business-audit` | `business_audit.view` | Ai thay đổi gì/khi nào/vì sao |
| Quản trị › Theo dõi & Nhật ký | Nhật ký ứng dụng | `system-logs` | `logs.view` | Action log, trace lỗi API |
| Hệ thống *(chỉ super_admin)* | Tổng quan hệ thống | `system-overview` | — (chỉ kiểm tra role) | Health App/DB/QA Center/Deploy Agent |
| Hệ thống *(chỉ super_admin)* | Lỗi hệ thống | `system-errors` | — | Lỗi HTTP 500, lỗi DB, dịch vụ không khỏe — khác với ngoại lệ session |
| Hệ thống *(chỉ super_admin)* | Nhật ký | `system-logs-it` | — | Log MESFlow/DB/QA Center/Deploy Agent |
| Hệ thống *(chỉ super_admin)* | Dịch vụ | `system-services` | — | Health + restart, gate bằng allowlist |
| Hệ thống *(chỉ super_admin)* | Chẩn đoán | `system-diagnostics` | — | Kiểm tra DB/migration/QA Center/Deploy Agent |
| Hệ thống *(chỉ super_admin)* | Nhật ký quản trị | `system-audit` | — | Ai cấp quyền Super Admin, ai restart dịch vụ, khi nào |
| *(cấp cao nhất)* | Hướng dẫn | `tutorials` | — (chỉ cần `login_required`) | Hướng dẫn văn bản + video, gồm cả tab con ESP Kiosk |

**Quy tắc truy cập** (chính xác, lấy nguyên văn từ hàm gate của app):
`canOpenPage(page)` = nếu `page` là 1 trong 6 trang "Hệ thống" ở trên,
chỉ cho phép khi role của session **đúng chữ là** `super_admin`
(**không bao giờ** thỏa mãn bởi `admin`); còn lại thì cho phép khi
session có mã quyền của trang đó, hoặc trang không yêu cầu quyền nào
(`tutorials`).

**Các trang tồn tại nhưng không có trong sidebar** (mở qua hành động
trực tiếp, không qua click nav): chi tiết/sửa PO, editor cây Template,
drawer chi tiết Session, drawer chi tiết Exception, modal sửa User,
modal sửa/tạo Employee, editor ca của Lịch làm việc. Các trang này kế
thừa cùng quyền với trang cha (parent list page) của chúng.

**Các trang không thuộc app quản trị**: `/login` (public), `/kiosk`
(giao diện web Kiosk v1, có mô hình xác thực riêng — xem §5),
`/api/kiosk/v2/*` (Kiosk v2, xác thực bằng token thiết bị, không có
giao diện trình duyệt riêng).

---

## 3. Ma trận Role/Permission (chi tiết)

### 3.1 Danh mục quyền đầy đủ

40 mã quyền. `module`/`page`/`action` là field metadata hiển thị trên
màn hình Người dùng & Phân quyền, không phải là điều kiện kiểm tra
truy cập riêng.

| Mã | Module (tiếng Việt) | Hành động | Page id |
|---|---|---|---|
| `overview.view` | Tổng quan | view | overview |
| `dashboard.view` | Dashboard | view | dashboard |
| `po.view` | Production Order | view | production-orders |
| `po.edit` | Production Order | edit | production-orders |
| `template.view` | Template | view | templates |
| `template.edit` | Template | edit | templates |
| `session.view` | Session | view | session-management |
| `session.edit` | Session | edit | session-management |
| `exceptions.view` | Session bất thường | view | session-exceptions |
| `exceptions.resolve` | Session bất thường | edit | session-exceptions |
| `material_flow.view` | Gantt & Material Flow | view | production-schedule |
| `material_flow.edit` | Gantt & Material Flow | edit | production-schedule |
| `kiosk.view` | Trạm kiosk | view | kiosk-management |
| `kiosk.manage` | Trạm kiosk | edit | kiosk-management |
| `ota.view` | ESP Kiosk OTA | view | esp-ota |
| `ota.firmware.manage` | ESP Kiosk OTA | edit | esp-ota |
| `ota.deploy` | ESP Kiosk OTA | deploy | esp-ota |
| `ota.control` | ESP Kiosk OTA | control | esp-ota |
| `ota.approve_stage` | ESP Kiosk OTA | approve | esp-ota |
| `ota.emergency_stop` | ESP Kiosk OTA | emergency | esp-ota |
| `ota.manage_policy` | ESP Kiosk OTA | policy | esp-ota |
| `ota.manage_global_switch` | ESP Kiosk OTA | global | esp-ota |
| `logs.view` | Nhật ký hệ thống | view | system-logs |
| `logs.manage` | Nhật ký hệ thống | edit | system-logs |
| `employees.view` | Nhân viên | view | employees |
| `employees.edit` | Nhân viên | edit | employees |
| `qr.view` | QR Code | view | qr-print |
| `equipment.view` | Thiết bị | view | equipment |
| `equipment.edit` | Thiết bị | edit | equipment |
| `users.view` | Người dùng | view | users |
| `users.manage` | Người dùng | edit | users |
| `roles.manage` | Phân quyền | admin | users |
| `calendar.view` | Lịch làm việc | view | working-calendar |
| `calendar.edit` | Lịch làm việc | edit | working-calendar |
| `business_audit.view` | Nhật ký nghiệp vụ | view | business-audit |
| `operations.view` | Operations Center | view | operations-center |
| `system_logs.view` | Nhật ký hệ thống (kỹ thuật) | view | operations-center |
| `diagnostics.run` | Chẩn đoán | edit | operations-center |
| `deploy.view` | Deploy | view | operations-center |
| `deploy.execute` | Deploy | admin | operations-center |

### 3.2 Ma trận cấp quyền (role → quyền, chính xác, hiện hành)

`✓` = được cấp. `admin` và `super_admin` **ngoài ra còn bỏ qua toàn bộ
bảng này** đối với các quyền nghiệp vụ thông thường (xem §3.3) — cột
`admin` bên dưới là nội dung thô của bảng cấp quyền, thực chất không
còn ý nghĩa vì có cơ chế bypass, chỉ hiển thị ở đây cho đầy đủ/phục vụ
audit.

| Quyền | admin* | manager | supervisor | operator | viewer |
|---|:---:|:---:|:---:|:---:|:---:|
| overview.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| dashboard.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| po.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| po.edit | ✓ | ✓ | | | |
| template.view | ✓ | ✓ | | | ✓ |
| template.edit | ✓ | ✓ | | | |
| session.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| session.edit | ✓ | ✓ | ✓ | | |
| exceptions.view | ✓ | ✓ | ✓ | | ✓ |
| exceptions.resolve | ✓ | ✓ | ✓ | | |
| material_flow.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| material_flow.edit | ✓ | ✓ | ✓ | | |
| kiosk.view | ✓ | ✓ | ✓ | ✓ | |
| kiosk.manage | ✓ | ✓ | ✓ | | |
| ota.view | ✓ | ✓ | ✓ | | |
| ota.firmware.manage | ✓ | ✓ | | | |
| ota.deploy | ✓ | ✓ | | | |
| ota.control | ✓ | ✓ | | | |
| ota.approve_stage | ✓ | ✓ | | | |
| ota.emergency_stop | ✓ | | | | |
| ota.manage_policy | ✓ | ✓ | | | |
| ota.manage_global_switch | ✓ | | | | |
| logs.view | ✓ | ✓ | | | |
| logs.manage | ✓ | | | | |
| employees.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| employees.edit | ✓ | ✓ | | | |
| qr.view | ✓ | ✓ | ✓ | ✓ | ✓ |
| equipment.view | ✓ | ✓ | ✓ | | ✓ |
| equipment.edit | ✓ | ✓ | | | |
| users.view | ✓ | | | | |
| users.manage | ✓ | | | | |
| roles.manage | ✓ | | | | |
| calendar.view | ✓ | ✓ | ✓ | | ✓ |
| calendar.edit | ✓ | ✓ | | | |
| business_audit.view | | ✓ | ✓ | | |
| operations.view | | ✓ | | | |
| system_logs.view | | ✓ | | | |
| deploy.view | | ✓ | | | |

*Cột `admin` ở trên là bảng cấp quyền thô; §3.3 giải thích vì sao nó
không ảnh hưởng tới hành vi thực tế.

### 3.3 Quy tắc thực thi (chính xác, không mơ hồ)

1. **Bypass của `admin`**: `role == 'admin'` (hoặc `super_admin`, đối
   với quyền nghiệp vụ thông thường) → mọi kiểm tra quyền trả về
   `True` ngay lập tức, bất kể bảng §3.2 nói gì. Hệ quả: sửa dòng của
   `admin` qua `PUT /api/roles/admin/permissions` được API chấp nhận
   nhưng **không có tác dụng** — server âm thầm ép bộ quyền của
   `admin` trở lại "mọi quyền" ngay trong cùng lệnh gọi đó.
2. **`super_admin` và System Console**: 6 trang "Hệ thống" (§2) và API
   của chúng (`GET/POST /api/system-health/*`) kiểm tra **chuỗi role
   đúng nghĩa đen của session** — chỉ thỏa khi là `super_admin`,
   **không bao giờ** thỏa bởi `admin`, dù `admin` có cơ chế bypass
   quyền nghiệp vụ ở trên. Một session `admin` gọi API System Console
   sẽ nhận `403 FORBIDDEN`.
3. **Fail-closed (mặc định từ chối)**: nếu bản thân việc tra cứu quyền
   bị lỗi (ví dụ bảng metadata RBAC không truy cập được), kết quả kiểm
   tra là `False` (từ chối), không bao giờ là `True`.
4. **Response chuẩn khi thiếu quyền** (bất kỳ role nào, bất kỳ route
   nào bị gate): `HTTP 403`, body
   `{"ok": false, "error": "FORBIDDEN", "permission": "<code>", "message": "Bạn không có quyền thực hiện thao tác này"}`.
5. **Không có session**: `HTTP 401`, `{"ok": false, "error": "AUTH_REQUIRED"}`.
6. **Session hết hạn**: `HTTP 401`,
   `{"ok": false, "error": "SESSION_EXPIRED", "reason": "<idle|absolute>", "message": "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."}`.

### 3.4 Ngoại lệ có chủ đích, khác quy tắc chung theo tiền tố route

Một số route cụ thể **cố ý hẹp hơn** hoặc **rộng hơn** so với quy tắc
chung mà bảng §3.1 gợi ý theo tiền tố URL. Đây là hành vi thật, hiện
hành, đã xác nhận — kiểm thử từng cái một cách tường minh, đây chính
xác là loại lỗi mà một test dựa-trên-tiền-tố ngây thơ sẽ sai:

| Route | Quy tắc chung sẽ nói | Quy tắc thực tế |
|---|---|---|
| `DELETE /api/production-orders/<id>/force` | `po.edit` (admin+manager) | **Chỉ admin** |
| `POST /api/production-orders/<id>/start` | `po.edit` (admin+manager) | **admin + manager + supervisor** |
| `POST /api/templates/demo/seed`, `DELETE /api/templates/demo` | `template.edit` (admin+manager) | **Chỉ admin** |
| `GET /api/templates/<id>/export-workbook` | Giới hạn theo `template.view` | **admin + manager + viewer** (chỉ đọc, mở rộng) |

### 3.5 Quy tắc thời gian session/xác thực

| Quy tắc | Giá trị |
|---|---|
| Timeout session do không hoạt động (idle) | **14 ngày** không hoạt động (`MESFLOW_SESSION_IDLE_MINUTES`, mặc định 20160). Cửa sổ **trượt**: mỗi request hợp lệ ghi lại `last_activity_at` và Flask gửi lại cookie với `Max-Age` mới, nên người đang làm việc không bao giờ bị ngắt. |
| Trần tuyệt đối của session | **30 ngày** kể từ lúc đăng nhập, bất kể hoạt động (`MESFLOW_SESSION_ABSOLUTE_HOURS`, mặc định 720). **Không** được refresh bởi hoạt động. |
| Timeout idle chế độ Kiosk | 15 phút — **cố ý không nới**. Thiết bị dùng chung bị bỏ lại trong trạng thái đăng nhập là rủi ro bàn giao thật; sự tiện lợi của trình duyệt văn phòng không được mua bằng nó. |

#### 3.5.1 Đăng nhập bền (persistent login)

Cookie session là **cookie ký (signed cookie)**, không có session store phía
server — nhờ đó đăng nhập **sống qua restart container và qua deploy đổi image**
mà không cần persist gì, miễn là `MESFLOW_SECRET_KEY` **ổn định** (lấy từ env;
production từ chối giá trị placeholder). Không được sinh secret ngẫu nhiên mỗi
lần khởi động.

| Thuộc tính cookie | Giá trị | Lý do |
|---|---|---|
| `Max-Age` / `Expires` | Có, bằng trần tuyệt đối | Thiếu nó cookie là **cookie phiên trình duyệt** và bị xoá khi đóng trình duyệt — không TTL phía server nào cứu được. Đây từng là nguyên nhân chính khiến user bị logout. |
| `HttpOnly` | Bật | JS không đọc được; không lưu token vào `localStorage`. |
| `Secure` | Theo `WORKSHOP_COOKIE_SECURE` (production = 1) | Bắt buộc trên HTTPS. |
| `SameSite` | `Lax` | |
| `Path` | `/` | |
| Kiosk | **Không** `Max-Age` | Terminal dùng chung không để lại cookie bền sau khi người thao tác rời đi. |

**Thu hồi (revocation).** Một cookie ký không tự thu hồi được; `users.session_epoch`
(migration `0050`) là **phiên bản session**. Nó được trộn vào dấu `auth_epoch`
ghi trong cookie lúc đăng nhập và đối chiếu lại ở mỗi request:

| Sự kiện | Hiệu lực |
|---|---|
| Đăng xuất thủ công | Tăng `session_epoch` → mọi cookie đã cấp cho user đó **hết hiệu lực ngay**, kể cả bản sao lấy trước lúc logout. Phạm vi là **theo user**, nên "đăng xuất" nghĩa là đăng xuất ở mọi thiết bị. |
| Đổi mật khẩu | `password_hash` đổi **và** `session_epoch` tăng → session cũ 401/redirect login. |
| Admin vô hiệu hoá tài khoản | `active=false` → session cũ hết hiệu lực. |
| Lỗi hạ tầng khi kiểm tra | **Fail open** (giữ session) và ghi cảnh báo — một sự cố DB thoáng qua không được đăng xuất toàn xưởng. Chỉ khi đối chiếu thật sự lệch mới **fail closed**. |
| Session cấp trước migration `0050` | Không mang `auth_epoch` → không bị ép đăng xuất khi deploy; nhận trường này ở lần đăng nhập kế tiếp. |

`auth_epoch` là HMAC khoá bằng `MESFLOW_SECRET_KEY`, cắt ngắn 16 ký tự hex —
cookie không mang vật liệu suy ra được từ password hash, và giá trị này **không
bao giờ được ghi log**.

#### 3.5.2 Đăng nhập bền TRÊN ĐIỆN THOẠI

Tiến trình trình duyệt trên máy bàn gần như không bao giờ chết, nên cookie
thiếu `Max-Age` vẫn "trông ổn" ở đó. **iOS Safari thì thu hồi tab nền liên
tục**, và khi tab bị thu hồi thì mọi cookie không có hạn biến mất theo. Chính
sự bất đối xứng này khiến "máy bàn vẫn vào được" KHÔNG phải bằng chứng, nên
yêu cầu dưới đây được phát biểu riêng:

- Đăng nhập trên điện thoại phải để lại cookie session có **hạn thật**
  (`expires > 0`), không phải cookie sống theo tab.
- Đi qua các màn hình **không được sinh 401** và **không bị chuyển hướng về
  `/login`** khi phiên vẫn trong hạn.
- Sau khi tab bị thu hồi rồi mở lại với cùng storage, phiên phải còn **dùng
  được** — `GET /` chuyển sang `/app` và `GET /api/auth/me` trả 200 — chứ
  không chỉ "còn cookie".
- Khi cookie phiên thật sự mất, phản hồi đá người dùng ra là: điều hướng trang
  trả **302 → `/login`**, API trả **401 `AUTH_REQUIRED`**, và `core/net.js`
  biến nó thành `location.href='/login'`.

Traceability: `tests/test_persistent_login_session.py` (có negative proof bằng
mutation), `tests/e2e/persistent-login.spec.js` (máy bàn, trình duyệt thật),
`tests/e2e/mobile-persistent-login.spec.js` (**WebKit + device descriptor
iPhone** — bộ máy bàn không thể bắt được lỗi tab bị thu hồi).

---

## 4. Entity nghiệp vụ — định nghĩa field và quan hệ

Kiểu dữ liệu là kiểu PostgreSQL thật đã khai báo. `NN` = NOT NULL.
`FK→X` = khóa ngoại tới bảng X. `def` = giá trị mặc định nếu bỏ trống.

### 4.1 `production_orders` (PO)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| code | text | NN, unique |
| sales_order_id | bigint | FK→sales_orders, nullable, ON DELETE SET NULL |
| product | text | NN |
| planned_quantity | int | NN, def 0, **phải > 0 khi tạo** |
| status | text | NN, def `PLANNED`, enum: `DRAFT, PLANNED, RELEASED, IN_PROGRESS, PAUSED, COMPLETED, CANCELLED` |
| priority | text | NN, def `NORMAL`, enum: `LOW, NORMAL, HIGH, URGENT` |
| due_date | date | nullable |
| planned_start_at / planned_end_at | timestamptz | nullable; nếu cả 2 đều có, end phải sau start nghiêm ngặt |
| notes | text | NN, def `''` |
| created_at / updated_at | timestamptz | NN |

Quan hệ: có nhiều `parts`, có nhiều `operations` (FK denormalize, cũng
truy cập được qua part), tùy chọn thuộc về một `sales_order`.

### 4.2 `parts` (Chi tiết/bộ phận)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| production_order_id | bigint | NN, FK→production_orders, ON DELETE CASCADE |
| code | text | NN, unique **trong cùng 1 PO** (`UNIQUE(production_order_id, code)`) |
| name | text | NN |
| drawing_path | text | NN, def `''` |
| sort_order | int | NN, def 0 |
| active | bool | NN, def true |
| created_at / updated_at | timestamptz | NN |

### 4.3 `operations` (Công đoạn)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| production_order_id | bigint | NN, FK→production_orders, CASCADE |
| part_id | bigint | NN, FK→parts, CASCADE |
| equipment_id | bigint | FK→equipment, nullable, ON DELETE SET NULL |
| code | text | NN, **unique toàn cục** (không chỉ trong phạm vi PO) |
| name | text | NN |
| plan_qty | int | NN, def 0 |
| done_qty | int | NN, def 0 — **được tính toán, người dùng không ghi trực tiếp** (xem §5.2) |
| defect_qty | int | NN, def 0 — được tính toán |
| rework_qty | int | NN, def 0 — được tính toán (thêm bởi migration `0022_rework_flow`) |
| status | text | NN, def `PLANNED` — được tính toán, xem state machine §6.2 |
| sort_order | int | NN, def 0 |
| qr | text | NN, unique |
| standard_seconds_per_unit | numeric(12,3) | NN, def 0 — dùng trong công thức năng suất, §8 |
| repair_cycle_time_seconds_per_unit | numeric(12,3) | NN, def 0 |
| predecessor_operation_id | bigint | nullable — quan hệ phụ thuộc thuần thời gian/thứ tự, xem §4.9 |
| dependency_type | text | NN, def `FS` (Finish-to-Start) |
| lag_minutes | int | NN, def 0 |
| planned_start_at / planned_end_at | timestamptz | nullable |
| input_flow_enabled | bool | NN, def false |
| input_source_operation_id | bigint | nullable — Operation nguồn phía trên mà Operation này lấy vật tư |
| input_source_kind | text | NN, def `GOOD`, enum `GOOD, REWORK` — lấy loại sản lượng nào từ nguồn |
| defects_consume_input | bool | NN, def true |
| created_at / updated_at | timestamptz | NN |

### 4.4 `work_sessions` (Phiên làm việc)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| employee_id | bigint | NN, FK→employees, ON DELETE RESTRICT |
| operation_id | bigint | NN, FK→operations, ON DELETE RESTRICT |
| station_id | bigint | FK→stations, nullable, ON DELETE SET NULL |
| device_uuid | text | NN, def `''` |
| status | text | NN, def `OPEN`, enum: **chỉ** `OPEN, CLOSED` — **không bao giờ có giá trị nào khác** |
| started_at | timestamptz | NN, def now |
| ended_at | timestamptz | nullable (set khi đóng) |
| good_qty / defect_qty | int | NN, def 0, luôn được clamp ≥ 0 khi ghi |
| rework_qty | int | NN, def 0, luôn ≤ defect_qty cùng dòng (CHECK `ck_work_sessions_rework_le_defect`) |
| repaired_qty | int | NN, def 0 — thêm bởi `0051_repair_pending_semantics`; `repaired_qty + scrap_qty ≤ rework_qty` (CHECK `ck_work_sessions_resolved_le_rework`) |
| scrap_qty | int | NN, def 0 — thêm bởi `0044_rework_queue`; loại bỏ tại bàn SỬA HÀNG |
| note | text | NN, def `''` |
| start_request_id | text | NN, **unique** — khóa idempotency cho lệnh gọi start |
| finish_request_id | text | unique, nullable — khóa idempotency cho lệnh gọi finish |
| close_reason | text | NN, def `''` — `'AUTO_SHIFT_END'` khi auto-close, rỗng nếu finish thủ công |
| closed_by_system | bool | NN, def false — chỉ `TRUE` khi auto-close |
| shift_boundary_used_at | timestamptz | nullable — mốc giờ kết thúc ca đã dùng, nếu bị auto-close |
| started_at_trusted / ended_at_trusted | bool | NN, def false — timestamp có đến từ đồng hồ thiết bị offline đã xác thực hay không |
| quantity_confirmed | bool | NN, def **true** — xem §1.4/§6.4 |
| excluded_from_reports | bool | NN, def false |
| exclusion_reason | text | NN, def `''` |
| excluded_by | text | NN, def `''` |
| excluded_at | timestamptz | nullable |
| created_at / updated_at | timestamptz | NN |

**Ràng buộc DB-enforced** (migration 0054): `CREATE UNIQUE INDEX ON work_sessions(employee_id, operation_id) WHERE status='OPEN'`
— một nhân viên có thể giữ **nhiều session `OPEN` cùng lúc trên các Operation
KHÁC nhau** (người trông 2-3 máy là chuyện bình thường ngoài xưởng), nhưng
**không bao giờ hai session `OPEN` trên cùng một Operation**. Ép ở mức
database, không chỉ ở logic ứng dụng.

Vế sau không phải chi tiết kỹ thuật mà là điều kiện của luồng quét: tem QR
Operation là thứ kiosk dùng để chọn session cần nhập sản lượng. Nếu một người
có thể mở hai session trên cùng một Operation thì tem đó hết định danh duy nhất
được, và màn hình buộc phải bắt người đứng máy chọn tay.

Trước 0054 khoá chỉ gồm `employee_id` (một session `OPEN` mỗi người).
Ràng buộc cũ hàm ý ràng buộc mới, nên việc nới không cần dọn dữ liệu.

### 4.5 `employees` (Nhân viên)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| employee_no | text | NN, unique, **luôn viết hoa khi ghi** |
| name | text | NN |
| department | text | NN, def `''` |
| position | text | NN, def `''` |
| employment_status | text | NN, def `'Đang làm'` (văn bản tự do, nhưng chuỗi đúng nghĩa `'Đã nghỉ'` là giá trị đặc biệt duy nhất khiến `active` đổi) |
| active | bool | NN, def true — **được tính toán**: `active = (employment_status != 'Đã nghỉ')`, không được set trực tiếp độc lập |
| qr | text | NN, unique |
| birth_date, identity_issue_date, start_date, end_date | date | nullable — chuỗi rỗng khi ghi được ép thành `NULL` |
| hometown, phone, identity_number, current_address, contract_1, contract_2 | text | NN, def `''` — các field PII |
| created_at / updated_at | timestamptz | NN |

### 4.6 `stations` (Trạm/thiết bị)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| code | text | NN, unique |
| name | text | NN |
| workshop, production_line | text | NN, def `''` |
| active | bool | NN, def true |

### 4.7 `users` (Tài khoản)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| username | text | NN, unique |
| display_name | text | NN |
| password_hash | text | NN — không API nào trả về giá trị này |
| role | text | NN — một trong 6 mã ở §1.2 |
| active | bool | NN, def true |
| must_change_password | bool | NN, def false |
| created_at / updated_at | timestamptz | NN |

### 4.8 `exception_records` (Trung tâm ngoại lệ)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| exception_type | text | NN — một trong 7 loại ở §9.1 |
| severity | text | NN, enum `CRITICAL, HIGH, MEDIUM, LOW` |
| status | text | NN, def `OPEN`, enum `OPEN, ACKNOWLEDGED, RESOLVED, AUTO_IGNORED, MANUAL_IGNORED` |
| entity_type, entity_id | text/bigint | NN — nguồn gây ra ngoại lệ |
| employee_id, production_order_id, part_id, operation_id, session_id | bigint | FK nullable, `ON DELETE SET NULL` |
| title, message, recommended_action | text | NN |
| fingerprint | text | NN — xem BR-015 về quy tắc unique |
| metadata_json | jsonb | NN, def `{}` |
| condition_active | bool | NN, def true |
| occurrence_no | int | NN, def 1, > 0 |
| row_version | int | NN, def 1, > 0 — version cho optimistic-concurrency |
| detected_at | timestamptz | NN |
| acknowledged_at, resolved_at, ignored_at | timestamptz | nullable |
| acknowledged_by, resolved_by | bigint | FK→users, nullable |
| auto_ignore_reason, auto_ignored_at | text/timestamptz | nullable |

**Ràng buộc DB-enforced**: `CREATE UNIQUE INDEX ON exception_records(fingerprint) WHERE status IN ('OPEN','ACKNOWLEDGED')`
— tối đa một bản ghi **đang active** cho mỗi fingerprint; một điều kiện
đã resolved/ignored xảy ra lại sẽ tạo bản ghi mới (occurrence mới),
không bao giờ hồi sinh bản ghi cũ.

### 4.9 `session_exception_reviews` (Session Exceptions — hệ cũ)

| Field | Kiểu | Ràng buộc |
|---|---|---|
| id | bigint | PK |
| session_id | bigint | NN, FK→work_sessions, CASCADE |
| exception_code | text(40) | NN |
| exception_fingerprint | text(120) | NN |
| workflow_status | text(20) | NN, def `NEW`, enum `NEW, IN_PROGRESS, RESOLVED, IGNORED` |
| resolution | text(40) | NN, def `''` |
| note | text | NN, def `''` |
| assigned_to, started_by, resolved_by | text(120) | NN, def `''` |
| started_at, resolved_at | timestamptz | nullable |

Unique trên `(session_id, exception_fingerprint)`.

### 4.10 Các bảng phụ trợ khác (chỉ nêu field liên quan tới dữ liệu test)

- **`qc_inspections`**: `session_id` (FK), `operation_id` (FK),
  `inspector_user_id` (FK→users), `status` (`OPEN`/`COMPLETED`),
  `good_qty`, `defect_qty`, `defect_reason`.
- **`operation_adjustments`**: `session_id`, `operation_id`,
  `old_good_qty`/`new_good_qty`, `old_defect_qty`/`new_defect_qty`,
  `old_rework_qty`/`new_rework_qty`, `reason` (NN), `adjusted_by` (FK→users).
- **`penalty_tickets`**: `employee_id`, `operation_id` (nullable),
  `session_id` (nullable), `points`, `reason`, `status`, `issued_by`.
- **`templates` / `template_parts` / `template_operations`**: có cấu
  trúc giống `production_orders`/`parts`/`operations` trừ các field
  runtime (`done_qty`, v.v.), cộng thêm `templates.version` (text, def
  `'1.0'`) và `templates.source_workbook`.
- **`work_shifts`** (ca làm việc): `code` (unique), `name`, `timezone`
  (def `Asia/Ho_Chi_Minh`), `anchor_start`/`anchor_end` (time),
  `cross_midnight` (bool — ca qua đêm), `target_minutes` (int, def
  480), `working_weekdays` (mảng smallint, 0=Thứ Hai..6=Chủ Nhật, def
  `[0,1,2,3,4,5]`), `active` (bool).
- **`work_shift_intervals`**: `shift_id` (FK), `interval_type`
  (`WORK`/`BREAK`), `start_minute`/`end_minute` (int, phút tương đối
  theo ca, ràng buộc `end > start` bằng CHECK constraint), `label`.
- **`kiosk_identities`**: `device_uuid` (unique), `device_name`,
  `station_id` (FK, nullable), `status` (def `PENDING`), `token_hash`,
  `firmware_version`, `last_ip`, `last_seen_at`.

---

## 5. State machine (máy trạng thái)

### 5.1 Work Session (Phiên làm việc)

```
                    start()
                      │
                      ▼
                   [OPEN]  ─────────────────┐
                      │                     │
       finish()       │      auto-close (job hệ thống,
   (hành động thật     │      hết giờ ca + ân hạn, chỉ
    của operator)      │      áp dụng khi vẫn còn OPEN)
                      ▼                     ▼
                  [CLOSED]              [CLOSED]
           close_reason=''         close_reason='AUTO_SHIFT_END'
           closed_by_system=FALSE  closed_by_system=TRUE
           quantity_confirmed=TRUE quantity_confirmed=FALSE
```

**Không có** chuyển trạng thái nào từ `CLOSED` về lại `OPEN` ở bất kỳ
đâu trong hệ thống — không tồn tại hành động "mở lại" (reopen). Nếu
một kế hoạch test yêu cầu mở lại một session đã đóng, đó là đang test
một tính năng không tồn tại (đánh dấu là khoảng trống — SPEC-GAP,
không được giả định nó phải hoạt động).

Hai cờ boolean độc lập, đặt chồng lên trên `status`, thay đổi bởi các
hành động riêng biệt, không phải là các state bổ sung:
- `quantity_confirmed`: chỉ bị đặt `FALSE` bởi auto-close; được đặt
  lại `TRUE` bởi bất kỳ lần sửa nào của supervisor/admin (`adjust()`
  hoặc `edit_session()`).
- `excluded_from_reports`: được đặt `TRUE`/`FALSE` bởi hành động
  exclude/restore tường minh, mỗi hành động yêu cầu lý do (reason)
  không rỗng; không bao giờ làm thay đổi `status`.

### 5.2 Trạng thái Operation (hoàn toàn được tính toán — tính lại sau
mỗi thay đổi session liên quan; chỉ `CANCELLED` được set bởi hành động
người dùng trực tiếp)

Đánh giá theo đúng thứ tự này, khớp điều kiện đầu tiên sẽ dừng:

| # | Điều kiện | Trạng thái kết quả |
|---|---|---|
| 1 | trạng thái hiện tại đã là `CANCELLED` | `CANCELLED` (dính vĩnh viễn) |
| 2 | có bất kỳ session nào của Operation này đang `OPEN` | `IN_PROGRESS` |
| 3 | trạng thái hiện tại là `COMPLETED` và không còn session nào tính vào báo cáo | `COMPLETED` (giữ nguyên kể cả khi mọi lịch sử đã bị loại trừ) |
| 4 | `plan_qty > 0` và `good_qty ≥ plan_qty` | `COMPLETED` |
| 5 | trạng thái hiện tại là `PAUSED` | `PAUSED` (dính — không đổi qua các lần reconcile thông thường phát sinh từ hoạt động không liên quan khác trên cùng PO) |
| 6 | có ít nhất một session tính vào báo cáo | `IN_PROGRESS` |
| 7 | trạng thái hiện tại là một trong `DRAFT, PLANNED, RELEASED, READY` | không đổi |
| 8 | *(mặc định, không khớp điều kiện nào ở trên)* | `PLANNED` |

Hành động người dùng tường minh: `POST /operations/<id>/cancel` →
`CANCELLED`. Bị từ chối (`409`) nếu Operation đã `COMPLETED` (phải
dùng luồng rework riêng) hoặc có bất kỳ session `OPEN` nào (phải đóng
trước).

### 5.3 Trạng thái Production Order (PO)

Enum: `DRAFT, PLANNED, RELEASED, IN_PROGRESS, PAUSED, COMPLETED, CANCELLED`.

Chuyển trạng thái **duy nhất** được ép trong mã nguồn là **Start**:
`POST /production-orders/<id>/start`
- Yêu cầu PO có ≥ 1 Operation (nếu không → `409`, "PO chưa có
  Operation. Hãy thêm Operation trước khi Start.").
- Bị từ chối nếu trạng thái hiện tại là `COMPLETED` hoặc `CANCELLED`
  ("PO đã hoàn thành hoặc đã hủy nên không thể Start").
- **Idempotent**: nếu đã `IN_PROGRESS`, trả về thành công với
  `already_started: true` (không phải lỗi).
- Khi thành công: `status → IN_PROGRESS`.

Mọi thay đổi trạng thái khác đi qua một PATCH tổng quát chỉ kiểm tra
việc giá trị có thuộc enum hay không — **không có** đồ thị chuyển
trạng thái nào khác được ép trong mã (ví dụ một PATCH trực tiếp
`PLANNED → COMPLETED` không bị chặn bởi mã nguồn). Coi bất kỳ quy tắc
chuyển trạng thái chặt hơn nào là chưa xác nhận (xem khoảng trống ở
§21) trừ khi kiểm thử chứng minh điều ngược lại.

### 5.4 Bản ghi Trung tâm ngoại lệ (`exception_records`)

```
   phát hiện fingerprint mới (chưa có bản ghi active nào) → [OPEN]
                                │
              ┌─────────────────┼─────────────────┐
         acknowledge()      resolve()          ignore()
        (xác nhận đã biết)  (xử lý xong)       (bỏ qua)
              │                 │                  │
              ▼                 ▼                  ▼
       [ACKNOWLEDGED]      [RESOLVED]        [MANUAL_IGNORED]
              │
     ┌────────┴────────┐
  resolve()          ignore()
     │                  │
     ▼                  ▼
 [RESOLVED]      [MANUAL_IGNORED]
```

Chỉ `OPEN`/`ACKNOWLEDGED` là "active". `[AUTO_IGNORED]` là trạng thái
kết thúc do hệ thống tự đặt (điều kiện kích hoạt chưa được ghi chép
đầy đủ — xem khoảng trống §21). Mọi chuyển trạng thái yêu cầu caller
gửi kèm `row_version` hiện tại của bản ghi (`expected_version`) — một
version cũ/không khớp sẽ bị từ chối, không bao giờ được áp dụng âm
thầm.

### 5.5 Session Exception (hệ cũ, `session_exception_reviews`)

`NEW → IN_PROGRESS → RESOLVED`, hoặc `→ IGNORED` từ `NEW` hoặc
`IN_PROGRESS` (enum 4 giá trị đơn giản qua CHECK constraint; không xác
nhận có thứ tự ép buộc nào khác ngoài bản thân constraint).

---

## 6. Vòng đời Session — chi tiết đầy đủ

### 6.1 Start (Bắt đầu)

`POST /work-sessions/start` (web) hoặc sự kiện quét `OP` của Kiosk v2
(§7). Đầu vào: `employee_id`, `operation_id`, `station_id` (tùy
chọn), `device_uuid` (tùy chọn), `request_id` (bắt buộc, khóa
idempotency), `occurred_at` (tùy chọn, timestamp offline đáng tin
cậy).

Điều kiện tiên quyết được kiểm tra, theo thứ tự:
1. Nhân viên tồn tại và `active = TRUE` (nếu không → `RepositoryError`, "employee inactive or missing").
2. PO của Operation mục tiêu đang `IN_PROGRESS` (nếu không → `409`, "PO {code} chưa Start hoặc đang tạm dừng").
3. Nếu Operation bật `input_flow_enabled`: Operation nguồn phía trên
   phải **đã có ít nhất một session từng được start** — không nhất
   thiết phải đã finish (nếu không → `409`, "OP nguồn {code} chưa bắt
   đầu session. Phải start session OP nguồn trước khi start {code}.").
4. Nếu tồn tại một predecessor thuần thời gian/thứ tự (và không đồng
   thời là input source): Operation predecessor chỉ cần tồn tại (được
   kiểm tra, nhưng việc hoàn thành không bắt buộc bởi riêng điều kiện
   này).
5. Kiểm tra sẵn sàng điều phối (dispatch readiness, dựa trên WIP) —
   nếu không thể thao tác được, `409` nêu rõ lý do và số lượng WIP
   hiện tại.
6. Nhân viên **không được có session `OPEN` nào khác** (unique index
   ép ở DB) — nếu không → `409`, "employee already has an open
   session."
7. Không có khoảng thời gian trùng (overlap) với bất kỳ session nào
   khác của cùng nhân viên.

Khi thành công: tạo dòng `work_sessions` mới, `status=OPEN`. Trạng
thái Operation tính lại theo §5.2. Một dòng audit (`SESSION_STARTED`)
và một domain event được ghi trong cùng transaction.

Gọi lại với đúng `request_id` trả về response **gốc** không đổi
(`idempotent_replay: true`), không bao giờ tạo session thứ hai.

### 6.2 Finish (Kết thúc)

`POST /work-sessions/<id>/finish`. Đầu vào: `request_id` (bắt buộc),
`good_qty`, `defect_qty`, `rework_qty` (tất cả tùy chọn, mặc định 0),
`note` (tùy chọn), `occurred_at` (tùy chọn).

Kiểm tra hợp lệ:
- `good_qty`, `defect_qty`, `rework_qty` được clamp về ≥ 0 (giá trị
  âm được âm thầm làm tròn về 0, không bao giờ bị từ chối như một
  lỗi).
- `rework_qty > defect_qty` → `ValueError` ("rework_qty cannot exceed
  defect_qty").
- Session phải đang `OPEN` (nếu không → `409`, "session already
  closed").
- Kiểm tra sẵn có vật tư/dòng vật tư (input-flow) — xem công thức §8;
  vi phạm → `409` nêu rõ số lượng chính xác còn lại.
- Không có khoảng thời gian trùng cho cùng nhân viên (kiểm tra giống
  start).

Khi thành công: `status → CLOSED`, `quantity_confirmed → TRUE`,
`close_reason` giữ nguyên `''`, `closed_by_system` giữ nguyên
`FALSE`. Một hoặc nhiều dòng `quantity_movements` được ghi
(`GOOD`/`DEFECT`/`REPAIRABLE`). Trạng thái Operation tính lại. Dòng
audit `SESSION_FINISHED` + domain event(s) được ghi trong cùng
transaction.

Một finish với `good=0, defect=0` sau khi session mở > 4 giờ **không
phải là lỗi** — được cho phép, và được Trung tâm ngoại lệ gắn cờ riêng
(`ZERO_QUANTITY_LONG`, §9.1).

### 6.3 Finish hàng loạt (batch)

`POST /session/group/finish` — một mảng cặp `(session_id, data)`.
**Batch atomic thật sự**: một transaction DB dùng chung cho cả mảng —
phần tử đầu tiên thất bại sẽ rollback toàn bộ mảng, không bao giờ commit
một phần (một số session đóng, số khác thì không).

### 6.4 Auto-close (tự động đóng)

Chạy theo job đã lên lịch (`shift_session_reconciliation`), chỉ áp
dụng cho session còn `OPEN` quá giờ kết thúc ca + thời gian ân hạn
(grace period) cấu hình được (mặc định: xem §11 ma trận môi trường để
biết chính xác các biến môi trường).

- Mặc định an toàn khi rollout: `MESFLOW_SHIFT_AUTO_CLOSE_ENABLED=0`,
  `MESFLOW_SHIFT_AUTO_CLOSE_DRY_RUN=1` — một deploy mới cài đặt cron
  nhưng **chưa thực sự** đóng session thật cho tới khi cả hai được bật
  tường minh.
- Giữ nguyên `good_qty`/`defect_qty`/`rework_qty` mà session đã có —
  không bao giờ tự bịa ra một con số.
- Đặt `close_reason='AUTO_SHIFT_END'`, `closed_by_system=TRUE`,
  `shift_boundary_used_at`, `quantity_confirmed=FALSE`.
- Bắn domain event `SESSION_AUTO_CLOSED` (loại event **khác** với
  `SESSION_FINISHED` — không bao giờ ngụy trang thành finish thủ
  công).
- Idempotent + an toàn với đồng thời: một advisory lock theo từng
  session tuần tự hóa các lần chạy đồng thời; nếu session không còn
  `OPEN` vào thời điểm lấy được lock (đã được finish thủ công, hoặc đã
  bị auto-close bởi một lần chạy đồng thời nhanh hơn), lệnh gọi là
  no-op đã được ghi chép, không phải lỗi.
- Áp dụng cùng kiểm tra overlap và sổ cái input-flow như finish thủ
  công.

### 6.5 Correction (sửa số lượng bởi supervisor/admin)

`POST /supervisor/sessions/<id>/adjust`. Role: admin, manager,
supervisor. Yêu cầu `reason` không rỗng (nếu không → `ValueError`,
"reason required"). Hoạt động trên cả session `OPEN` lẫn `CLOSED`.
Luôn đặt `quantity_confirmed = TRUE` bất kể giá trị trước đó — một
sửa đổi của con người **chính là** sự xác nhận. Ghi một dòng audit
`operation_adjustments` (cũ/mới cho good/defect/rework) và một domain
event `VALUE_CHANGED`. Cùng quy tắc `rework ≤ defect` như finish.

### 6.6 Sửa toàn bộ (full edit)

`PATCH /supervisor/sessions/<id>`. Role: admin, manager, supervisor.
Hỗ trợ optimistic concurrency: caller có thể gửi kèm
`expected_updated_at` — một giá trị cũ (ai đó đã sửa trước) sẽ bị từ
chối, không bao giờ bị ghi đè âm thầm.

### 6.7 Chuyển Operation ("giao nhầm Operation")

`POST /supervisor/sessions/<id>/transfer-operation`. Role: admin,
manager, supervisor. Gán lại `operation_id` của một session. Được ghi
audit với Operation trước/sau. Cả tiến độ/trạng thái của Operation cũ
và mới đều được tính lại (§5.2).

### 6.8 Loại trừ / khôi phục ("Loại khỏi báo cáo")

`POST /supervisor/sessions/<id>/exclude` và `.../restore`. Role:
admin, manager, supervisor. Cả hai đều yêu cầu `reason` không rỗng.
Exclude bị từ chối nếu đã bị loại trừ (`409`, "Session đã được loại
khỏi báo cáo"); restore bị từ chối nếu hiện không bị loại trừ (`409`,
"Session hiện không bị loại khỏi báo cáo"). Cả hai không bao giờ xóa
dòng hay đổi `status`. Mỗi hành động ghi domain event riêng
(`SESSION_EXCLUDED` / `SESSION_RESTORED`).

---

## 7. Luồng Kiosk — đầu-cuối, mọi nhánh

### 7.1 Kiosk v1 (chạy trên trình duyệt, `/kiosk`, `/api/kiosk-web/*`)

**Kiosk web là bề mặt vận hành CÔNG KHAI, không yêu cầu đăng nhập tài khoản
web; nhân viên được nhận diện bằng thẻ/QR.** Máy đặt ngoài xưởng mở thẳng
`/kiosk`, chưa từng đăng nhập, không có cookie phiên, và phải chạy được cả
khi tải lại trang cũng như sau khi cookie hết hạn. Tuyệt đối không được
chuyển hướng về `/login`, không hiện modal hay guard đòi đăng nhập.

Phía máy chủ, ranh giới này là MỘT decorator duy nhất, có tên rõ ràng:
`kiosk_public` trong `app/mesflow/web/auth.py` — cố ý dùng một dấu hiệu tra
cứu được bằng `grep` thay vì rải rác các route "quên" decorator, để tập
endpoint ẩn danh truy cập được luôn kiểm tra được trong một lần nhìn.

Bề mặt công khai gồm đúng những endpoint sau:

| Endpoint | Vì sao công khai |
|---|---|
| `GET /kiosk` | Chính màn hình thao tác |
| `GET /kiosk/employee-productivity` | Màn hình TV treo tường; không ai đăng nhập trên một cái TV |
| `GET /api/kiosk-web/health` | Thăm dò sống/chết |
| `POST /api/kiosk-web/heartbeat` | Báo sống + phát hiện bản deploy mới |
| `POST /api/kiosk-web/scan` | Nhận diện thẻ nhân viên / Operation |
| `POST /api/kiosk-web/start` | Mở work session |
| `POST /api/kiosk-web/finish/<id>` | Kết thúc session + nhập sản lượng |

Những thứ **không** được mở, và lý do:

* `GET /api/kiosk-web/demo-data` vẫn chỉ dành cho tài khoản đã đăng nhập. Nó
  trả về toàn bộ danh sách nhân viên *kèm mọi giá trị QR của thẻ* — mà QR thẻ
  chính là thông tin xác thực; công khai nó tương đương công khai chìa khóa
  của tất cả mọi người. Máy quét thật không bao giờ gọi endpoint này (máy quét
  gõ thẳng vào ô nhập); chỉ bảng mô phỏng trên màn hình dùng tới, và đó là
  công cụ của quản trị viên.
* Mọi API Quản trị / Dashboard / Lệnh sản xuất / Quản lý session / Ngoại lệ /
  Template / Quản lý kiosk giữ nguyên decorator của chúng. API bảng điều hành
  (`/api/kiosk-board*`) vẫn yêu cầu đăng nhập: màn hình đó là một trang *bên
  trong* SPA `/app` đã xác thực (`dashboard.view`), không phải URL công khai —
  xem REQ-KIOSK-010.

Header `X-Kiosk-Token` vẫn là danh tính thiết bị **tùy chọn**. Máy nào có gửi
token thì token đó phải hợp lệ và còn hiệu lực: token đã thu hồi bị từ chối
(403) chứ không âm thầm hạ xuống mức ẩn danh — nhờ vậy thao tác vô hiệu hóa
một kiosk trong Quản lý Kiosk vẫn cắt được đúng máy đó.

Không có CSRF token nào ở đây: các route này không đọc bất kỳ thông tin xác
thực ngầm nào, nên không có gì để một request từ site khác mượn. Cơ chế chống
gửi trùng không đổi và độc lập với xác thực — đó là khóa idempotency
`request_id` do repository bảo đảm (xem REQ-SESS-001/002), các business guard
và nhật ký kiểm toán cũng vậy.

| Bước | Endpoint | Đầu vào | Thành công | Thất bại |
|---|---|---|---|---|
| 1. Quét | `POST /api/kiosk-web/scan` | `{qr}` | Xác định được nhân viên hoặc operation theo QR | `qr` rỗng → `400 QR_REQUIRED`, `error_code: SCN-001`, thông báo "Chưa nhận được mã quét", gợi ý `action` "Kiểm tra nguồn và dây máy quét, rồi quét lại." |
| 2. Start | `POST /api/kiosk-web/start` | đã xác định nhân viên+operation | Cùng quy tắc §6.1 | Cùng lỗi §6.1 |
| 3. Finish | `POST /api/kiosk-web/finish/<session_id>` | số lượng | Cùng quy tắc §6.2 | Cùng lỗi §6.2 |

**Vòng đời màn hình (giao diện trình duyệt,
`app/mesflow/web/static/kiosk.js`).** Trạm đứng một mình giữa hai lượt
thợ, nên không màn hình nào được giữ vô hạn sau khi đã ghi nhận xong:

| Quy tắc | Hành vi |
|---|---|
| Tự trả về màn chờ sau khi thành công | Finish **thành công** giữ màn kết quả **15 giây** (`FINISHED_RESET_MS`), sau đó xoá sạch context nhân viên/phiên/sản lượng/hàng sửa được/xác nhận và trở về "chờ quét thẻ nhân viên". Vô điều kiện — bảng mô phỏng đang mở cũng không chặn được. |
| Lượt mới thắng | Mọi chuyển màn bắt đầu trong 15 giây đó (quét thẻ mới, Hủy/Quét lại) huỷ timer đang chờ, nên timer của lượt trước không bao giờ reset lượt mới. |
| Thất bại thì không xoá gì | Finish chưa nhận được phản hồi thành công từ backend giữ nguyên sản lượng đã nhập trên `#screen-finish-confirm` sau nút THỬ LẠI, không hẹn giờ và không xoá gì. Chỉ thành công thật (hoặc lần phát lại idempotent của nó) mới bắt đầu đếm 15 giây. |
| Tải lại trang | Trang luôn khởi động ở màn chờ; không hồi sinh kết quả đã hoàn tất từ bộ nhớ. Tải lại khi một lần submit chưa ngã ngũ thì rơi về đảm bảo idempotency của REQ-SESS-002 (cùng `request_id`/xử lý phiên đã kết thúc). |

Ghi chú parity: projection thiết bị của Kiosk v2 trở về `WAIT_EMPLOYEE`
ngay trong chính lệnh `QUANTITY_SUBMITTED` (§7.2). Cửa sổ 15 giây là bản
tương đương của lần reset đó trên trình duyệt — nó chỉ tồn tại để người
đọc kịp nhìn kết quả; cả hai đầu đều kết thúc ở cùng một trạng thái chờ.

### 7.2 Kiosk v2 (giao thức phần cứng ESP32, `/api/kiosk/v2/*`)

Xác thực theo thiết bị (token riêng từng thiết bị), kiến trúc
event-sourced: mỗi thiết bị có một dòng "projection" phía server riêng,
theo dõi trạng thái UI ngắn hạn của chính nó, hoàn toàn tách biệt với
trạng thái `work_sessions` bền vững phía server.

**Định dạng QR trên dây (wire format)**: `WF|EMP|<key>` hoặc
`WF|OP|<key>`. Bất kỳ định dạng nào khác sẽ không parse được
(`kind=None`) và bị từ chối.

**Các trạng thái thiết bị**: `WAIT_EMPLOYEE` (chờ nhân viên),
`WAIT_OPERATION` (chờ operation), `QUANTITY_INPUT` (nhập số lượng),
`SESSION_ACTIVE` (chỉ còn tiếp cận được qua đường cũ, không thuộc
luồng bình thường), `DEVICE_DISABLED` (thiết bị bị vô hiệu),
`MAINTENANCE` (bảo trì).

**Bảng chuyển trạng thái đầy đủ**:

| Trạng thái hiện tại | Sự kiện | Kết quả | Ghi chú |
|---|---|---|---|
| `WAIT_EMPLOYEE` | `SCAN` (kind=EMP), nhân viên không có session mở | → `WAIT_OPERATION` | Danh tính + tên nhân viên được lưu vào projection |
| `WAIT_EMPLOYEE` | `SCAN` (kind=EMP), nhân viên **đã có** session mở | → `QUANTITY_INPUT` | Trực tiếp — thiết bị vào thẳng màn nhập số lượng cho session đã mở, không qua màn xác nhận trung gian |
| `WAIT_EMPLOYEE` | `SCAN` (kind=OP) | bị từ chối | `STATE_INVALID_TRANSITION`, "Cần quét thẻ nhân viên" |
| `WAIT_EMPLOYEE`/`WAIT_OPERATION`/bất kỳ | `SCAN`, QR không parse được (kind=None) | bị từ chối | `STATE_INVALID_TRANSITION`, "Không thể quét mã ở trạng thái này" |
| `WAIT_OPERATION` | `SCAN` (kind=OP), PO của Operation đó đang `IN_PROGRESS` | → `WAIT_EMPLOYEE` | Một Work Session thật được tạo phía server (áp dụng đầy đủ quy tắc §6.1); **thiết bị** ngay lập tức reset về `WAIT_EMPLOYEE` để công nhân tiếp theo dùng được ngay — bản thân session vẫn `OPEN` phía server bất kể trạng thái thiết bị |
| `WAIT_OPERATION` | `SCAN` (kind=OP), PO **chưa** `IN_PROGRESS` | bị từ chối | `OPERATION_NOT_WORKABLE`, nêu tên mã PO |
| `WAIT_OPERATION` | `SCAN` (kind=EMP) | bị từ chối | `STATE_INVALID_TRANSITION`, "Cần quét mã công đoạn" |
| bất kỳ | `FINISH_REQUESTED` | → luồng nhập số lượng | |
| bất kỳ | `QUANTITY_SUBMITTED` | session finish (theo quy tắc §6.2) | |
| bất kỳ | `CANCEL_REQUESTED` | reset về `WAIT_EMPLOYEE` | |
| `DEVICE_DISABLED` / `MAINTENANCE` | **bất kỳ** sự kiện nào | bị từ chối | `DEVICE_NOT_ALLOWED`, "Thiết bị chưa được phép" — chặn cứng bất kể loại sự kiện |

**Idempotency**: mỗi sự kiện được khóa theo `(device_id, event_id)` —
một sự kiện bị gọi lại/trùng lặp (ví dụ thiết bị offline replay một
sự kiện đang xếp hàng) sẽ không bị áp dụng hai lần.

**Hành vi offline**: một thiết bị có `time_quality='synced'` có thể
gửi `occurred_at` đáng tin cậy; server chỉ chấp nhận nếu nó không tạo
ra một session bất khả thi (ví dụ `ended_at` đáng tin cậy tại hoặc
trước `started_at` sẽ được server tự động chuyển về dùng giờ server
thay vì ghi một session có thời lượng âm).

---

## 8. Công thức năng suất/KPI — toán học chính xác

**Phạm vi báo cáo**: `GET /reports/employee-productivity` và chi tiết
của nó (`/{employee_id}`) cùng wallboard Kiosk công khai
(`/api/wallboard/employee-productivity`) đều đọc **cùng một** truy
vấn nền — chúng không bao giờ được phép lệch nhau.

**Bộ lọc dân số (population filter)**: `work_sessions.status = 'CLOSED' AND ended_at IS NOT NULL AND excluded_from_reports = FALSE`.
**Không bao giờ** bao gồm session `OPEN` hay bất kỳ trạng thái
"đang làm real-time" nào — đã xác nhận: response không bao giờ chứa
số lượng session đang chạy hay field "đang làm việc" nào.

**Bộ lọc ngày**: theo `ended_at` (ngày nghiệp vụ, theo timezone của
site — mặc định `Asia/Ho_Chi_Minh`), **không phải** `started_at`. Một
session bắt đầu một ngày dương lịch và kết thúc ngày hôm sau được tính
vào ngày nó **kết thúc**.

**Phần trăm hoàn thành theo từng session**:
```
expected_seconds (giây kỳ vọng) = operations.standard_seconds_per_unit × (good_qty + defect_qty)
actual_seconds (giây thực tế)   = EXTRACT(EPOCH FROM (ended_at − started_at))
completion_percent (% hoàn thành) = expected_seconds / actual_seconds × 100
```
- Nếu `standard_seconds_per_unit = 0` (chưa cấu hình) hoặc
  `actual_seconds = 0`: `completion_percent = NULL` — **không bao
  giờ** là `0`. UI hiển thị đây là "Không đủ dữ liệu", không phải điểm
  0%.
- **Không có trần trên (no upper clamp)** — một session hoàn thành
  nhanh hơn thời gian chuẩn có thể hợp lệ hiển thị > 100% (ví dụ
  120%), và giá trị này được tính nguyên vẹn vào mọi số trung bình
  phía sau.

**productivity_percent theo từng nhân viên** (hiển thị làm điểm số của
dòng họ): `AVG(completion_percent)` trên các session của chính nhân
viên đó trong khoảng thời gian, chỉ tính những session có
`completion_percent IS NOT NULL` (các session có completion `NULL`
được đếm riêng vào `completed_invalid_sessions`, không được đưa vào
trung bình, không bị coi là 0).

**Trung bình tổng hợp toàn bộ nhân viên** (`avg_employee_productivity_percent`):
là trung bình **của từng productivity_percent đã tính sẵn của mỗi
nhân viên** — nghĩa là mỗi nhân viên được tính ngang nhau bất kể họ có
bao nhiêu session. Đây **không phải** là trung bình toàn cục có trọng
số theo số session.

**Nhân viên không có session hợp lệ nào trong khoảng thời gian**:
**không xuất hiện** trong báo cáo — không bao giờ hiển thị như một
dòng `0%`. Một nhân viên mà toàn bộ session trong khoảng thời gian đều
đang `OPEN` cũng hoàn toàn vô hình với báo cáo này (bộ lọc dân số loại
`OPEN` ngay từ đầu).

**Tổng cộng của summary**: `total_good_qty` và `total_defect_qty` là
tổng cộng thuần túy của `good_qty`/`defect_qty` trên toàn bộ dòng nhân
viên đã tính cho báo cáo (đã sửa 2026-09-04 — trước đó 2 field này
luôn là `0` do một lỗi thật đã được ship; nay đã đúng).

**Riêng cho Wallboard**: hỗ trợ khoảng ngày cố định hoặc
tháng-đến-hiện-tại động, lọc theo phòng ban, sắp xếp/số dòng mỗi
trang/chu kỳ lật trang tự động cấu hình được; một lệnh gọi kiểu
"Xem trước" (Preview) không bao giờ được phép làm thay đổi cấu hình
wallboard đã publish; trả về **toàn bộ** danh sách đã lọc (client tự
phân trang, không phải server phân trang).

---

## 9. Quy tắc ngoại lệ (Exception)

### 9.1 Trung tâm ngoại lệ — 7 điều kiện phát hiện

Mỗi dòng dưới đây được đánh giá liên tục (khi reconcile), và **loại
trừ** mọi session có `excluded_from_reports = TRUE` khỏi việc kích
hoạt (đã sửa 2026-08-28 — việc loại trừ này ban đầu chưa áp dụng và
gây nhiễu false-positive cho các session mà một supervisor đã chủ
động bỏ qua từ trước).

| exception_type | Mức độ (severity) | Điều kiện kích hoạt | Hành động khuyến nghị (hiển thị cho người dùng) |
|---|---|---|---|
| `LONG_OPEN_SESSION` | HIGH | Session `status='OPEN'` và `started_at` cách đây hơn 12 giờ | "Kiểm tra Session và xác nhận trạng thái." |
| `ZERO_QUANTITY_LONG` | MEDIUM | Session `status='CLOSED'`, thời lượng > 4 giờ, và `good_qty + defect_qty = 0` | "Đối chiếu sản lượng và xác nhận hoặc sửa Session." |
| `MISSING_STATION` | LOW | `station_id IS NULL` và `device_uuid = ''` | "Xác nhận nguồn thao tác của Session." |
| `INVALID_DURATION` | CRITICAL | `ended_at IS NOT NULL AND ended_at < started_at` | "Mở Session, kiểm tra bằng chứng và sửa qua quy trình hiện có." |
| `OPERATION_COMPLETED_SESSION_OPEN` | HIGH | Session `status='OPEN'` trong khi Operation của nó `status='COMPLETED'` | "Kiểm tra Session trước khi xác nhận trạng thái Operation." |
| `EMPLOYEE_SESSION_CONFLICT` | CRITICAL | Hai session của cùng nhân viên có khoảng thời gian trùng nhau | "Kiểm tra cả hai Session và bằng chứng kiosk." |
| `SESSION_PAST_SHIFT_END` | MEDIUM | Session `status='OPEN'`, `started_at` của nó rơi vào một ca mà giờ kết thúc + thời gian ân hạn đã qua, và ranh giới ca có áp dụng (một session bắt đầu vào khoảng trống không có ca nào active sẽ bị bỏ qua ở đây — vẫn được `LONG_OPEN_SESSION` bao phủ nếu chạy quá 12h) | "Kết thúc Session thủ công, hoặc chờ hệ thống tự động đóng ca." |

`fingerprint` của mỗi bản ghi được sinh ra = `"<exception_type>:SESSION:<session_id>"`.

### 9.2 Session Exceptions hệ cũ (`session_exception_reviews`)

Được tạo riêng cho màn hình Quản lý Session cũ hơn. Áp dụng cùng bộ
lọc dân số (`excluded_from_reports=FALSE`). Vòng đời: §5.5. Mã/
fingerprint theo phạm vi session, không phải cùng giá trị với danh
sách `exception_type` ở §9.1 (không được nhầm lẫn mã của hai hệ
thống).

---

## 10. Schema và kiểm tra hợp lệ import/export

Import/export file Excel cho Template và Operation
(`GET /export.xlsx`, `POST /import`, `export-workbook`/`import` theo
từng template). Role: admin + manager (export-workbook viewer cũng đọc
được).

**Yêu cầu dòng Operation** (theo dòng, "Sheet Operations"):
- Mỗi dòng cần có hoặc `operation_id`, **hoặc** đầy đủ ngữ cảnh (mã PO
  + Part + tên Operation) — thiếu 1 trong 2 → lỗi theo số dòng:
  `"Dòng {N}: thiếu ..."` nêu rõ chính xác field nào.
- `done_qty`, `defect_qty`, `status` bị **từ chối thẳng** nếu xuất
  hiện với giá trị sẽ làm thay đổi chúng — đây là dữ liệu do production
  tự tính, không bao giờ import được:
  `"Dòng {N}: done, defect và status là dữ liệu production tự tính; hãy sửa Session nguồn rồi reconcile."`
- Trùng `operation_id` trong cùng 1 file → bị từ chối:
  `"Dòng {N}: trùng operation_id {code}."`
- Nếu `planned_quantity` của PO mục tiêu đã khác với giá trị trong
  file → bị từ chối hoàn toàn (không âm thầm ghi đè):
  `"PO {code} có số lượng kế hoạch {current}, nhưng file có {file_value}"`.
- Di chuyển một Operation sang PO/Part khác qua Excel bị từ chối một
  khi Operation đó đã có bất kỳ dòng sổ cái tiêu thụ vật tư nào:
  `"Operation {code} đã có Ledger nên không thể chuyển PO/Part bằng Excel."`

**Import cả workbook template** (sheet `Parts` + `Operations`):
- Sheet `Parts` không được rỗng (`"Sheet Parts chưa có dữ liệu."`);
  mỗi dòng Part cần cả mã và tên.
- Tham chiếu Part của mỗi dòng Operation phải tồn tại trong sheet
  `Parts` — kiểm tra tham chiếu chéo giữa các sheet, không phải kiểm
  tra độc lập từng sheet (`"Operations dòng {N}: Part {code} không tồn
  tại."`).
- Mỗi dòng Operation cần có tên (`"Operations dòng {N}: thiếu tên
  Operation."`).

**Thay thế cây Template** (`PUT /templates/<id>/tree`): bị từ chối
một khi các Operation đã khởi tạo (instantiate) của template đó đã có
bất kỳ Session hoặc dòng sổ cái tiêu thụ vật tư nào — phải dùng Merge
thay thế, hoặc tạo PO mới.

---

## 11. Danh mục lỗi / hành vi lỗi chuẩn

### 11.1 Ánh xạ trạng thái HTTP chuẩn → ý nghĩa (áp dụng toàn hệ thống)

| Status | Ý nghĩa | Cấu trúc body |
|---|---|---|
| 200 | Thành công | `{"ok": true, ...}` |
| 400 | Yêu cầu sai / lỗi kiểm tra hợp lệ | `{"ok": false, "error": "<CODE>", "message": "<thông báo tiếng Việt>"}` |
| 401 | Không có session / session hết hạn | `{"ok": false, "error": "AUTH_REQUIRED"}` hoặc `{"error": "SESSION_EXPIRED", "reason": "idle"|"absolute"}` |
| 403 | Đã xác thực nhưng không có quyền | `{"ok": false, "error": "FORBIDDEN", "permission": "<code>", "message": "..."}` |
| 404 | Không tìm thấy entity/route | `{"ok": false, "error": "NOT_FOUND", "message": "Đường dẫn không tồn tại."}` |
| 409 | Xung đột / bị từ chối theo quy tắc nghiệp vụ (ví dụ đã đóng, trùng lịch, thiếu vật tư đầu vào) | `{"ok": false, "error": "CONFLICT"}` hoặc mã lỗi cụ thể, `message` nêu rõ lý do chính xác |
| 500 | Lỗi server không mong đợi | Body lỗi tổng quát; được ghi vào Action/Error log, không bao giờ lộ stack trace thô cho client |

### 11.2 Các mã lỗi cụ thể đã biết

| Mã | Ở đâu | Ý nghĩa |
|---|---|---|
| `AUTO_LOGIN_DISABLED_PRODUCTION` | `/api/auth/test-auto-login` | Gọi khi `MESFLOW_ENV=production` mà không có override tường minh — xem §11.4 |
| `AUTO_LOGIN_DISABLED` | như trên | Feature flag tự nó đang tắt |
| `AUTO_LOGIN_INVALID_PERSONA` | như trên | `persona` không thuộc 5 giá trị cho phép |
| `AUTO_LOGIN_USER_NOT_FOUND` | như trên | Username đã cấu hình/theo persona không có tài khoản active |
| `INVALID_CREDENTIALS` | `/api/auth/login` | Sai username hoặc password, hoặc tài khoản không active — cùng một thông báo cho cả 3 trường hợp (không bao giờ tiết lộ là trường hợp nào) |
| `QR_REQUIRED` (`error_code: SCN-001`) | Quét Kiosk v1 | Payload QR rỗng |
| `STATE_INVALID_TRANSITION` | Kiosk v2 | Sự kiện không khớp trạng thái hiện tại của thiết bị — xem bảng §7.2 |
| `OPERATION_NOT_WORKABLE` | Kiosk v2 | PO của Operation mục tiêu không phải `IN_PROGRESS` |
| `EMPLOYEE_NOT_FOUND` / `OPERATION_NOT_FOUND` | Kiosk v2 | QR parse được nhưng không có bản ghi khớp |
| `DEVICE_NOT_ALLOWED` | Kiosk v2 | Thiết bị bị vô hiệu/đang bảo trì, hoặc không được ủy quyền |
| `SESSION_NOT_OPEN` | Kiosk v2 | Kỳ vọng một session đang mở, nhưng không có/đã đóng |

---

## 12. Ma trận môi trường

| | DEV (sandbox nội bộ) | DEMO | PRODTEST | Production thật |
|---|---|---|---|---|
| `MESFLOW_ENV` | `local` hoặc `test` | `production` | `production` | chưa xác nhận |
| Autologin bật được chỉ với `MESFLOW_TEST_AUTO_LOGIN=1`? | **Có** | Không — cần override bên dưới | Không — cần override bên dưới | Không bao giờ được bật |
| Flag bổ sung cần thiết | không | `MESFLOW_TEST_AUTO_LOGIN_ALLOW_PRODUCTION=1` | tương tự | — |
| Cơ chế seed dữ liệu | `python -m mesflow.tutorial_data seed` | như trên (namespace theo tiền tố, idempotent) | như trên | — |
| URL điển hình | `http://127.0.0.1:18280` (sandbox QA cách ly) | `http://127.0.0.1:8081` | `https://mesflow.net` / `127.0.0.1:8299` | chưa xác nhận tại thời điểm viết |
| Video hướng dẫn có mount volume bền vững? | có | không (nằm trên layer ephemeral của container — mất khi container bị recreate trừ khi đã sao lưu trước) | có (đã sửa 2026-09-04 — trước đó thiếu mount hoàn toàn) | chưa xác nhận |

**Sự thật quan trọng, không hiển nhiên**: `MESFLOW_ENV=production`
**không** có nghĩa là "đây là hệ thống nghiệp vụ thật đang chạy live"
— đây là giá trị compose mặc định cho mọi tầng dùng chung (bao gồm cả
DEMO và PRODTEST), thực chất hoạt động như một công tắc "chạy ở chế độ
cookie bảo mật/hardened" hơn là một tín hiệu định danh máy chủ. Không
bao giờ suy luận "đây là production thật" chỉ từ `MESFLOW_ENV`.

### 12.1 Autologin (`MESFLOW_TEST_AUTO_LOGIN`) — đặc tả đầy đủ

- Mặc định **tắt** ở mọi nơi.
- Bị từ chối cứng bất cứ khi nào `MESFLOW_ENV=production` trừ khi
  `MESFLOW_TEST_AUTO_LOGIN_ALLOW_PRODUCTION=1` **cũng** được set tường
  minh (một cờ opt-in độc lập thứ hai — không bao giờ chỉ thỏa mãn bởi
  cờ đầu tiên). App ghi cảnh báo bảo mật lúc khởi động và ở mỗi lần
  thử bị từ chối.
- Khi bật: `POST /api/auth/test-auto-login` khởi tạo một session thật
  (cùng lệnh gọi phía server mà đăng nhập bằng mật khẩu dùng) cho một
  tài khoản cấu hình phía server (`MESFLOW_TEST_AUTO_LOGIN_USERNAME`,
  mặc định `admin`), hoặc một `persona` tường minh — xem §12.2.
- `GET /login?noauto=1` luôn render form mật khẩu thật và không bao
  giờ tự kích hoạt, bất kể giá trị flag — nút đăng xuất của chính app
  đã tự thêm tham số này để tránh vòng lặp đăng xuất→autologin.
- Coverage đăng nhập bằng mật khẩu thật luôn được giữ như một nhóm test
  riêng biệt, và không bao giờ được coi là đã được thay thế bởi
  coverage của autologin.

### 12.2 Chuyển nhanh persona (tiện ích kiểm thử RBAC)

`POST /api/auth/test-auto-login` với body/query `persona=<role>` —
các giá trị cho phép **chính xác là**: `admin`, `manager`,
`supervisor`, `operator`, `viewer` (không bao giờ có `super_admin`,
cố tình loại khỏi chuyển nhanh). Được ánh xạ tới tài khoản có
**username đúng bằng** tên persona (mọi môi trường triển khai thật đều
seed một tài khoản chuẩn cho mỗi role, đặt tên theo chính role đó —
quy ước này được phụ thuộc vào, không phải ngẫu nhiên). Cùng cơ chế
bảo vệ như §12.1 — không bao giờ dùng được ở production thật. Giá trị
không nhận diện được → `400 AUTO_LOGIN_INVALID_PERSONA`, body kèm danh
sách cho phép; không có session nào được tạo.

---

## 13. Persona dữ liệu test QC và bộ dữ liệu mẫu

Dùng đúng các giá trị dưới đây khi một testcase cần dữ liệu cụ thể mà
không có chỗ nào khác nêu ra — điều này loại bỏ nhu cầu tự bịa hoặc
phải hỏi lại.

### 13.1 Persona đăng nhập chuẩn (qua chuyển persona autologin, §12.2)

| Persona | Username | Role | Dùng cho |
|---|---|---|---|
| Admin | `admin` | admin | Baseline toàn quyền; mọi REQ nói "admin" |
| Manager | `manager` | manager | Kiểm thử cấu hình nghiệp vụ phạm vi rộng nhất |
| Supervisor | `supervisor` | supervisor | Kiểm thử vận hành sàn xưởng (session, ngoại lệ, kiosk) |
| Operator | `operator` | operator | Kiểm thử ranh giới chỉ-xem-trong-app-quản-trị |
| Viewer | `viewer` | viewer | Kiểm thử ranh giới chỉ đọc |

Phương án dự phòng đăng nhập bằng mật khẩu (khi autologin tắt hoặc cần
test đăng nhập thật): `MESFLOW_ADMIN_USERNAME`/`MESFLOW_ADMIN_PASSWORD`
từ cấu hình riêng của môi trường đích — không bao giờ hardcode mật
khẩu vào một testcase; tham chiếu nó như một secret của môi trường.

### 13.2 Bộ dữ liệu mẫu Production Order

```
Template: TPL-DEMO-01 "Khung kim loại", version 1.0
  Part P-DEMO-01 "Khung chính"
    Operation OP-DEMO-01-CUT   "Cắt phôi"     standard_seconds_per_unit=60
    Operation OP-DEMO-01-BEND  "Uốn"          standard_seconds_per_unit=90, predecessor=OP-DEMO-01-CUT
    Operation OP-DEMO-01-WELD  "Hàn"          standard_seconds_per_unit=120, predecessor=OP-DEMO-01-BEND,
                                                input_flow_enabled=true, input_source=OP-DEMO-01-BEND, input_source_kind=GOOD
    Operation OP-DEMO-01-QC    "Kiểm tra"     standard_seconds_per_unit=30, predecessor=OP-DEMO-01-WELD

PO đã khởi tạo: PO-DEMO-001, product "Khung kim loại", planned_quantity=100, status=PLANNED
```

Dùng `TPL-DEMO-01` → khởi tạo → `PO-DEMO-001` cho mọi journey cần "một
PO"; Start nó (`status → IN_PROGRESS`) trước bất kỳ testcase cấp
session nào.

### 13.3 Nhân viên mẫu (cũng là tài khoản dùng để chuyển persona, §13.1 —
cùng một dòng DB, dùng cho 2 mục đích)

```
EMP-DEMO-01, tên "Nguyễn Văn A", phòng ban "Sản xuất", employment_status "Đang làm" (active=true)
EMP-DEMO-02, tên "Trần Thị B",   phòng ban "QC",       employment_status "Đang làm" (active=true)
EMP-DEMO-03, tên "Lê Văn C",     phòng ban "Sản xuất", employment_status "Đã nghỉ"  (active=false — dùng cho testcase âm REQ-EMP-003 về nhân viên đã nghỉ)
```

### 13.4 Dữ liệu session mẫu bao phủ mọi trường hợp biên của công thức KPI (§8)

| Session | std sec/đơn vị của Operation | good | defect | thời lượng | completion_percent |
|---|---|---|---|---|---|
| A | 60 | 10 | 0 | 20 phút (1200s) | `(60×10)/1200×100 = 50%` |
| B | 60 | 14 | 0 | 20 phút | `(60×14)/1200×100 = 70%` |
| C | 60 | 10 | 0 | 500s | `600/500×100 = 120%` (không clamp — phải hiển thị nguyên vẹn) |
| D | 0 (chưa cấu hình) | 5 | 0 | 10 phút | `NULL` — "Không đủ dữ liệu," không phải 0 |
| E | 60 | 0 | 0 | 5 giờ (>4h) | phép tính vẫn hợp lệ, nhưng **cũng** kích hoạt `ZERO_QUANTITY_LONG` (§9.1) |

Lấy trung bình A+B của một nhân viên trong một ngày → `(50+70)/2 =
60%` — đây là ví dụ mẫu mực để xác minh quy tắc tính trung bình ở §8.

**Định hướng dữ liệu tutorial/demo realistic (bổ sung của bản dịch
này, khớp JOURNEY-009 ở §18)**: khi sinh bộ dữ liệu cho video hướng
dẫn/demo, năng suất trung bình toàn hệ thống nên nằm quanh **~85%**,
với phân bố tự nhiên (không phải một giá trị đồng đều giả tạo) —
nghĩa là phải có cả session dưới 85% lẫn trên 85%, một số ít session
>100% (chính đáng theo công thức, không có trần), không phải toàn bộ
sát đúng 85.0%. Phần lớn thời lượng session nên rơi vào khoảng 4–8
giờ (một ca làm việc điển hình), giờ bắt đầu/kết thúc hợp lý theo ca
thật (không bắt đầu lúc nửa đêm trừ khi đó là ca đêm `cross_midnight`
thật). Khi báo cáo bộ dữ liệu demo, luôn nêu **mean, median, min, max**
thực tế đã sinh ra — không chỉ nêu con số mục tiêu.

### 13.5 Dữ liệu mẫu kích hoạt ngoại lệ (§9.1, mỗi dòng một điều kiện)

- Một session `OPEN`, `started_at` = hiện tại − 13 giờ → `LONG_OPEN_SESSION`.
- Một session `CLOSED`, thời lượng 5 giờ, `good=defect=0` → `ZERO_QUANTITY_LONG`.
- Một session có `station_id=NULL, device_uuid=''` → `MISSING_STATION`.
- Một session có `ended_at` đặt sớm hơn `started_at` 1 phút (chỉ tiếp
  cận được qua thao tác dữ liệu trực tiếp, không phải một đường API
  bình thường — hữu ích để test chính bộ phát hiện) → `INVALID_DURATION`.
- Hai session của cùng `employee_id` có khoảng `[started_at, ended_at)`
  trùng nhau → `EMPLOYEE_SESSION_CONFLICT`.

---

## 14. Tiêu chí chấp nhận phi chức năng (NFR — chỉ những gì kiểm thử được)

Mỗi dòng dưới đây được diễn đạt thành một khẳng định cụ thể, kiểm tra
được — không dùng từ mơ hồ, chưa định lượng kiểu "hợp lý", "nhanh",
"thân thiện người dùng" ở bất kỳ đâu trong tài liệu này; nếu bạn thấy
một từ như vậy, đó là lỗi.

| ID | Tiêu chí |
|---|---|
| NFR-001 | Gọi lại một yêu cầu giống hệt có khóa idempotency (cùng `request_id`) trả về đúng nguyên văn body response gốc kèm `idempotent_replay: true`, và tạo **0** dòng database mới. |
| NFR-002 | Hai lệnh gọi `start()`/`finish()`/`adjust()` đồng thời chạm vào các Operation thuộc **cùng một** Production Order không bao giờ deadlock — lock của dòng PO luôn được lấy trước, theo thứ tự cố định, trước bất kỳ lock nào khác trong cùng lệnh gọi. |
| NFR-003 | Một thay đổi trạng thái (start/finish/adjust/exclude/restore session, start PO, cancel Operation, acknowledge/resolve/ignore ngoại lệ) và dòng audit-log tương ứng của nó luôn được commit trong cùng một database transaction — sau bất kỳ lệnh gọi thành công nào, tồn tại đúng một dòng audit khớp; sau bất kỳ lệnh gọi thất bại/rollback nào, tồn tại 0 dòng. |
| NFR-004 | Cookie session: `HttpOnly` và `SameSite=Lax` trên mọi response, luôn luôn. Cờ `Secure` xuất hiện trên mọi response trừ traffic HTTP trực tiếp tới localhost hoặc mạng nội bộ tin cậy, được loại trừ tường minh phục vụ QA. |
| NFR-005 | Một kiểm tra quyền không thể hoàn tất (dữ liệu RBAC không khả dụng) trả về "từ chối" (`403`), không bao giờ "cho phép." |
| NFR-006 | `GET /api/system/ready` phản hồi trong cửa sổ health-check của chính pipeline deploy (18 lần thử × 10 giây = 180 giây kể từ lúc container khởi động) với `ok: true` trước khi một lần deploy được coi là thành công — đây là hợp đồng (contract) chính xác mà bản thân công cụ deploy kiểm tra. |
| NFR-007 | Một container báo "healthy" ở mức nền tảng (platform) **không** tự nó đủ làm bằng chứng app đang phục vụ đúng — cần một kiểm tra trực tiếp riêng biệt, `GET /api/system/ready` trả về `ok:true` (một trường hợp thật đã quan sát: một container không cấu hình `HEALTHCHECK` nào vẫn báo trạng thái đang chạy). |
| NFR-008 | Không có SLA thời gian tải trang/phản hồi bằng số nào tồn tại trong hệ thống này tại thời điểm viết — không được khẳng định một con số; xem khoảng trống §21. |
| NFR-009 | Coverage test trình duyệt tự động trong codebase này chỉ chạy trên Chromium qua Playwright — không có coverage tự động cho Firefox/Safari; không được giả định đã xác minh tương thích đa trình duyệt. |
| NFR-010 | Viewport desktop chính được hỗ trợ/kiểm thử là chính xác 1366×768; các viewport bổ sung có coverage tự động: 1920×1080 và 390×844 (mobile). Kiểm tra responsive của bất kỳ trang mới nào nên bao phủ tối thiểu 3 viewport này.

---

# PHẦN B — Yêu Cầu Chức Năng

Khóa field cho mỗi khối bên dưới: **Mô-đun**, **Mục đích**, **Đối
tượng thực hiện**, **Điều kiện tiên quyết**, **Đầu vào**, **Kích hoạt
bởi**, **Luồng chính**, **Kết quả mong đợi**, **Chuyển trạng thái**,
**Kiểm tra hợp lệ**, **Lỗi**, **Ranh giới**, **Quyền**, **Đồng thời**,
**Nhật ký kiểm toán**, **Liên quan**, **Độ ưu tiên**, **Khía cạnh kiểm
thử**. Field ghi `N/A` luôn kèm lý do một dòng. Công thức/bảng được
trích dẫn dạng "§N" đều nằm ở Phần A phía trên, trong cùng file này —
không bao giờ ở bên ngoài.

## 15.1 Xác thực & Session (`REQ-AUTH-*`)

### REQ-AUTH-001 — Đăng nhập bằng mật khẩu thật

- **Mô-đun**: Xác thực (Authentication)
- **Mục đích**: Cho phép chủ tài khoản thật thiết lập một session đã xác thực.
- **Đối tượng thực hiện**: bất kỳ tài khoản nào, thuộc 1 trong 6 role (§1.2), `active=true`.
- **Điều kiện tiên quyết**: tồn tại một tài khoản với username/password đã biết và đang active.
- **Đầu vào**: `{username, password}`, cả hai đều là chuỗi không rỗng.
- **Kích hoạt bởi**: `POST /api/auth/login`.
- **Luồng chính**: 1) server tra `users` theo `username`. 2) xác minh `password` với `password_hash`. 3) nếu khớp, tạo session mang `user_id/username/role`. 4) trả về object user kèm `permissions` đã tính (§3.2/§3.3).
- **Kết quả mong đợi**: `200 {"ok":true,"user":{"id","username","role","must_change_password","permissions":[...]}}`; một cookie session được set (`HttpOnly`, `SameSite=Lax`, `Secure` theo NFR-004).
- **Chuyển trạng thái**: không có session → session active (bộ đếm idle/absolute bắt đầu, §3.5).
- **Kiểm tra hợp lệ**: cả 2 field bắt buộc; không có ràng buộc định dạng nào khác ngoài không rỗng.
- **Lỗi**: sai password, username không tồn tại, hoặc tài khoản `active=false` → **giống hệt nhau** `401 {"error":"INVALID_CREDENTIALS"}` cho cả 3 trường hợp (không bao giờ tiết lộ là trường hợp nào).
- **Ranh giới**: password rỗng so với password đúng có độ dài 1 — cả hai đều đi qua cùng đường so sánh hash, không xử lý đặc biệt riêng.
- **Quyền**: N/A — endpoint này không có gate quyền, nó thiết lập danh tính mà các quyền sau này sẽ được kiểm tra dựa trên đó.
- **Đồng thời**: N/A — kiểm tra stateless theo từng request.
- **Nhật ký kiểm toán**: ghi `LOGIN_SUCCESS` hoặc `LOGIN_FAILED` (kèm `reason: invalid_credentials|inactive`) vào audit trail ở mọi lần thử; password gửi lên không bao giờ được log dưới bất kỳ hình thức nào.
- **Liên quan**: BR-901 (xem §16).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary (field rỗng).

### REQ-AUTH-002 — Đăng xuất

- **Mô-đun**: Xác thực
- **Mục đích**: Kết thúc session hiện tại theo yêu cầu.
- **Đối tượng thực hiện**: bất kỳ trạng thái session nào, kể cả không có session.
- **Điều kiện tiên quyết**: không có.
- **Đầu vào**: không.
- **Kích hoạt bởi**: `POST /api/auth/logout`.
- **Luồng chính**: 1) server xóa session vô điều kiện.
- **Kết quả mong đợi**: `200 {"ok":true}` bất kể trước đó có session hay không.
- **Chuyển trạng thái**: session active → không có session (hoặc no-op nếu đã không có sẵn).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: không có — lệnh gọi này không thể thất bại.
- **Ranh giới**: gọi 2 lần liên tiếp vẫn an toàn (lần thứ 2 là no-op).
- **Quyền**: N/A — gọi được dù có hay không có session.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A (chưa xác nhận có dòng audit riêng cho logout).
- **Liên quan**: REQ-AUTH-001, BR-902 (chống vòng lặp logout, §16).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive.

### REQ-AUTH-003 — Kiểm tra trạng thái session

- **Mô-đun**: Xác thực
- **Mục đích**: Cho phép frontend xác định session hiện tại có hợp lệ hay không và thuộc về ai.
- **Đối tượng thực hiện**: bất kỳ.
- **Điều kiện tiên quyết**: không có.
- **Đầu vào**: không (dựa vào cookie session).
- **Kích hoạt bởi**: `GET /api/auth/me`.
- **Luồng chính**: 1) kiểm tra session hợp lệ (hết hạn idle/absolute, §3.5). 2) nếu hợp lệ, tra user và trả về role+permissions.
- **Kết quả mong đợi**: `200 {"ok":true,"user":{...}}` khi hợp lệ.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: không có session → `401 {"error":"AUTH_REQUIRED"}`; session hết hạn → `401 {"error":"SESSION_EXPIRED","reason":"idle"|"absolute"}` (session cũng bị xóa như một hệ quả phụ của việc phát hiện hết hạn).
- **Ranh giới**: request đến đúng vào ranh giới timeout idle — implementation xử lý bằng so sánh wall-clock tại thời điểm request, không phải một lượt quét theo lịch riêng; test cả "1 giây trước" và "1 giây sau" ranh giới idle.
- **Quyền**: N/A.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: REQ-AUTH-001.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary.

### REQ-AUTH-004 — Autologin (chỉ dùng để test)

- **Mô-đun**: Xác thực (chỉ dùng để test)
- **Mục đích**: Cho phép QA/Playwright bỏ qua form mật khẩu ở môi trường không phải production. **Không bao giờ là yêu cầu của production.**
- **Đối tượng thực hiện**: 1 trong 5 role không phải super_admin qua persona (§12.2), hoặc tài khoản mặc định đã cấu hình sẵn.
- **Điều kiện tiên quyết**: `MESFLOW_TEST_AUTO_LOGIN=1`; nếu `MESFLOW_ENV=production`, phải thêm `MESFLOW_TEST_AUTO_LOGIN_ALLOW_PRODUCTION=1` (§12.1).
- **Đầu vào**: `{persona}` tùy chọn trong JSON body hoặc query string.
- **Kích hoạt bởi**: `POST /api/auth/test-auto-login`.
- **Luồng chính**: 1) kiểm tra bảo vệ (§12.1). 2) nếu có `persona`, xác thực theo allowlist 5 giá trị và ánh xạ tới username cùng tên. 3) nếu không, dùng `MESFLOW_TEST_AUTO_LOGIN_USERNAME` (mặc định `admin`). 4) tra user active đó và khởi tạo session thật y hệt REQ-AUTH-001.
- **Kết quả mong đợi**: cùng cấu trúc response thành công như REQ-AUTH-001.
- **Chuyển trạng thái**: không có session → session active.
- **Kiểm tra hợp lệ**: `persona`, nếu có, phải đúng 1 trong `admin|manager|supervisor|operator|viewer`.
- **Lỗi**: guard fail → `403 AUTO_LOGIN_DISABLED_PRODUCTION` hoặc `403 AUTO_LOGIN_DISABLED`; persona không hợp lệ → `400 AUTO_LOGIN_INVALID_PERSONA` (response kèm danh sách cho phép); username đã ánh xạ không có tài khoản active → `503 AUTO_LOGIN_USER_NOT_FOUND`.
- **Ranh giới**: giá trị persona chỉ khác về hoa/thường (ví dụ `Admin`) — implementation viết thường trước khi so khớp, nên trường hợp này phải thành công, không thất bại.
- **Quyền**: N/A (route này bỏ qua mật khẩu, nhưng không bỏ qua guard môi trường — xem §12.1; `super_admin` không bao giờ tiếp cận được qua persona).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A cho route cụ thể này (khác với REQ-AUTH-001); server có ghi cảnh báo bảo mật lúc boot và mỗi lần thử khi tổ hợp rủi ro được cấu hình trên môi trường gắn cờ `production`.
- **Liên quan**: BR-903/904/905 (§16).
- **Độ ưu tiên**: P0 cho guard/case âm (một lỗi ở đây là một hồi quy bảo mật thật), P2 cho happy path tự nó (tiện ích test, không phải giá trị nghiệp vụ).
- **Khía cạnh kiểm thử**: positive, negative, boundary (phân biệt hoa/thường), RBAC (allowlist persona).

### REQ-AUTH-005 — Đăng xuất không lặp vòng vào lại autologin

- **Mô-đun**: Xác thực (chỉ dùng để test)
- **Mục đích**: Đảm bảo hành động đăng xuất chủ động vẫn tiếp cận được/nhìn thấy được ngay cả khi autologin đang bật.
- **Đối tượng thực hiện**: bất kỳ.
- **Điều kiện tiên quyết**: `MESFLOW_TEST_AUTO_LOGIN=1` và guard đã thỏa (autologin thực sự đang active).
- **Đầu vào**: không.
- **Kích hoạt bởi**: `GET /login?noauto=1`.
- **Luồng chính**: 1) server render trang login với cờ tự-kích-hoạt bị ép tắt chỉ cho lần render này, bất kể giá trị flag toàn cục.
- **Kết quả mong đợi**: HTML render với `data-test-auto-login="0"`; script phía client không tự gửi POST autologin.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: không có.
- **Ranh giới**: `GET /login` (không có query param) trên cùng môi trường vẫn phải hiện `data-test-auto-login="1"` và tự kích hoạt — đây là case đối chứng chứng minh override là thật, không phải một thay đổi toàn cục.
- **Quyền**: N/A.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: REQ-AUTH-004, BR-902.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (case đối chứng).

## 15.2 Dashboard / Tổng quan (`REQ-DASH-*`)

### REQ-DASH-001 — Trang Tổng quan và Dashboard tải được cho mọi role đã xác thực

- **Mô-đun**: Dashboard
- **Mục đích**: Cho mọi role một màn hình xem tình trạng sản xuất tổng quát (số lượng/tiến độ PO, tổng số lượng) mà không cần điều hướng tới màn chi tiết trước.
- **Đối tượng thực hiện**: bất kỳ role nào có `overview.view`/`dashboard.view` — theo §3.2, đây là **cả 6 role** cho cả 2 quyền.
- **Điều kiện tiên quyết**: session đã xác thực.
- **Đầu vào**: không có gì cho view cơ bản; filter PO/status/sort tùy chọn (xem REQ-DASH-002).
- **Kích hoạt bởi**: điều hướng tới trang `overview` hoặc `dashboard` (§2), hoặc gọi trực tiếp `GET /api/dashboard/overview` / `/api/dashboard/control-tower`.
- **Luồng chính**: 1) client gọi các panel tổng hợp một cách độc lập (`/api/dashboard/summary`, `/production-orders`, `/active-sessions`, `/daily-progress`, `/daily-sessions`, `/shift`, `/recent-activity`). 2) mỗi panel tự render phần của mình.
- **Kết quả mong đợi**: các thẻ KPI cho PO đang chạy / Kế hoạch / Đạt / NG tổng / Phế / Còn lại / Chờ sửa (bộ thẻ đã xác minh trên hệ thống thật); mỗi panel tự đổ dữ liệu độc lập.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: một endpoint của một panel bị lỗi không được phép làm cả trang lỗi 500 — mỗi panel được fetch và render độc lập.
- **Ranh giới**: hệ thống không có PO nào → các thẻ KPI **đếm** (số PO, số nhân viên, số session) hiện `0`, không phải trạng thái lỗi. Các thẻ **sản lượng** thì theo REQ-DASH-004: chưa session nào chốt số thì hiện `—`, không phải `0`.
- **Quyền**: chỉ `login_required` ở mức route; quyền thực chất được thực thi qua việc mục nav có hiển thị hay không (§2) — truy cập API trực tiếp mà không có quyền dường như **không** bị chặn riêng ngoài việc session hợp lệ (xác minh tường minh điều này như một testcase, vì đây là một khác biệt thật, kiểm thử được giữa "ẩn ở nav" và "bị chặn ở API").
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A (view chỉ đọc).
- **Liên quan**: REQ-DASH-002.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, empty-state, RBAC (hiển thị nav theo role).

### REQ-DASH-002 — Lọc theo tầng (cascading) và bảo vệ chống response cũ (stale)

#### Quy ước KPI sản lượng trên Tổng quan (canonical, 2026-09-18)

- **Tiến độ sản lượng theo công đoạn** là một chỉ số riêng: với từng PO và
  toàn bộ các PO đang hiển thị, tính `SUM(actual good qty)` của các Operation
  sản xuất có `planned_qty > 0`, chia cho `SUM(planned_qty)` của đúng các
  Operation đó, nhân 100 và giới hạn trong 0..100. Đây là tổng có trọng số
  theo số lượng, không phải trung bình phần trăm. Operation SETUP/REWORK bị
  loại theo quy tắc `PRODUCTION_ONLY`; Operation thiếu định mức bị loại khỏi
  cả tử và mẫu và phải có cảnh báo/số đếm. Mẫu số bằng 0 hiển thị “Chưa có
  định mức sản lượng”. Bộ lọc PO phải áp dụng lại cùng công thức trên tập PO
  còn lại.
- **Thành phẩm** (hoặc nhãn actual finished-product hiện hữu) lấy đúng field
  thành phẩm đã có trong hệ thống (`good_quantity` của nguồn báo cáo hiện
  tại). Không suy diễn thành phẩm từ việc một Operation hoàn thành, không
  thêm “final/completion Operation”, không migration hay cấu hình mới cho
  quy tắc này.
- Hai KPI trên không bắt buộc bằng nhau. “Còn lại” chỉ được giữ nếu field
  hiện hữu đã định nghĩa nó theo thành phẩm; không được tính lại từ tiến độ
  Operation. Không gọi tiến độ theo công đoạn là “Thành phẩm hoàn tất”.
- Overview không hiển thị số thành phẩm/“còn lại” nếu không có nguồn nghiệp vụ
  thành phẩm hoàn tất được xác định rõ. Thẻ PO chỉ hiển thị mã/tên, hạn, phần
  trăm tiến độ theo công đoạn và cảnh báo thiếu định mức khi cần; không đưa
  tử/mẫu kỹ thuật vào copy người dùng.
- Bố cục Overview nhiều PO dùng một hàng compact cho mỗi PO; ẩn Lỗi/Phế khi
  bằng 0 và hiển thị “Chờ sửa <n> SP” trên một dòng, không dựng lại một block
  aggregate nhiều tầng chỉ để biểu diễn số PO.

- **Mô-đun**: Dashboard / Quản lý Session (mẫu dùng chung)
- **Mục đích**: Chọn filter PO/Part phải thu hẹp dropdown con chỉ còn con của đúng cha đó, và một thay đổi filter không bao giờ được phép render một response cũ hơn lựa chọn mới nhất của người dùng.
- **Đối tượng thực hiện**: bất kỳ role nào có quyền xem màn hình đang lọc.
- **Điều kiện tiên quyết**: có ít nhất 2 PO với Part/Operation khác nhau, để việc cascading quan sát được.
- **Đầu vào**: query param `po`, `part`, `operation`, `status`, `sort` (tùy màn hình).
- **Kích hoạt bởi**: thay đổi bất kỳ control filter nào.
- **Luồng chính**: 1) chọn một PO thu hẹp dropdown Part chỉ còn Part của đúng PO đó (và Part thu hẹp Operation tương tự). 2) một tổ hợp không tương thích có sẵn trong URL khi load trang được chuẩn hóa lại, không để nguyên trạng thái không nhất quán. 3) mỗi lần đổi filter gửi một request mới.
- **Kết quả mong đợi**: danh sách/bảng đã lọc chỉ phản ánh đúng tổ hợp filter hiện tại.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: N/A.
- **Ranh giới**: đổi filter PO nhanh 2 lần liên tiếp (response đầu chậm không được phép ghi đè response thứ hai nhanh hơn khi nó về sau) — đây là yêu cầu **thật, đã được test riêng**, không phải giả định.
- **Quyền**: kế thừa quyền của màn hình chủ.
- **Đồng thời**: cần bảo vệ chống race ở phía client — một response cho request đã bị thay thế phải bị bỏ qua, không được render.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: BR-016 (§16).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, boundary, concurrency (race).


### REQ-DASH-003 — Kiosk điều hành (màn hình lớn của Dashboard theo ngày)

- **Mô-đun**: Dashboard
- **Mục đích**: Một màn hình treo tường/TV ở xưởng hiển thị tình hình sản xuất trong ngày, đọc được từ xa, không thao tác.
- **Đối tượng thực hiện**: role có `dashboard.view`.
- **Điều kiện tiên quyết**: session đã xác thực (đây là trang trong app, khác với Kiosk wallboard công khai ở REQ-KIOSK-004).
- **Đầu vào**: `?page=daily-dashboard-kiosk&date=YYYY-MM-DD`.
- **Kích hoạt bởi**: nút mở màn hình lớn trên Dashboard theo ngày, hoặc mở thẳng URL.
- **Luồng chính**: 1) mở từ Dashboard theo ngày thì **giữ nguyên ngày đang chọn** sang trang Kiosk. 2) trang tự làm mới theo chu kỳ. 3) khung app (sidebar/header) bị ẩn, nền tối toàn màn hình.
- **Kết quả mong đợi**: bảng Operation trong ngày đọc được ở 1920x1080; ở 1366x768 không cắt cụt nửa dòng Operation và không sinh cuộn ngang.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Lỗi**: API lỗi → hiện trạng thái lỗi trong khung Kiosk, **không** để màn hình trắng.
- **Ranh giới**: ngày không có session nào → trạng thái rỗng có chữ, không phải màn trắng.
- **Quyền**: như Dashboard theo ngày.
- **Liên quan**: REQ-DASH-001, REQ-DASH-004.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, empty-state, responsive 1920/1366, deep-link giữ ngày, API-failure.

### REQ-DASH-004 — "Chưa nhập sản lượng" khác "đã chốt bằng 0", và TÊN Operation là chữ chính

- **Mô-đun**: Dashboard / Quản lý Session / Trung tâm ngoại lệ (quy ước hiển thị dùng chung)
- **Mục đích**: Người trực xưởng phải phân biệt được ba trạng thái của một con số sản lượng, và tìm được công đoạn theo TÊN chứ không theo mã.
- **Đối tượng thực hiện**: mọi role xem được các màn hình đó.
- **Điều kiện tiên quyết**: N/A.
- **Đầu vào**: `output_recorded` (theo từng session, `/api/dashboard/day`) và `recorded_session_count` / `day_contributors[].recorded_sessions` (theo Operation/ngày, cùng endpoint).
- **Luồng chính — ba trạng thái sản lượng**:
  1. **Chưa nhập / chưa chốt** → hiển thị `Đạt — · NG —`. Gồm: session đang chạy chưa ai nhập số, và session bị hệ thống tự đóng cuối ca mà chưa ai xác nhận (`quantity_confirmed=false`).
  2. **Đã chốt và bằng 0** → hiển thị `Đạt 0 · NG 0`. Đây là dữ liệu thật, **không được** giấu thành `—`.
  3. **Đã chốt và lớn hơn 0** → hiển thị số thật.
- **Quy tắc xác định "đã chốt"**: `(status='CLOSED' AND quantity_confirmed)` HOẶC đã có bất kỳ số lượng dương nào. Tầng hiển thị **không được** suy ra trạng thái từ chính con số (ví dụ "cả ba đều 0 nghĩa là chưa nhập" là SAI — nó giấu mất ca chốt thật 0/0).
- **Luồng chính — thứ bậc chữ của Operation**: `operation.name` là dòng chính (to hơn/đậm hơn); `operation.code` là dòng phụ bên dưới, nhỏ hơn và mờ hơn. Thiếu `name` thì `code` **lên làm dòng chính** và không lặp lại ở dòng phụ. Không màn nào được lấy mã làm tiêu đề lớn khi đã có tên.
- **Kết quả mong đợi**: `Đạt` và `NG` luôn hiện **cả hai** khi đã chốt (một mình `Đạt 32` không nói được NG vắng vì bằng 0 hay vì chưa biết). `Sửa`/`Phế` chỉ hiện khi lớn hơn 0.
- **Kiểm tra hợp lệ**: không đổi schema — `good_qty`/`defect_qty` vẫn là `NOT NULL DEFAULT 0`; trạng thái "đã chốt" suy ra từ `status` + `quantity_confirmed` đã có sẵn từ migration 0042.
- **Lỗi**: payload cũ không có `output_recorded` → lùi về đúng quy tắc trên, **không** mặc định coi là đã chốt.
- **Ranh giới**: cả ngày chưa session nào chốt số → hai thẻ KPI sản lượng hiện `—` kèm chú thích "Chưa session nào chốt số"; các thẻ đếm vẫn hiện số thật.
- **Quyền**: N/A (quy ước hiển thị).
- **Liên quan**: REQ-DASH-001, REQ-SESS-*, REQ-EXC-*, REQ-SHIFT-* (auto-close).
- **Độ ưu tiên**: P0 — đọc nhầm `NG 0` thành "đã kiểm, không có hàng lỗi" là sai lệch nghiệp vụ trực tiếp.
- **Khía cạnh kiểm thử**: positive, boundary (0 đã chốt), negative (chưa chốt), fallback payload cũ, tương phản thị giác, responsive.

### REQ-DASH-005 — Thang giờ timeline "Ngày công theo nhân viên" không được đè nhãn

- **Mô-đun**: Dashboard theo ngày (tab Nhân viên / Session)
- **Mục đích**: Thang giờ phải đọc được và phải nói đúng sự thật về vị trí thời gian.
- **Luồng chính**: 1) mốc dựng theo giờ tròn trong khoảng nhìn, cộng biên các khoảng ca. 2) giờ **không quay vòng** sau nửa đêm — ca kéo sang hôm sau đọc là `24:00`/`25:00`, không phải một `00:00` thứ hai trên cùng thang. 3) số nhãn hiển thị quyết định theo bề rộng đo được tại thời điểm dựng, giảm mật độ khi hẹp.
- **Kết quả mong đợi**: hộp bao của hai nhãn kề nhau **không giao nhau** ở mọi bề rộng; vạch lưới và nhãn luôn cùng một tập mốc; thanh session khớp thang.
- **Ranh giới**: dưới 1150px phần đầu thang bị ẩn theo thiết kế (mỗi hàng tự cuộn ngang) — khi đó không có nhãn nào để đè, nhưng trang vẫn không được cuộn ngang.
- **Độ ưu tiên**: P2 — lỗi trình bày, không sai số liệu.
- **Khía cạnh kiểm thử**: visual/geometry regression ở 320/390/430/768/1024/1366/1920, dữ liệu thưa/dày/sát biên ngày.

### REQ-DASH-006 — Lọc "Dashboard theo ngày" theo Production Order

> **Nguồn sự thật:** Dashboard theo ngày mặc định là "Tất cả PO" cho phân tích
> tổng hợp. Khi đã chọn một PO, cả ba tab đều thu hẹp theo cùng `date` + `po_id`,
> và phạm vi đó được áp **trong truy vấn ở server**, không lọc ở trình duyệt.

- **Mô-đun**: Dashboard theo ngày (3 tab: Tổng quan Operation / Nhân viên-Session
  / Sản lượng & NG-chờ sửa).
- **Mục đích**: người dùng cần mở Kiosk cho đúng PO, nhưng trước đây Dashboard
  không có chỗ nào chọn PO — không có nguồn context nào để chuyển sang màn lớn.
- **Đối tượng thực hiện**: mọi role đọc được Dashboard.
- **Đầu vào**: `?page=dashboard&tab=<overview|people|output>&date=YYYY-MM-DD&po_id=<id>`.
  `po_id` vắng mặt = "Tất cả PO".
- **Kích hoạt bởi**: `GET /api/dashboard/day?date=&limit=&po_id=`;
  bộ chọn PO đọc `GET /api/kiosk-board/po-options`.

**Luồng chính**

1. Bộ chọn PO nằm ở header, **dùng chung cho cả ba tab** — chọn ở tab nào thì
   cả ba cùng đổi, không phải mỗi tab một bộ lọc riêng.
2. Có `po_id` → `daily_progress` / `daily_sessions` / `shift_activity` đều nhận
   thêm `AND po.id=%s` **trước** khi `LIMIT` cắt.
3. `tab` + `date` + `po_id` cùng nằm trong URL (replaceState), nên đổi tab,
   refresh, Back/Forward và gửi link đều ra đúng một màn hình.
4. Bộ chọn xếp PO đang có session mở → có hoạt động gần đây → còn lại, **cùng
   thứ tự với bộ chọn của Kiosk**: hai màn không được nói hai chuyện khác nhau
   về "PO nào đang chạy". Hiển thị mã + tên sản phẩm; không phụ thuộc vào việc
   mã Operation có unique toàn cục hay không.

**Cầu nối sang Kiosk**

| Trạng thái Dashboard | Bấm "Mở màn hình lớn" |
|---|---|
| Đang chọn một PO | Mở Kiosk kèm `date` + `po_id` của chính PO đó |
| Đang "Tất cả PO" | **HỎI, không đoán**: hiện hộp chọn PO (PO đang có người làm xếp trước) rồi mới mở. Kiosk v1 chỉ có nghĩa khi biết đang xem PO nào; tự chọn giùm là đẩy lên màn hình lớn một đơn hàng người dùng không hề chọn mà họ không có cách nào biết. |

- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: `po_id` phải là số nguyên.
- **Lỗi**: `po_id` không phải số → `400`, "po_id phải là số nguyên". **Cố ý
  không làm ngơ tham số không hiểu**: làm ngơ thì màn hình tưởng đã lọc trong khi
  đang đọc cả xưởng, và người dùng không có dấu hiệu nào để nghi ngờ.
- **Ranh giới**: `po_id` trỏ tới PO không tồn tại → trả **rỗng**, tuyệt đối
  không rơi về "tất cả PO". PO được chọn nhưng không có hoạt động trong ngày →
  nói rõ là PO đó chưa có hoạt động, không tự chuyển sang PO khác.
- **Quyền**: như quyền đọc Dashboard; tham số không mở rộng quyền.
- **Đồng thời**: N/A. **Nhật ký kiểm toán**: N/A (chỉ đọc).
- **Liên quan**: REQ-KIOSK-010 (Kiosk nhận `po_id` từ đây), REQ-DASH-001/002/004,
  REQ-PO-005 (**cùng một bài học**: lọc phải nằm trong truy vấn, vì cả ba truy vấn
  của ngày đều có `LIMIT` — lọc sau khi lấy về là lọc trên phần đã bị cắt, và một
  PO ít hoạt động sẽ ra rỗng dù dữ liệu vẫn còn nguyên trong DB).
- **Độ ưu tiên**: P1 (Kiosk phụ thuộc vào PO context này).
- **Khía cạnh kiểm thử**: positive (một PO, tất cả PO), cô lập PO trên cả ba tab,
  đổi PO, giữ state qua tab/refresh/Back-Forward/deep-link, negative (`po_id`
  rác → 400; PO không tồn tại → rỗng chứ không phải tất cả), cầu nối Kiosk ở cả
  hai trạng thái.


## 15.3 Production Order (`REQ-PO-*`)

### REQ-PO-001 — Tạo PO chỉ bằng cách khởi tạo từ Template

- **Mô-đun**: Production Order
- **Mục đích**: Mọi PO phải bắt nguồn từ một Template đã hợp lệ, không bao giờ là một bản ghi trống tự tay dựng lên.
- **Đối tượng thực hiện**: admin, manager (`template.edit` — khởi tạo là hành động cần quyền edit template).
- **Điều kiện tiên quyết**: tồn tại một Template active với ≥1 Part/Operation.
- **Đầu vào**: `{template_id}` cộng bất kỳ override cấp PO nào form khởi tạo cho phép (ví dụ `planned_quantity`).
- **Kích hoạt bởi**: `POST /templates/<template_id>/instantiate`.
- **Luồng chính**: 1) copy các Part của template thành dòng `parts` mới gắn với dòng `production_orders` mới. 2) copy các Operation của template thành dòng `operations` mới, giữ nguyên quan hệ phụ thuộc/dòng vật tư đã ánh xạ lại theo ID mới. 3) PO mới nhận `code` mới, `status=PLANNED` (hoặc `DRAFT`), `planned_quantity` theo giá trị đưa vào.
- **Kết quả mong đợi**: `200` kèm id/code PO mới; một `GET` sau đó trên PO này cho thấy mọi Part/Operation đã copy đúng cấu trúc như Template nguồn.
- **Chuyển trạng thái**: (chưa có PO) → PO tồn tại, `status=PLANNED`.
- **Kiểm tra hợp lệ**: `planned_quantity`, nếu override, phải `> 0`.
- **Lỗi**: **gọi trực tiếp** `POST /api/production-orders` (bỏ qua instantiate) bị từ chối thẳng: `ValueError`, "Production Order phải được tạo từ Template để sao chép Part và Operation" — phải test tường minh như case âm, đây không chỉ là chưa được tài liệu hóa, mà thực sự bị chủ động từ chối.
- **Ranh giới**: khởi tạo cùng một Template hai lần phải cho ra hai PO độc lập, không xung đột — giá trị `code` của Operation phải được sinh khác nhau cho mỗi lần khởi tạo (unique toàn cục, §4.3).
- **Quyền**: admin, manager (`template.edit`); supervisor/operator/viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A là một hành động audit riêng biệt so với tạo PO tổng quát (xác minh có tồn tại, không giả định là không có).
- **Liên quan**: REQ-TPL-001..004, REQ-PART-001.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative (từ chối tạo trực tiếp), RBAC.

### REQ-PO-002 — Start một Production Order

- **Mô-đun**: Production Order
- **Mục đích**: Phát hành một PO đã chuẩn bị xuống sàn xưởng, làm cho các Operation của nó thao tác được tại kiosk.
- **Đối tượng thực hiện**: admin, manager, **supervisor** (mở rộng hơn bộ role chung của `po.edit` — §3.4).
- **Điều kiện tiên quyết**: PO tồn tại, `status` không phải `COMPLETED`/`CANCELLED`, và có ≥1 Operation.
- **Đầu vào**: PO id trong URL, không có body.
- **Kích hoạt bởi**: `POST /production-orders/<id>/start`.
- **Luồng chính**: 1) lock dòng PO. 2) nếu đã `IN_PROGRESS`, trả về thành công ngay (idempotent). 3) nếu `COMPLETED`/`CANCELLED`, từ chối. 4) nếu 0 Operation, từ chối. 5) ngược lại đặt `status=IN_PROGRESS`, ghi domain event `PO_STARTED`.
- **Kết quả mong đợi**: `200 {"ok":true,"item":{...,"status":"IN_PROGRESS"},"operation_count":N,"already_started":false}` (hoặc `true` với case lặp lại idempotent).
- **Chuyển trạng thái**: `DRAFT|PLANNED|RELEASED|PAUSED → IN_PROGRESS`.
- **Kiểm tra hợp lệ**: N/A ngoài các điều kiện tiên quyết ở trên.
- **Lỗi**: PO `COMPLETED`/`CANCELLED` → `409`, "PO đã hoàn thành hoặc đã hủy nên không thể Start"; 0 Operation → `409`, "PO chưa có Operation. Hãy thêm Operation trước khi Start."
- **Ranh giới**: đúng 1 Operation (số lượng tối thiểu khác 0) phải thành công; đúng 0 phải thất bại với thông báo cụ thể ở trên.
- **Quyền**: admin, manager, supervisor thành công; operator, viewer → `403`.
- **Đồng thời**: hai lệnh gọi Start đồng thời trên cùng PO — lệnh thứ hai thấy trạng thái đã `IN_PROGRESS` dưới cùng row lock và đi theo nhánh thành công idempotent, không bao giờ là lỗi race condition.
- **Nhật ký kiểm toán**: domain event `PO_STARTED` kèm `previous_status` và `status` mới trong metadata.
- **Liên quan**: REQ-SESS-001 (Operation chỉ start được khi PO đã `IN_PROGRESS`).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC, concurrency, chuyển trạng thái.

### REQ-PO-003 — Sửa một Production Order

- **Mô-đun**: Production Order
- **Mục đích**: Cập nhật metadata của PO (status, priority, ngày tháng, ghi chú) sau khi tạo.
- **Đối tượng thực hiện**: admin, manager.
- **Điều kiện tiên quyết**: PO tồn tại.
- **Đầu vào**: bất kỳ tập con nào của `{status, priority, due_date, planned_start_at, planned_end_at, notes, product, code}`.
- **Kích hoạt bởi**: `PATCH /production-orders/<id>`.
- **Luồng chính**: 1) chuẩn hóa/kiểm tra hợp lệ mọi field gửi lên. 2) áp dụng cập nhật.
- **Kết quả mong đợi**: `200` kèm dòng PO đã cập nhật.
- **Chuyển trạng thái**: bất kỳ `status` nào được gửi, nếu hợp lệ — xem ghi chú §5.3 rằng không có đồ thị chuyển trạng thái nào khác được ép ngoài việc thuộc enum.
- **Kiểm tra hợp lệ**: `status` ∈ `{DRAFT,PLANNED,RELEASED,IN_PROGRESS,PAUSED,COMPLETED,CANCELLED}`; `priority` ∈ `{LOW,NORMAL,HIGH,URGENT}`; nếu cả `planned_start_at`/`planned_end_at` đều có, end phải sau start nghiêm ngặt; `code`/`product`, nếu có, phải không rỗng.
- **Lỗi**: giá trị ngoài enum → `ValueError` dạng `400` nêu tên field tiếng Việt ("Trạng thái PO không hợp lệ" / "Mức ưu tiên PO không hợp lệ"); `planned_end_at ≤ planned_start_at` → "Thời gian kết thúc dự kiến phải sau thời gian bắt đầu".
- **Ranh giới**: `planned_end_at` bằng chính xác `planned_start_at` phải bị từ chối (phải sau nghiêm ngặt, không phải "tại hoặc sau").
- **Quyền**: chỉ admin, manager; supervisor/operator/viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A (không quan sát thấy field optimistic-lock nào trên PATCH cụ thể này, khác với sửa session — coi sự vắng mặt này là một sự thật thật sự, kiểm thử được, không phải một thiếu sót của tài liệu).
- **Nhật ký kiểm toán**: chưa xác nhận riêng biệt (xác minh có tồn tại một dòng audit cập nhật entity tổng quát).
- **Liên quan**: REQ-PO-002.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC.

### REQ-PO-004 — Xóa một Production Order (bảo vệ lịch sử)

- **Mô-đun**: Production Order
- **Mục đích**: Ngăn việc phá hủy lịch sử sản xuất thật qua thao tác xóa thông thường.
- **Đối tượng thực hiện**: admin, manager cho xóa có bảo vệ; **chỉ admin** cho biến thể force.
- **Điều kiện tiên quyết**: PO tồn tại.
- **Đầu vào**: PO id.
- **Kích hoạt bởi**: `DELETE /production-orders/<id>` (có bảo vệ) hoặc `DELETE /production-orders/<id>/force` (bỏ qua bảo vệ).
- **Luồng chính (có bảo vệ)**: 1) kiểm tra có bất kỳ session, dòng sổ cái tiêu thụ vật tư, sản lượng khác 0, sự kiện kiosk, adjustment, hay QC inspection nào dưới các Operation của PO này. 2) nếu có, từ chối và nêu rõ loại nào tìm thấy. 3) nếu không, xóa.
- **Kết quả mong đợi (có bảo vệ, không có lịch sử)**: `200`, PO cùng Part/Operation của nó bị xóa (cascade).
- **Chuyển trạng thái**: PO tồn tại → PO không còn tồn tại.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: có bất kỳ lịch sử nào → `409`, "Không thể xóa Production Order vì đã có production history: {các loại tìm thấy}." — thông báo nêu chính xác loại nào (ví dụ "Session, sản lượng").
- **Ranh giới**: một PO có đúng 1 session `CLOSED` (lịch sử tối thiểu khác 0) phải bị từ chối bởi đường có bảo vệ.
- **Quyền**: xóa có bảo vệ: admin, manager. **Xóa force: chỉ admin** — manager phải nhận `403` ở đường force dù manager dùng được đường có bảo vệ (quy tắc hẹp hơn đã xác nhận tường minh ở §3.4).
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận riêng biệt cho delete/force-delete (xác minh).
- **Liên quan**: REQ-PART-002 (cùng hình dạng bảo vệ, thấp hơn 1 cấp).
- **Độ ưu tiên**: P0 (ranh giới role của force-delete là một quy tắc bảo mật thật, từng bị hỏng — rủi ro hồi quy cao).
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC (cụ thể: manager phải thất bại ở force-delete).

### REQ-PO-005 — Liệt kê Part/Operation trong phạm vi một PO

- **Mô-đun**: Production Order (danh sách resource tổng quát)
- **Mục đích**: Cho màn chi tiết PO lấy **đúng** Part/Operation của PO đó, không
  phụ thuộc bảng `operations` đã lớn cỡ nào.
- **Đối tượng thực hiện**: mọi role đăng nhập được (đọc).
- **Điều kiện tiên quyết**: PO tồn tại.
- **Đầu vào**: query `production_order_id` (tùy chọn), cùng `limit`/`offset` sẵn có.
- **Kích hoạt bởi**: `GET /<resource=operations>` và `GET /<resource=parts>`.
- **Luồng chính**: 1) nếu có `production_order_id`, truy vấn lọc theo cột đó
  **trước khi** cắt theo `limit`. 2) nếu không có, hành vi y hệt trước đây
  (không lọc) — nơi gọi cũ không đổi gì.
- **Kết quả mong đợi**: `200` kèm đúng các dòng thuộc PO đó, kể cả khi PO đó cũ
  hơn 1000 Operation mới nhất trong hệ thống.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: `production_order_id` phải là số nguyên; resource được
  lọc phải thật sự có cột `production_order_id` (hiện là `operations`, `parts`).
- **Lỗi**: giá trị không phải số nguyên → `400`, "production_order_id phải là số
  nguyên"; truyền cho resource không lọc được (ví dụ `templates`) → `400`,
  "Resource '{tên}' không lọc được theo production_order_id". **Cố ý không làm
  ngơ tham số không hiểu**: làm ngơ khiến nơi gọi tưởng đã lọc trong khi thực tế
  đang đọc cả bảng — đúng hình dạng của lỗi này lúc đầu.
- **Ranh giới**: một PO có Operation cũ hơn `limit` dòng mới nhất **vẫn phải**
  trả về đủ Operation của nó. Đây là lỗi thật đã sửa (2026-09-11): màn chi tiết
  PO nạp `GET /api/operations?limit=1000` rồi lọc ở trình duyệt, nên khi vượt
  1000 Operation thì cửa sổ "1000 dòng mới nhất" (`ORDER BY id DESC`) đẩy hết
  Operation của PO cũ ra ngoài và màn hình hiện "Part này chưa có Operation" —
  không lỗi, không cảnh báo, dữ liệu vẫn còn nguyên trong DB.
- **Quyền**: như quyền đọc resource tương ứng; tham số không mở rộng quyền.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A (chỉ đọc).
- **Liên quan**: REQ-PO-001, REQ-PART-001.
- **Độ ưu tiên**: P2 (hỏng dần theo lượng dữ liệu: PO đầu luôn đúng, PO thứ N mới sai).
- **Khía cạnh kiểm thử**: positive, negative (giá trị rác, resource không lọc
  được), boundary (PO nằm ngoài cửa sổ `limit`), hồi quy (không truyền tham số
  thì hành vi cũ nguyên vẹn).

## 15.4 Part & Bản vẽ (`REQ-PART-*`)

### REQ-PART-001 — Part thuộc đúng một PO

- **Mô-đun**: Part
- **Mục đích**: Ép buộc phân cấp sở hữu PO→Part.
- **Đối tượng thực hiện**: admin, manager (tạo/sửa); mọi role có quyền xem (đọc).
- **Điều kiện tiên quyết**: một PO tồn tại.
- **Đầu vào**: `{production_order_id, code, name, drawing_path?, sort_order?, active?}`.
- **Kích hoạt bởi**: `POST /<resource=parts>` (tạo resource tổng quát) hoặc như một phần của khởi tạo template (REQ-PO-001).
- **Luồng chính**: 1) `production_order_id` bắt buộc và phải tham chiếu tới một PO tồn tại. 2) `code` phải unique **trong phạm vi PO đó** (không phải toàn cục).
- **Kết quả mong đợi**: `200` kèm dòng Part mới.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: tổ hợp `code`+`production_order_id` unique (`UNIQUE(production_order_id, code)`); `name` bắt buộc.
- **Lỗi**: trùng `(production_order_id, code)` → lỗi xung đột từ DB (unique-violation).
- **Ranh giới**: **cùng** giá trị `code` dùng ở hai PO **khác nhau** phải cùng thành công (uniqueness theo phạm vi từng PO, không phải toàn cục — đây là hành vi **ngược lại chính xác** so với `code` của Operation, vốn unique toàn cục — test tường minh sự đối lập này).
- **Quyền**: admin, manager ghi; mọi role có `template.view`/xem PO đọc nó như một phần của chi tiết PO.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A.
- **Liên quan**: REQ-PO-001, REQ-PART-002, REQ-TPL-003 (upload bản vẽ).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary (đối lập unique theo-PO vs. toàn cục).

### REQ-PART-002 — Xóa một Part (bảo vệ lịch sử)

- **Mô-đun**: Part
- **Mục đích**: Ngăn phá hủy lịch sử sản xuất, thấp hơn bảo vệ ở cấp PO một bậc.
- **Đối tượng thực hiện**: admin, manager.
- **Điều kiện tiên quyết**: Part tồn tại.
- **Đầu vào**: Part id.
- **Kích hoạt bởi**: `DELETE /<resource=parts>/<id>`.
- **Luồng chính**: 1) tổng hợp trên mọi Operation thuộc Part này: số session, dòng sổ cái, sản lượng khác 0, sự kiện kiosk, adjustment, QC inspection. 2) từ chối nếu có, nêu rõ loại nào; nếu không thì xóa.
- **Kết quả mong đợi**: `200` khi thành công (không có lịch sử); Part cùng Operation của nó bị xóa (cascade).
- **Chuyển trạng thái**: Part tồn tại → không còn tồn tại.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: có lịch sử ở bất kỳ Operation con nào → `409`, "Không thể xóa Part vì đã có production history: {các loại tìm thấy}."
- **Ranh giới**: một Part có 2 Operation, chỉ một cái có lịch sử, vẫn phải bị từ chối (tổng hợp trên toàn bộ Operation con, không phải theo từng Operation).
- **Quyền**: admin, manager; supervisor/operator/viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A.
- **Liên quan**: REQ-PO-004 (cùng hình dạng bảo vệ).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary.

### REQ-PART-003 — Upload file bản vẽ

- **Mô-đun**: Part / Template
- **Mục đích**: Đính kèm bản vẽ kỹ thuật vào một Part của template, lan truyền tới mọi PO tương lai được khởi tạo từ nó.
- **Đối tượng thực hiện**: admin, manager.
- **Điều kiện tiên quyết**: Part của template tồn tại.
- **Đầu vào**: upload file multipart + `template_part_id` đích.
- **Kích hoạt bởi**: `POST /template-parts/upload-drawing`.
- **Luồng chính**: 1) nhận file, lưu trữ, ghi đường dẫn vào `drawing_path` của Part template.
- **Kết quả mong đợi**: `200` kèm đường dẫn/tham chiếu đã lưu.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: ràng buộc loại/kích thước file — chưa xác nhận trong lượt này (xem khoảng trống §21; test thận trọng với ảnh/PDF thật và gắn cờ nếu hệ thống chấp nhận thứ gì đó bất ngờ).
- **Lỗi**: chưa xác nhận N/A ngoài lỗi upload tổng quát.
- **Ranh giới**: chưa xác nhận N/A (có trần kích thước file toàn hệ thống, `MESFLOW_MAX_UPLOAD_BYTES`, mặc định ~200MB — test gần ranh giới đó nếu cần độ chính xác).
- **Quyền**: admin, manager; role khác → `403`.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A.
- **Liên quan**: REQ-PART-001.
- **Độ ưu tiên**: P2.
- **Khía cạnh kiểm thử**: positive, negative, boundary (kích thước file).

## 15.5 Template / Quy trình (`REQ-TPL-*`)

### REQ-TPL-001 — Xem và sửa cây Template

- **Mô-đun**: Template
- **Mục đích**: Định nghĩa cấu trúc Part→Operation tái sử dụng được, mà một PO được khởi tạo từ đó.
- **Đối tượng thực hiện**: xem — bất kỳ role đã xác thực nào (`template.view`, admin/manager/viewer nắm giữ); sửa — admin, manager.
- **Điều kiện tiên quyết**: Template tồn tại.
- **Đầu vào (sửa)**: payload thay thế toàn bộ cây — danh sách Part có thứ tự, mỗi Part có Operation có thứ tự và field của chúng (§4.3 trừ field chỉ-dùng-runtime).
- **Kích hoạt bởi**: `GET /templates/<id>/tree` (xem), `PUT /templates/<id>/tree` (thay thế).
- **Luồng chính (thay thế)**: 1) kiểm tra template này đã từng được khởi tạo thành PO mà Operation của nó hiện có lịch sử Session hay sổ cái chưa. 2) nếu có, từ chối. 3) nếu không, thay thế toàn bộ cây trong một transaction.
- **Kết quả mong đợi**: `200` kèm cây mới khi thành công.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: cấu trúc — xem REQ-TPL-003 (endpoint validate riêng).
- **Lỗi**: có lịch sử trên Operation của PO đã khởi tạo → `409`, "Không thể Replace cấu trúc Operation khi đã có Session hoặc Ledger dòng vật tư. Hãy dùng Merge hoặc tạo PO mới."
- **Ranh giới**: một Template đã được khởi tạo nhưng PO kết quả của nó **chưa có** session nào vẫn phải cho phép Replace (bảo vệ dựa trên lịch sử thật, không phải trên "đã từng được khởi tạo hay chưa").
- **Quyền**: xem: mọi role có `template.view`; sửa: chỉ admin, manager.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A.
- **Liên quan**: REQ-PO-001, REQ-TPL-002/003/004.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC.

### REQ-TPL-002 — Validate một Template

- **Mô-đun**: Template
- **Mục đích**: Phát hiện vấn đề cấu trúc (ví dụ chu trình phụ thuộc) trước khi khởi tạo.
- **Đối tượng thực hiện**: bất kỳ role nào có `template.view`.
- **Điều kiện tiên quyết**: Template tồn tại.
- **Đầu vào**: Template id.
- **Kích hoạt bởi**: `GET /templates/<id>/validate`.
- **Luồng chính**: 1) duyệt đồ thị phụ thuộc Operation (liên kết predecessor + input-source) tìm chu trình/tham chiếu treo. 2) trả về pass/fail kèm chi tiết.
- **Kết quả mong đợi**: `200` kèm object kết quả validate (danh sách lỗi, rỗng nếu hợp lệ).
- **Chuyển trạng thái**: N/A (kiểm tra chỉ đọc).
- **Kiểm tra hợp lệ**: N/A (đây CHÍNH LÀ việc kiểm tra).
- **Lỗi**: N/A — luôn `200`, *nội dung body* báo hiệu tính hợp lệ, không phải HTTP status.
- **Ranh giới**: một template có chu trình phụ thuộc 2 nút (`A→B→A`) phải fail validate; một chuỗi thẳng bất kỳ độ dài nào phải pass.
- **Quyền**: mọi role có `template.view`.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: REQ-TPL-004.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (case chu trình), boundary.

### REQ-TPL-003 — Khởi tạo một Template thành PO

- Đã được bao phủ đầy đủ ở REQ-PO-001 (khởi tạo chính là đường tạo PO — không nhân đôi testcase, tham chiếu chéo tới REQ-PO-001).

### REQ-TPL-004 — Seed/xóa template demo (chỉ admin)

- **Mô-đun**: Template
- **Mục đích**: Cho phép quản trị viên seed hoặc xóa dữ liệu template demo/tutorial.
- **Đối tượng thực hiện**: **chỉ admin** (§3.4 — hẹp hơn `template.edit` thông thường mà manager cũng có).
- **Điều kiện tiên quyết**: không có cho seed; dữ liệu demo phải tồn tại để wipe có tác dụng.
- **Đầu vào**: không.
- **Kích hoạt bởi**: `POST /templates/demo/seed`, `DELETE /templates/demo`.
- **Luồng chính**: 1) seed chèn một bộ Template/Part/Operation demo đã biết (đặt namespace theo tiền tố); wipe xóa đúng bộ đã namespace đó.
- **Kết quả mong đợi**: `200` khi thành công.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: chưa xác nhận N/A ngoài ranh giới quyền bên dưới.
- **Ranh giới**: gọi seed 2 lần không được tạo trùng lặp (idempotent theo thiết kế — cùng quy ước `tutorial_data.py` dùng ở nơi khác trong hệ thống, §12).
- **Quyền**: **chỉ admin** — manager, dù nắm `template.edit`, phải nhận `403` ở đây (quy tắc đã xác nhận cụ thể, từng bị hỏng trước đây — rủi ro hồi quy cao).
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A.
- **Liên quan**: §12 (quy ước môi trường/seed), REQ-TPL-001.
- **Độ ưu tiên**: P0 (rủi ro hồi quy ranh giới RBAC).
- **Khía cạnh kiểm thử**: positive, RBAC (cụ thể: manager phải thất bại), boundary (idempotency).

### REQ-TPL-005 — Import/export Excel cho Template/Operation

- **Mô-đun**: Template / Import-Export
- **Mục đích**: Round-trip dữ liệu Operation qua workbook Excel.
- **Đối tượng thực hiện**: export: admin, manager, **viewer** (mở rộng, chỉ đọc — §3.4); import: chỉ admin, manager.
- **Điều kiện tiên quyết**: với import, một workbook đúng định dạng theo schema §10.
- **Đầu vào**: export — không có (Template id trong URL); import — file Excel multipart.
- **Kích hoạt bởi**: `GET /export.xlsx`, `export-workbook` theo từng template; `POST /import`, `import` theo từng template.
- **Luồng chính**: xem đầy đủ §10 cho mọi quy tắc theo dòng.
- **Kết quả mong đợi**: export — file `.xlsx` tải về được; import — `200` kèm tóm tắt số dòng áp dụng, hoặc `400` nêu rõ dòng/cột đầu tiên thất bại.
- **Chuyển trạng thái**: import có thể di chuyển Operation giữa PO/Part (§10), tùy thuộc bảo vệ sổ cái.
- **Kiểm tra hợp lệ**: bộ quy tắc đầy đủ ở §10 — field bắt buộc, từ chối done/defect/status, từ chối trùng `operation_id`, từ chối xung đột planned-quantity, di chuyển PO/Part được bảo vệ bởi sổ cái.
- **Lỗi**: mọi quy tắc kiểm tra hợp lệ ở §10 có thông báo tiếng Việt chính xác riêng — dùng nguyên văn các thông báo đó trong assertion của case âm, không dùng "import failed" chung chung.
- **Ranh giới**: một workbook có đúng 1 dòng không hợp lệ giữa nhiều dòng hợp lệ — xác nhận toàn bộ import bị từ chối (transactional), không áp dụng một phần (xác minh đây thực sự là transactional; nếu bằng chứng không kết luận được, gắn cờ là câu hỏi mở thay vì khẳng định theo hướng nào).
- **Quyền**: export: admin/manager/viewer; import: chỉ admin/manager; export-workbook thêm cả viewer.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt.
- **Liên quan**: §10 (phụ lục schema đầy đủ).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (mọi quy tắc §10), boundary, RBAC.

### REQ-TPL-006 — File Lộ trình sản xuất: tự tạo OP SETUP và xuất lại kèm QR

- **Mô-đun**: Template / Import-Export · Production Order / In tem
- **Mục đích**: Tờ GO ROUTER của xưởng đã khai báo "Thời gian Setup ( phút )" cho từng công đoạn, nhưng importer bỏ qua ô đó, nên mọi Operation vào hệ thống với `requires_setup=false` và phải bật tay từng cái (file NEWARK thật: 47 chỗ trên 112 Operation). Đồng thời tờ router chỉ đi một chiều — không in lại được kèm tem QR để xưởng quét. Yêu cầu này đóng cả hai đầu.
- **Đối tượng thực hiện**: admin, manager.
- **Điều kiện tiên quyết**: workbook định dạng GO ROUTER (mỗi sheet là một Part, các block `OPERATION # NN- TÊN`); với xuất file, một PO đã được tạo từ Template đó.
- **Đầu vào**: xem trước/nhập — file `.xlsx` multipart, kèm `selection` (JSON, tuỳ chọn); xuất — `po_id` trên URL.
- **Kích hoạt bởi**: `POST /api/templates/preview-workbook`, `POST /api/templates/import-workbook`, `GET /api/production-orders/<po_id>/router.xlsx`, `GET /api/production-orders/<po_id>/router-labels`.
- **Luồng chính**:
  1. Đọc thời gian setup theo **neo nhãn trong phạm vi từng block** (nhãn `Thời gian Setup ( phút )`, giá trị nằm ngay dưới, cùng cột) — KHÔNG theo ô tuyệt đối, vì vị trí block thay đổi theo số công đoạn của sheet.
  2. `> 0` → Operation được đánh dấu `requires_setup=true` và giữ `expected_setup_minutes`; khi tạo PO, cơ chế SETUP **sẵn có** (§REQ-KIOSK-012, `repositories/setup_ops.py`) sinh Operation `operation_type=SETUP`, `parent_operation_id=<OP sản xuất>`, QR riêng. **Không có cơ chế setup thứ hai.**
  3. Màn xem trước liệt kê Part → Operation với checkbox; OP sản xuất tick sẵn như cũ, hàng **OP Setup tick sẵn khi phút > 0**.
  4. **Xuất Router theo PO** (`Export Router by PO`): người dùng chọn MỘT Production Order và nhận MỘT workbook đại diện toàn bộ Router của PO đó — mọi Part của PO nằm trong cùng file, mỗi Part giữ đúng sheet của nó. Cách làm: mở lại **workbook gốc đã lưu trong kho** (`template_import_blobs`, đánh địa chỉ theo sha256 trên volume uploads đã backup — không phải file tạm) và **chỉ dán ảnh QR** vào đúng block OP tương ứng. **Không dựng workbook mới, không đổi cấu trúc file.**
- **Kết quả mong đợi**: xem trước trả cấu trúc + `counts.setups` và **không ghi gì vào CSDL**; nhập trả số Part/Operation/OP Setup đã tạo; xuất trả `.xlsx` tải về được — **chính file gốc đã nhập**, giữ nguyên sheet/tên sheet/merge/độ rộng cột/chiều cao dòng/ảnh-logo/khung in/công thức — cộng thêm tem cho mỗi Operation quét được, kèm tem `QR Setup` cho OP có setup liên kết. Response mang theo `X-MESFlow-Router-Source-Sha256` và `X-MESFlow-Router-Source-Import` để biết vừa in từ bản nhập nào.
- **Chuyển trạng thái**: nhập lại cùng file cập nhật Template tại chỗ (khớp theo `(mã Part, mã OP)`), không nhân bản.
- **Kiểm tra hợp lệ**:
  - `0`, ô trống, và các cách xưởng viết "không có" (`-`, `x`, `n/a`, `không`) → **không** tạo OP SETUP;
  - số **âm** hoặc chữ không đọc được → **từ chối** kèm sheet + dòng, không âm thầm coi là 0;
  - mã Operation trùng trong **cùng một Part** → tách bằng hậu tố xác định (`-2`) và **báo lên màn xem trước**; trùng giữa các Part khác nhau là hợp lệ, không cảnh báo.
- **Lỗi**: `Sheet '<tên>' dòng <n> (Operation <mã>): Thời gian Setup ( phút ) không được âm (đang là ...)`; `... phải là số, đang là ...`; `Chưa chọn Operation nào để nhập.`; PO không tồn tại → `404`.
- **Ranh giới**:
  - bỏ tick OP sản xuất nhưng vẫn gửi `include_setup=true` → **server** bỏ luôn phần setup; không tạo được OP SETUP mồ côi kể cả khi gọi thẳng API;
  - **không còn file gốc / file gốc không đọc được thành block / không khớp được Operation nào → HTTP `409` kèm `reason` và câu hướng dẫn nhập lại Template nguồn. TUYỆT ĐỐI không lặng lẽ xuất ra một workbook tự dựng theo layout generic**;
  - **Operation không có block trong workbook gốc (thêm tay sau khi nhập) → HỎNG CỨNG toàn bộ lần xuất**, HTTP `409` `UNMATCHED_OPERATIONS`, nêu đích danh Part · Operation nào. KHÔNG sinh sheet `QR bổ sung`, KHÔNG xuất ra một file thiếu tem một cách âm thầm — người cầm tờ giấy thiếu chỉ phát hiện khi đã đứng trước máy;
  - sheet không chứa block `OPERATION #` nào (ví dụ `SƠN TĨNH ĐIỆN` trong file NEWARK) được giữ **y nguyên**, không đụng tới;
  - Operation của PO khác không bao giờ lọt vào: truy vấn ràng `production_order_id` trên cả Operation, Part và dòng SETUP;
  - tên file là `Router_<POCODE>_QR.xlsx`, mã PO đã lọc sạch ký tự không an toàn;
  - hai sheet cùng tên công đoạn → hai tem khác nhau, tuyệt đối không dùng chung id.
- **Quyền**: admin/manager cho cả ba endpoint. Đây là màn quản trị — không mở cho kiosk công khai.
- **Đồng thời**: xem trước là đọc thuần, không khoá gì; nhập chạy trong đúng một transaction như REQ-TPL-005.
- **Nhật ký kiểm toán**: mọi lần nhập (kể cả thất bại) vẫn được lưu vào kho file như REQ-TPL-005.
- **Liên quan**: REQ-TPL-005 (luồng nhập nền), REQ-QR-001 (payload in ra), REQ-KIOSK-012 (OP SETUP như Operation hỗ trợ), §10.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (âm/chữ/0/trống), boundary (trùng mã, OP ngoài file gốc), RBAC, round-trip (nhập → xuất → nhập lại).

**Danh tính QR khi in lại.** Payload lấy từ `printable_qr_payload_sql()` — nơi duy nhất trả lời "tem MỚI được mang chuỗi nào". OP SETUP luôn địa chỉ theo id (`WF|OPID|<id>`) vì dòng và tem sinh ra cùng lúc; OP sản xuất **giữ nguyên** chuỗi đang lưu, để in lại một tem bình thường ra đúng cái đang dán ngoài xưởng, và chỉ chuyển sang địa chỉ theo id khi chuỗi cũ đã mơ hồ. REWORK cố ý **không** có tem (xem `domain/policy.py: LABELLED_TYPES`).

**Không được đụng vào cấu trúc file nguồn.** Sau khi xuất, khác biệt DUY NHẤT so với file gốc là các drawing QR được thêm vào. Không đổi tên sheet, thứ tự sheet, số sheet; không thêm sheet; không chèn/xoá dòng hay cột; không đổi merge, bề rộng cột, chiều cao dòng, freeze panes, print area, page setup, công thức, style hay bất kỳ ô nào — kể cả ô đang trống. Nhãn `QR OP` / `QR Setup` được **vẽ vào chính ảnh QR**, không ghi vào cell, đúng vì lý do đó. Nếu không còn vùng trống để đặt tem mà không che nội dung, hệ thống **báo lỗi kèm sheet + Operation + lý do** (`RouterPlacementError`) chứ **không** tự chèn cột/dòng để lấy chỗ. Hồi quy khoá điều này bằng cách so từng thuộc tính của MỌI sheet giữa file nguồn và file xuất ra (`test_export_differs_from_source_ONLY_by_added_qr_drawings`).

**Xuất file là round-trip, không phải dựng lại.** Nguồn duy nhất của tờ xuất ra là chính workbook đã nhập cho Template sinh ra PO đó. Tờ router là biểu mẫu của khách — khung in, logo, ô ký, công thức tính giờ — nên một file "tương đương" trông giống nhưng không phải cái xưởng đang dùng, và người cầm tờ giấy không có cách nào biết mình đang cầm bản nào. Vì vậy nhánh dựng workbook mới đã bị **gỡ hẳn khỏi mã nguồn**, và `tests/test_router_export_qr.py::test_khong_con_duong_dung_workbook_moi` khoá lại điều đó. Kiểm chứng bằng **chính file thật** `tests/fixtures/router-newark-arm-chair.xlsx` (44 sheet): xuất ra giữ nguyên danh sách sheet, merge, độ rộng cột A..M, chiều cao dòng và ảnh gốc.

**Vị trí tem trên giấy.** Tem nằm ở làn riêng bắt đầu từ cột đầu tiên **sau ô có chữ xa nhất về bên phải** của sheet, nên không đè Part Number, thời gian setup, thời gian gia công, số lượng hay tên người thực hiện. Nhãn `QR OP` và `QR Setup` in ngay trên mỗi tem. Khổ in được đặt `fitToWidth=1` để làn QR không rơi sang trang khác.


### REQ-TPL-007 — Nhập Router: đọc hết ý nghĩa file, tạo cả PO

- **Mô-đun**: Template / Import-Export · Production Order
- **Mục đích**: Tờ GO ROUTER là **nguồn dữ liệu nghiệp vụ**, không phải chỗ lấy tên Part/OP. Trước yêu cầu này, import đọc đúng bốn thứ (mã Part, tên Part, tên OP, thời gian setup/cycle) và mọi field còn lại rơi mất **im lặng** — kể cả số lượng riêng của từng Part và tổng thời gian dự kiến.
- **Đối tượng thực hiện**: admin, manager (quyền Template để tạo/sửa Template; quyền PO để tạo PO — kiểm ở **server**, trước mọi lệnh ghi).
- **Điều kiện tiên quyết**: workbook định dạng GO ROUTER.
- **Kích hoạt bởi**: `POST /api/templates/preview-workbook`, `POST /api/templates/import-workbook`. **Hai entry point, một service**: nút *Nhập từ Excel* ở màn Template và nút *Nhập Excel Router* ở màn Production Order đi qua cùng một parser/preview — hai đường riêng là hai bộ ngữ nghĩa sẽ trôi khỏi nhau.
- **Luồng chính**:
  1. Parse toàn bộ, **chưa ghi gì**.
  2. Quyết định: Template *dùng lại* (khớp sha256 của bytes) / *cập nhật* (trùng mã, nội dung khác) / *tạo mới*; PO *tạo* / *đã tồn tại* / *không có mã PO*.
  3. Chặn trước khi ghi: quyền, và xác nhận cho việc ghi đè Template.
  4. Ghi Template (+ dòng nối blob↔Template trong **cùng** transaction), rồi tạo PO.
- **Đơn vị thời gian**: đọc **từ chính nhãn** — `giây/s/sec/second`, `phút/min/minute`, `giờ/h/hr/hour`, chấp nhận hoa thường, khoảng trắng và dấu tiếng Việt. Nhãn không nói rõ đơn vị → **dừng kèm sheet + dòng**, không đoán. Từ khoá ngắn (`Setup (min)`) chỉ tính khi ô **có đơn vị trong ngoặc**: cột A có ô ghi trần `SETUP` là nhãn dòng, ngay dưới nó là *Nhân viên Setup*.
- **Số lượng**: `QTY` là số lượng **PO**; `SỐ LƯỢNG` của từng sheet là số lượng **Part** (bội số BOM). Hai thứ khác nhau, không được gộp. File thật: PO 110, còn Part có 110 / 220 / 440.
- **Tổng thời gian dự kiến**: là **số liệu nguồn**, lưu riêng (`expected_total_seconds`), **không** suy lại từ số lượng. File thật có 5 công đoạn cố ý không khớp `qty × cycle` vì chúng mã hoá số **lần thao tác** riêng (ĐÓNG ECU VÀO NAN GỖ: 40 s/sp nhưng tổng 12,2222 h ⇒ 1100 lần, gấp 10 lần QTY). Suy lại là ghi đè định mức thật bằng một phép tính sai.
- **Setup**: `> 0` → tạo OP SETUP liên kết (checkbox xem trước tick sẵn). `0`, `-`, và trống đều **không** tạo, nhưng trạng thái thô được giữ (`setup_source_raw`): `-` là "không áp dụng", `0` là "có khai báo và bằng không".
- **Danh tính Operation**: `operation.id` là canonical. Số OP và tiêu đề **giữ nguyên văn như trên giấy** (`source_op_no`, `source_title`); mã nội bộ được sinh duy nhất. File thật có **10 chỗ** hai công đoạn khác nhau cùng mang một số (OPERATION # 02 vừa là CHAMFER LỖ vừa là LÀM NGUỘI) — **nhập đủ cả 112**, mỗi chỗ là một cảnh báo, không từ chối file và không sửa số của khách.
- **Idempotent**: nhập lại **đúng file** (khớp sha256) là no-op sạch, **không báo lỗi**, kể cả khi PO đã tồn tại. PO đã tồn tại → **dừng**, không ghi đè dữ liệu vận hành. Trùng mã Template mà nội dung khác → **đòi xác nhận**, kèm số PO đã dựng từ Template đó.
- **Trường vận hành** (`Ngày/Tháng/Năm`, `Nhân viên Setup/SX/QC`, `Hàng đạt`, `Hàng lỗi`, `Tổng số lượng sản xuất`, xác nhận): **không** tạo dữ liệu thực tế giả khi nhập. MESFlow thu thập qua Session/QC/duyệt.
- **Màn xem trước — ba mục bắt buộc**: (1) *Sẽ import vào MESFlow*; (2) *Thông tin Excel có nhưng MESFlow chưa dùng trực tiếp* — kèm sheet/ô/giá trị thô/lý do; (3) *Cảnh báo cần xử lý*. Không mục nào được rỗng một cách im lặng.
- **Lỗi**: `TEMPLATE_PERMISSION_REQUIRED`, `PO_PERMISSION_REQUIRED`, `TEMPLATE_UPDATE_NEEDS_CONFIRM`, `PO_ALREADY_EXISTS` → HTTP `409` kèm `reason` và `detail`.
- **Nguyên tử**: Template (+ dòng nối blob) trong một transaction; `instantiate()` dựng PO + Part + Operation + SETUP trong một transaction của nó. Hỏng ở bước PO để lại một Template **không có PO** — trạng thái hợp lệ, và vì danh tính là sha256 nên thử lại sẽ dùng lại Template rồi tạo tiếp PO.
- **Liên quan**: REQ-TPL-005, REQ-TPL-006 (xuất Router kèm QR), REQ-KIOSK-012, `reports/ROUTER_IMPORT_FIELD_AUDIT_6126_20260912.md`.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (đơn vị lạ, số âm, chữ), boundary (trùng số OP, sheet không có block, sheet không có mã bản vẽ), RBAC, idempotency, migration-over-old-data.

### REQ-TPL-008 — Xuất Router: ô `QRCODE` quyết định chỗ dán tem

- **Module**: Template / Import-Export · Production Order
- **Mục đích**: Từ trước tới nay hệ thống **đoán** chỗ dán tem — một làn trống bên phải vùng dữ liệu. Đoán như thế an toàn nhưng vẫn là đoán: phần mềm chưa bao giờ nhìn thấy tờ giấy in ra, còn người vẽ biểu mẫu thì có. Template Router thế hệ sau chừa sẵn trong mỗi block Operation một ô ghi đúng chữ `QRCODE`, và hệ thống dán tem của ĐÚNG Operation ấy vào đúng ô đó. Một mẫu giấy mới khi đó **không cần sửa code**.
- **Tác nhân**: admin, manager.
- **Điều kiện trước**: PO được tạo từ một workbook Router đã nhập và file gốc vẫn còn trong kho (REQ-TPL-006).
- **Kích hoạt bởi**: `GET /api/production-orders/<id>/router.xlsx`, `GET /api/production-orders/<id>/router-labels`.
- **Có marker hay không là thuộc tính của CẢ WORKBOOK, không phải của từng ô**:
  - workbook **không có ô `QRCODE` nào** → biểu mẫu cũ → giữ nguyên cách đặt làn trống của REQ-TPL-006, nhưng phải **nói ra**: `marker_mode: "NONE"` kèm cảnh báo ở `/router-labels`, và header `X-MESFlow-Router-Marker-Mode` khi tải file. Biểu mẫu xưởng đang dùng thuộc loại này và phải tiếp tục xuất được.
  - workbook **có ít nhất một ô `QRCODE`** → biểu mẫu có marker → **mọi** tem OP và SETUP đều phải có ô của mình. Thiếu một ô là `409 MISSING_MARKER` kèm sheet, dòng tiêu đề block, Operation và loại tem. **Không rơi về làn tự đoán.** Hỏi câu đó theo TỪNG tem thì một biểu mẫu chừa sót vài ô sẽ lặng lẽ thả những tem ấy vào một cột do phần mềm chọn — file vẫn xuất ra, số tem vẫn đủ, và cái sai chỉ lộ khi có người cầm tờ giấy.
- **Marker thuộc về Operation nào**: theo block chứa nó. Marker nằm trong **vùng SETUP** của block — từ nhãn `Thời gian Setup` tới ngay trước nhãn thời gian gia công — là tem **SETUP**, không phải tem của OP cha. Marker **mồ côi** (không nằm trong block nào) hoặc **hai marker cùng loại** trong một block **chặn cả lần xuất**, kèm sheet + ô + lý do: đoán ở đây nghĩa là dán tem của công đoạn này lên ô của công đoạn khác, và cái sai đó chỉ lộ ra khi thợ quét nhầm việc. Toàn bộ marker được quét **trước** khi dán bất cứ thứ gì, nên biểu mẫu hỏng thì hỏng cả lần xuất chứ không dán được nửa chừng.
- **Nhãn trên biểu mẫu thật là công thức**: chỉ block đầu của tờ đầu ghi `Thời gian Setup` / `Thời gian gia công / sản phẩm` bằng chữ; mọi block sau nhắc lại bằng `=$L$10`, các tờ khác nhắc lại bằng công thức liên sheet. Vì vậy việc phân loại marker đọc nhãn từ **giá trị Excel đã cache** (mở thêm một bản `data_only` của chính file đó), chỉ khi không có cache mới quay về bản giữ công thức. Không có bước này thì mọi marker trên biểu mẫu thật đều bị xếp là OP, hai marker trong một block đụng nhau, và biểu mẫu thật có marker **không xuất được**.
- **Tem được thu vừa và căn giữa trong vùng marker**: vùng là chính ô marker, hoặc cả merged range chứa nó. Bề rộng cột (số ký tự) và chiều cao dòng (point) được đổi ra pixel, tem làm vuông cạnh `min(rộng, cao) − 2×3 px` rồi căn giữa bằng `OneCellAnchor`. Chỉ neo thôi là chưa đủ — đó chính là lỗi P0: ảnh giữ nguyên cỡ gốc ~75×89 px trong ô ~64×20 px, tràn qua bốn dòng, nên mở file xuất ra thì tem **không** nằm trong ô `QRCODE`.
- **Vùng quá nhỏ được báo lại, không im lặng chấp nhận**: dưới 48 px tem vẫn được dán nhưng mang `too_small: true` kèm `size_px`. Dòng của biểu mẫu này cao 30 pt (~40 px), nên ô `QRCODE` cao một dòng chỉ cho ra tem ~34 px — template thế hệ sau nên gộp một ô QR cao nhiều dòng.
- **Ô marker là chỗ DUY NHẤT được đổi nội dung**: chữ `QRCODE` là chữ đặt chỗ nên bị xoá, để nguyên thì nó in ra nằm dưới tem. Marker **thừa** cũng bị xoá chữ (ô chừa cho tem SETUP ở block mà Operation không khai báo setup — biểu mẫu thật có 65 ô như vậy) nhưng **không** dán gì vào đó, vì công đoạn không set máy thì không được bịa ra tem SETUP. Mọi thứ còn lại — merge, bề rộng cột, chiều cao dòng, print area, page setup, công thức, style, mọi ô khác, ảnh của khách — y nguyên.
- **Lỗi**: `MARKER_OUTSIDE_BLOCK`, `DUPLICATE_MARKER`, `MISSING_MARKER` → HTTP `409` kèm `sheet`, `cell`, `operation`, `reason`.
- **Liên quan**: REQ-TPL-006, REQ-TPL-007.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (marker mồ côi / trùng / thiếu), boundary (merged range, vùng quá nhỏ, marker thừa), so khớp fidelity nguồn-với-xuất trên chính biểu mẫu 44 sheet của xưởng.

## 15.6 Nhân viên (`REQ-EMP-*`)

### REQ-EMP-001 — Tạo/sửa một Nhân viên

- **Mô-đun**: Nhân viên
- **Mục đích**: Duy trì danh sách nhân viên mà session kiosk được ghi nhận dựa vào.
- **Đối tượng thực hiện**: admin, manager.
- **Điều kiện tiên quyết**: không có cho tạo.
- **Đầu vào**: `{employee_no, name, department?, position?, employment_status?, qr, birth_date?, hometown?, phone?, identity_number?, identity_issue_date?, current_address?, start_date?, end_date?, contract_1?, contract_2?}` — danh sách field đầy đủ ở §4.5.
- **Kích hoạt bởi**: `POST /<resource=employees>` (tạo), `PATCH /<resource=employees>/<id>` (sửa).
- **Luồng chính**: 1) `employee_no` tự động viết hoa. 2) `employment_status` mặc định `"Đang làm"` nếu bỏ trống. 3) `active` được tính toán, không nhận trực tiếp làm đầu vào: `active = (employment_status != "Đã nghỉ")`. 4) field ngày dạng chuỗi rỗng được ép về `NULL`.
- **Kết quả mong đợi**: `200` kèm dòng đã lưu, `active` phản ánh giá trị đã tính.
- **Chuyển trạng thái**: N/A (không phải entity có state ngoài active/inactive).
- **Kiểm tra hợp lệ**: `employee_no` và `qr` unique; các field khác là văn bản tự do.
- **Lỗi**: trùng `employee_no`/`qr` → xung đột.
- **Ranh giới**: gửi trực tiếp `active: false` trong khi `employment_status` vẫn `"Đang làm"` — quy tắc tính toán phải thắng, tức `active` vẫn ra `true` bất kể field `active` trực tiếp gửi lên (đây là một bẫy thật, kiểm thử được cụ thể).
- **Quyền**: admin, manager ghi; mọi role có `employees.view` (cả 6 role, §3.2) đọc.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt.
- **Liên quan**: REQ-SESS-001 (nhân viên inactive không start được session).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary (bẫy active-được-tính), RBAC.

### REQ-EMP-002 — Nhân viên inactive không start được session

- **Mô-đun**: Nhân viên / Session
- **Mục đích**: Chặn việc ghi nhận công việc dưới tên một nhân viên đã nghỉ việc.
- **Đối tượng thực hiện**: hệ thống tự thực thi, kích hoạt bởi bất kỳ hành động start nào từ kiosk/web.
- **Điều kiện tiên quyết**: một nhân viên có `active=false` (tức `employment_status="Đã nghỉ"`).
- **Đầu vào**: `employee_id` của nhân viên inactive, trong lệnh gọi start session.
- **Kích hoạt bởi**: `POST /work-sessions/start` (hoặc đường quét OP tương đương của Kiosk v2).
- **Luồng chính**: 1) tra nhân viên kiểm tra `active` trước khi tiếp tục. 2) từ chối ngay lập tức, trước khi bất kỳ kiểm tra phía Operation nào chạy.
- **Kết quả mong đợi**: bị từ chối, không tạo dòng session nào.
- **Chuyển trạng thái**: không có (bị chặn trước khi có bất kỳ thay đổi trạng thái nào).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: `RepositoryError`, "employee inactive or missing" (cùng thông báo dù nhân viên inactive hay id đơn giản không tồn tại — không tiết lộ là trường hợp nào).
- **Ranh giới**: một nhân viên vừa bị đổi `employment_status` thành `"Đã nghỉ"` giữa lúc đang có session `OPEN` — start một session **mới** bị chặn, nhưng session đang mở hiện có không bị đụng tới bởi kiểm tra này (không tự động bị đóng).
- **Quyền**: N/A (quy tắc hệ thống, không phải kiểm tra role).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A cho bản thân việc từ chối.
- **Liên quan**: REQ-SESS-001, REQ-EMP-001.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: negative, boundary.

### REQ-EMP-003 — Sinh/in nhãn QR

- **Mô-đun**: Nhân viên / QR
- **Mục đích**: Tạo danh tính QR để in, phục vụ quét tại kiosk.
- **Đối tượng thực hiện**: mọi role có `qr.view` (cả 6 role, §3.2).
- **Điều kiện tiên quyết**: nhân viên tồn tại.
- **Đầu vào**: filter/lựa chọn nhân viên nào cần in.
- **Kích hoạt bởi**: `GET /qr-labels`, `GET /qr-image`.
- **Luồng chính**: 1) sinh payload QR cho mỗi nhân viên theo dạng `WF|EMP|<key>` (định dạng dây §7.2 — cùng định dạng Kiosk v2 parse). 2) render thành nhãn in được.
- **Kết quả mong đợi**: `200` kèm dữ liệu nhãn/ảnh.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: chưa xác nhận N/A.
- **Ranh giới**: một nhân viên không có giá trị `qr` — xác nhận liệu điều này có khả thi không, khi `qr` là `NOT NULL unique` ở mức schema (§4.5) — có khả năng luôn được điền lúc tạo; test rằng luồng tạo thực sự ép điều này chứ không phải chỉ giả định.
- **Quyền**: cả 6 role (`qr.view` được cấp toàn bộ, §3.2).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: §7.2 (định dạng dây QR).
- **Độ ưu tiên**: P2.
- **Khía cạnh kiểm thử**: positive, boundary.

### REQ-QR-001 — Payload in ra trên nhãn QR Operation phải quét được và nói đúng Operation

- **Mô-đun**: Danh mục QR (`qr-print`) / Operation
- **Mục đích**: Một nhãn VỪA IN không được mang mã đã chết, và không được mang
  payload mà chính bộ giải mã sẽ từ chối.
- **Đối tượng thực hiện**: mọi role có `qr.view` (§3.2).
- **Điều kiện tiên quyết**: Operation tồn tại.
- **Đầu vào**: `GET /api/qr-labels?type=OPERATION` (kèm `production_order_id`,
  `active_only`, `q`, `limit`).
- **Luồng chính**: với mỗi Operation, chữ in ra là **display key**
  `<part>-<mã>` (mã Operation chỉ unique trong phạm vi Part), còn `qr_payload`
  theo đúng bốn nhánh dưới đây.
- **Kết quả mong đợi** — `qr_payload` được quyết định như sau, theo thứ tự:
  1. `operations.qr` rỗng → `WF|OPID|<id>`;
  2. `operations.qr` là tem cũ `WF|OP|<X>` và `X` **khác** `operations.code`
     hiện tại (tức Operation đã được đổi mã) → `WF|OPID|<id>`;
  3. `operations.qr` là tem cũ `WF|OP|<X>` và `X` đang là `code` của **một
     Operation khác** (mơ hồ chéo cột) → `WF|OPID|<id>`;
  4. còn lại → giữ nguyên `operations.qr` (kể cả `WF|OPID|…` lẫn payload tự
     đặt), để in lại một nhãn bình thường ra đúng chuỗi đang dán ngoài xưởng.
- **Kiểm tra hợp lệ**: payload in ra luôn phải giải được về **đúng một**
  Operation qua bộ giải mã chung (§7.2). Không nhánh nào được in ra một chuỗi
  mà bộ giải mã từ chối.
- **Ranh giới**:
  - Operation đã đổi mã → nhãn mới dùng id; tem CŨ đã in vẫn quét được, vì
    `operations.qr` **cố ý không bị viết lại** khi đổi mã.
  - Nhãn SETUP vốn đã dùng `WF|OPID|<id>` → không đổi.
  - Bàn SỬA HÀNG (`REWORK`) không nằm trong danh mục khi `active_only=1`.
- **Lỗi**: N/A (đường đọc).
- **Quyền**: `qr.view`.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: §7.2 (định dạng dây QR); `docs/architecture/OPERATION_IDENTITY.md`
  (vì sao `operations.qr` không được đồng bộ lại khi đổi mã).
- **Độ ưu tiên**: P1 — in ra một nhãn không quét được là chặn đứng công đoạn
  tại xưởng.
- **Khía cạnh kiểm thử**: positive, boundary, negative.
- **Ghi chú cho tester**: ca 2 và 3 KHÔNG dựng được bằng cách thêm hai Operation
  cùng mã — `operations_code_key` là unique toàn cục nên chặn. Phải dựng bằng
  ĐỔI TÊN: tạo OP mã `X`, đổi mã nó thành `X-OLD` (lúc này `qr` vẫn là
  `WF|OP|X`), rồi tạo OP khác mang mã `X`.

## 15.7 Phiên làm việc (`REQ-SESS-*`)

Chi tiết quy tắc nghiệp vụ đầy đủ nằm ở §6 (Vòng đời Session) và §5.1
(state machine) — mỗi yêu cầu dưới đây là điểm-vào (entry point) để
sinh testcase từ chi tiết đó, không phải bản sao của nó.

### REQ-SESS-001 — Start một session

- **Mô-đun**: Session
- **Mục đích**: Bắt đầu công việc có tính giờ, quy trách nhiệm được, của một nhân viên trên một Operation.
- **Đối tượng thực hiện**: hệ thống kích hoạt bởi Kiosk (v1/v2) hoặc một caller web đã xác thực có năng lực start session (lệnh gọi kiosk dùng xác thực thiết bị/token, không phải role — xem §7).
- **Điều kiện tiên quyết**: danh sách đầy đủ ở §6.1 (nhân viên active, PO `IN_PROGRESS`, nguồn dòng vật tư đã start nếu áp dụng, predecessor tồn tại nếu áp dụng, sẵn sàng điều phối, nhân viên không có session `OPEN` nào khác, không trùng thời gian).
- **Đầu vào**: `{employee_id, operation_id, station_id?, device_uuid?, request_id, occurred_at?}`.
- **Kích hoạt bởi**: `POST /work-sessions/start`, hoặc quét `OP` của Kiosk v2 khi đang ở trạng thái `WAIT_OPERATION` (§7.2).
- **Luồng chính**: §6.1, các bước 1–7 theo đúng thứ tự — test case âm của từng điều kiện tiên quyết độc lập, không chỉ happy path đầy đủ.
- **Kết quả mong đợi**: dòng `work_sessions` mới, `status=OPEN`; trạng thái Operation tính lại theo §5.2 (thường → `IN_PROGRESS`).
- **Chuyển trạng thái**: (chưa có session) → `OPEN`; trạng thái Operation theo quy tắc #2 ở §5.2.
- **Kiểm tra hợp lệ**: `request_id` bắt buộc và không rỗng.
- **Lỗi**: xem danh sách có thứ tự ở §6.1 — mỗi điều kiện tiên quyết có thông báo chính xác riêng, đã tái hiện ở đó.
- **Ranh giới**: một nhân viên **đã có đúng một** session `OPEN` cố start thêm session thứ hai — phải thất bại (unique index ép ở DB theo §4.4, không chỉ logic ứng dụng — xác minh bằng cách thử bypass kiểm tra ứng dụng nếu test harness cho phép truy cập DB trực tiếp, để xác nhận chính bản thân ràng buộc DB, không chỉ kiểm tra ở mức app).
- **Quyền**: N/A tại chính lệnh gọi này (kiosk dùng xác thực thiết bị); route web tương đương yêu cầu session đã xác thực.
- **Đồng thời**: gọi lại đúng `request_id` → cùng response, `idempotent_replay:true`, 0 dòng mới (NFR-001). Hai lệnh start đồng thời cho cùng nhân viên — unique index của DB đảm bảo chỉ một cái thắng.
- **Nhật ký kiểm toán**: dòng audit `SESSION_STARTED` + domain event, cùng transaction với việc insert.
- **Liên quan**: §6.1, §5.1, REQ-EMP-002, REQ-PO-002.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative (mọi điều kiện tiên quyết), boundary, concurrency, idempotency, chuyển trạng thái.

### REQ-SESS-002 — Finish một session

- **Mô-đun**: Session
- **Mục đích**: Đóng một khối công việc kèm số liệu đạt/lỗi/sửa cuối cùng.
- **Đối tượng thực hiện**: giống REQ-SESS-001 (thiết bị kiosk hoặc caller web đã xác thực).
- **Điều kiện tiên quyết**: session mục tiêu tồn tại và đang `OPEN`.
- **Đầu vào**: `{request_id, good_qty?, defect_qty?, rework_qty?, note?, occurred_at?}`.
- **Kích hoạt bởi**: `POST /work-sessions/<id>/finish`, hoặc sự kiện `QUANTITY_SUBMITTED` của Kiosk v2.
- **Luồng chính**: đầy đủ ở §6.2.
- **Kết quả mong đợi**: `status=CLOSED`, `quantity_confirmed=TRUE`, số liệu được ghi nhận; trạng thái Operation tính lại.
- **Chuyển trạng thái**: `OPEN → CLOSED` (đường thủ công, nhánh trái §5.1).
- **Kiểm tra hợp lệ**: số liệu được clamp ≥0; `rework_qty ≤ defect_qty` (nếu không → `ValueError`).
- **Lỗi**: session đã `CLOSED` → `409`, "session already closed"; thiếu vật tư dòng vào → `409` nêu rõ số lượng còn lại chính xác (công thức §8, tham chiếu chéo trong §6.2); trùng thời gian → bị từ chối.
- **Ranh giới**: `rework_qty` bằng chính xác `defect_qty` phải thành công; `rework_qty = defect_qty + 1` phải thất bại.
- **Quyền**: N/A tại chính lệnh gọi này (xem REQ-SESS-001).
- **Đồng thời**: cùng đảm bảo idempotency theo `request_id` như start.
- **Nhật ký kiểm toán**: dòng audit `SESSION_FINISHED` + một domain event cho mỗi loại quantity-movement được ghi, cùng transaction.
- **Liên quan**: §6.2, BR-005/BR-006 (quy tắc số lượng), REQ-EXC-001 (`ZERO_QUANTITY_LONG` nếu 0/0 sau >4h).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary, concurrency, idempotency, chuyển trạng thái.

### REQ-SESS-003 — Finish hàng loạt (atomic)

- **Mô-đun**: Session
- **Mục đích**: Đóng nhiều session như một thao tác tất-cả-hoặc-không-gì.
- **Đối tượng thực hiện**: cùng caller như finish.
- **Điều kiện tiên quyết**: mọi session mục tiêu hiện đang `OPEN`.
- **Đầu vào**: mảng cặp `(session_id, data)`, mỗi cặp có hình dạng như đầu vào của REQ-SESS-002.
- **Kích hoạt bởi**: `POST /session/group/finish`.
- **Luồng chính**: §6.3 — một transaction dùng chung cho cả mảng.
- **Kết quả mong đợi**: mảng response từng phần tử theo đúng thứ tự đầu vào, tất cả đều thành công.
- **Chuyển trạng thái**: mọi session mục tiêu `OPEN → CLOSED` cùng lúc, hoặc không cái nào.
- **Kiểm tra hợp lệ**: cùng quy tắc từng phần tử như REQ-SESS-002.
- **Lỗi**: **phần tử đầu tiên thất bại rollback toàn bộ batch** — một batch 5 phần tử mà phần tử 3 fail phải để cả 5 session vẫn `OPEN`, không phải 2 đóng + 3 treo.
- **Ranh giới**: batch đúng 1 phần tử hành xử y hệt một lệnh finish đơn; mảng rỗng — xác nhận hành vi (có thể là no-op `200`, xác minh thay vì giả định).
- **Quyền**: N/A tại chính lệnh gọi này.
- **Đồng thời**: cả batch là một transaction — không thể có race commit-một-phần theo cấu trúc.
- **Nhật ký kiểm toán**: một `SESSION_FINISHED` (+ movement event) cho mỗi phần tử đóng thành công, trong cùng transaction.
- **Liên quan**: REQ-SESS-002.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (chứng minh rollback), boundary.

### REQ-SESS-004 — Sửa số lượng bởi supervisor (adjust)

- **Mô-đun**: Session
- **Mục đích**: Cho phép supervisor/admin sửa số liệu sai sau khi sự việc đã xảy ra, kèm lý do bắt buộc và audit trail đầy đủ.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: session tồn tại (có thể `OPEN` hoặc `CLOSED`).
- **Đầu vào**: `{good_qty?, defect_qty?, rework_qty?, reason, request_id?}` — `reason` **bắt buộc**.
- **Kích hoạt bởi**: `POST /supervisor/sessions/<id>/adjust`.
- **Luồng chính**: đầy đủ ở §6.5.
- **Kết quả mong đợi**: `200` kèm bản ghi adjustment (cũ/mới cho mỗi field số lượng) và session đã cập nhật.
- **Chuyển trạng thái**: `quantity_confirmed → TRUE` vô điều kiện (bất kể giá trị trước đó) — đây là hiệu ứng trạng thái chính của hành động này, khác với bản thân `status`.
- **Kiểm tra hợp lệ**: `reason` không rỗng (nếu không → `ValueError`, "reason required"); `rework_qty ≤ defect_qty` (cùng quy tắc như finish).
- **Lỗi**: reason rỗng → `ValueError`; rework vượt quá → `ValueError`.
- **Ranh giới**: sửa một session **auto-close, chưa xác nhận** (`quantity_confirmed=FALSE`) là trường hợp thực tế chính yếu mà tính năng này tồn tại để xử lý — xác nhận nó chuyển thành `TRUE` sau đó (đường xử lý case `AUTO_CLOSED_UNCONFIRMED` ở §6.4/§9.1).
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: `request_id` tùy chọn cho cùng đảm bảo idempotent-replay như start/finish.
- **Nhật ký kiểm toán**: dòng `operation_adjustments` (cũ/mới cho good/defect/rework, `reason`, `adjusted_by`) + domain event `VALUE_CHANGED`, cùng transaction.
- **Liên quan**: §6.5, §6.4 (hành trình auto-close→sửa), REQ-SESS-002.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC, chuyển trạng thái (cờ confirmed), audit.

### REQ-SESS-005 — Sửa toàn bộ session (optimistic concurrency)

- **Mô-đun**: Session
- **Mục đích**: Sửa phạm vi rộng hơn adjust-chỉ-số-lượng, có bảo vệ chống ghi đè cũ (stale write).
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: session tồn tại.
- **Đầu vào**: các field session sửa được + `expected_updated_at` tùy chọn.
- **Kích hoạt bởi**: `PATCH /supervisor/sessions/<id>`.
- **Luồng chính**: §6.6.
- **Kết quả mong đợi**: `200` kèm session đã cập nhật khi thành công.
- **Chuyển trạng thái**: bất kỳ field nào đã đổi.
- **Kiểm tra hợp lệ**: nếu `expected_updated_at` được gửi và không khớp `updated_at` thực tế hiện tại của dòng, từ chối.
- **Lỗi**: không khớp → xung đột (ai đó đã sửa trước) — **không được** âm thầm ghi đè.
- **Ranh giới**: hai supervisor cùng load một session, một người lưu trước, lưu của người thứ hai (với `expected_updated_at` giờ đã cũ) phải bị từ chối, không được âm thầm áp dụng đè lên lưu đầu.
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: đây là cơ chế đồng thời chính cần test — một race 2-actor thật, không phải một request bị retry bởi 1 actor.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt so với hình dạng audit của `adjust` — xác minh chính xác tên hành động audit mà route cụ thể này ghi.
- **Liên quan**: §6.6, REQ-SESS-004.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC, concurrency.

### REQ-SESS-006 — Chuyển Operation ("giao nhầm Operation")

- **Mô-đun**: Session
- **Mục đích**: Sửa một session bị lỡ ghi nhận nhầm Operation.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: session tồn tại; Operation đích tồn tại.
- **Đầu vào**: `{new_operation_id, reason?}`.
- **Kích hoạt bởi**: `POST /supervisor/sessions/<id>/transfer-operation`.
- **Luồng chính**: §6.7 — gán lại `operation_id`, tính lại trạng thái cả Operation cũ lẫn mới.
- **Kết quả mong đợi**: `200` với session giờ trỏ tới Operation mới.
- **Chuyển trạng thái**: `operation_id` của session đổi; `status` của cả Operation cũ và mới tính lại theo §5.2.
- **Kiểm tra hợp lệ**: chưa xác nhận N/A ngoài việc Operation đích tồn tại.
- **Lỗi**: chưa xác nhận N/A riêng biệt.
- **Ranh giới**: chuyển sang **chính Operation** nó đang thuộc về — xác nhận đây là no-op vô hại hay bị từ chối tường minh (xác minh thay vì giả định theo hướng nào).
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: ghi lại Operation trước/sau trên dòng audit.
- **Liên quan**: §6.7, JOURNEY (§18) "giao nhầm Operation."
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC, audit.

### REQ-SESS-007 — Loại trừ / khôi phục một session khỏi báo cáo

- **Mô-đun**: Session
- **Mục đích**: Cho phép supervisor đánh dấu dữ liệu của một session là không-tính (ví dụ quét trùng/test) mà không xóa nó.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: exclude — session chưa bị loại trừ; restore — session hiện đang bị loại trừ.
- **Đầu vào**: `{reason}` — bắt buộc cho cả hai chiều.
- **Kích hoạt bởi**: `POST /supervisor/sessions/<id>/exclude`, `.../restore`.
- **Luồng chính**: §6.8.
- **Kết quả mong đợi**: `200`; `excluded_from_reports` đảo giá trị; `status` của session không đổi, dòng không bao giờ bị xóa.
- **Chuyển trạng thái**: `excluded_from_reports: FALSE→TRUE` (exclude) hoặc `TRUE→FALSE` (restore); độc lập với `status`.
- **Kiểm tra hợp lệ**: `reason` bắt buộc cho cả hai chiều.
- **Lỗi**: exclude một session đã bị loại trừ → `409`, "Session đã được loại khỏi báo cáo"; restore một session chưa bị loại trừ → `409`, "Session hiện không bị loại khỏi báo cáo".
- **Ranh giới**: exclude → restore → exclude lại theo trình tự phải mỗi lần đều thành công (không có khóa một-chiều vĩnh viễn).
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: domain event `SESSION_EXCLUDED`/`SESSION_RESTORED` kèm lý do.
- **Liên quan**: §6.8, BR-010 (§16), REQ-PROD-001 (session bị loại trừ biến mất khỏi KPI).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (exclude/restore kép), boundary, RBAC, audit.

## 15.8 Kiosk (`REQ-KIOSK-*`)

Luồng làm việc đầu-cuối đầy đủ với mọi nhánh nằm ở §7 — các yêu cầu
dưới đây là điểm-vào để sinh testcase từ đó.

### REQ-KIOSK-001 — Kiosk v1 quét/start/finish (trình duyệt)

- **Mô-đun**: Kiosk v1
- **Mục đích**: Luồng kiosk trên trình duyệt, thân thiện cho thủ công/demo.
- **Đối tượng thực hiện**: không kiểm tra role và **không yêu cầu đăng nhập
  tài khoản web** — Kiosk web là bề mặt vận hành công khai (§7.1). Người thao
  tác được nhận diện bằng thẻ/QR nhân viên họ quét, không bao giờ bằng phiên
  đăng nhập trình duyệt.
- **Điều kiện tiên quyết**: tồn tại giá trị QR nhân viên/Operation hợp lệ.
  KHÔNG phải điều kiện tiên quyết: trình duyệt đã đăng nhập, cookie phiên,
  hay token thiết bị.
- **Đầu vào**: `{qr}` mỗi lần quét; đầu vào start/finish giống hệt REQ-SESS-001/002.
- **Kích hoạt bởi**: `POST /api/kiosk-web/scan`, `/start`, `/finish/<id>`.
- **Luồng chính**: bảng 3 bước ở §7.1.
- **Kết quả mong đợi**: cùng kết quả vòng đời session như route web session, tiếp cận qua các endpoint hình dạng kiosk.
- **Chuyển trạng thái**: giống hệt REQ-SESS-001/002.
- **Vòng đời giao diện**: sau khi finish thành công, màn hình trình duyệt giữ kết quả 15 giây rồi tự reset về màn chờ quét thẻ nhân viên; lượt mới bắt đầu trong cửa sổ đó huỷ lần reset đang chờ; submit thất bại/chưa chắc chắn thì không reset gì và không hẹn giờ (bảng vòng đời màn hình ở §7.1).
- **Kiểm tra hợp lệ**: `qr` bắt buộc và không rỗng cho scan.
- **Lỗi**: `qr` rỗng → `400 QR_REQUIRED`, `error_code SCN-001`, "Chưa nhận được mã quét", gợi ý hành động "Kiểm tra nguồn và dây máy quét, rồi quét lại."; mọi lỗi phía sau giống hệt REQ-SESS-001/002.
- **Ranh giới**: giống REQ-SESS-001/002 (đây là cùng logic nghiệp vụ, tiếp cận qua một cửa khác).
- **Quyền**: N/A (không gate role, và không gate đăng nhập, trên luồng này).
  Trang không được chuyển hướng về `/login` hay hiện modal đăng nhập với
  trình duyệt ẩn danh; tải lại trang sau khi cookie hết hạn vẫn phải ở Kiosk
  và chạy bình thường. Phạm vi đúng bằng bảng ở §7.1 — không mở thêm bất kỳ
  API quản trị nào.
- **Đồng thời**: cùng đảm bảo idempotency như REQ-SESS-001/002 — cơ chế khử
  trùng theo `request_id` nằm ở repository, không phụ thuộc việc người gọi có
  ẩn danh hay không.
- **Nhật ký kiểm toán**: giống REQ-SESS-001/002. `action_logs` ghi actor rỗng
  cho một lời gọi kiosk ẩn danh; actor của bản ghi nghiệp vụ là nhân viên đã
  quét thẻ — đó mới là danh tính có ý nghĩa với sản xuất.
- **Bảng mô phỏng máy quét**: `#demo-panel` trên `/kiosk` chạy ĐÚNG luồng này,
  không phải luồng giả — nó bơm chuỗi QR vào cùng hàm `scan()` mà súng quét bơm
  vào, và ghi `work_sessions` thật. Danh sách trong bảng do
  `GET /api/kiosk-web/demo-data` cung cấp và endpoint đó vẫn chỉ dành cho tài
  khoản đã đăng nhập (nó mang QR thẻ của mọi nhân viên); còn scan/start/finish
  mà bảng thực hiện chính là các lời gọi công khai như một trạm thật. Ràng buộc
  đầy đủ — thứ gì bảng chào mời thì sau khi start phải nhìn thấy được trên màn
  hình điều hành — ở REQ-KIOSK-014.
- **Liên quan**: §7.1, REQ-SESS-001/002, REQ-KIOSK-010 (bảng điều hành — màn
  hình KHÁC, vẫn yêu cầu đăng nhập), REQ-KIOSK-014 (quét thành công thì phải
  thành một task nhìn thấy được).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary.

### REQ-KIOSK-002 — State machine thiết bị Kiosk v2 (giao thức ESP32)

- **Mô-đun**: Kiosk v2
- **Mục đích**: Giao thức kiosk hướng phần cứng thật, một thiết bị dùng chung phục vụ tuần tự nhiều nhân viên.
- **Đối tượng thực hiện**: thiết bị đã xác thực (token riêng từng thiết bị), không phải role người dùng.
- **Điều kiện tiên quyết**: thiết bị đã đăng ký và không ở `DEVICE_DISABLED`/`MAINTENANCE`.
- **Đầu vào**: các sự kiện — `SCAN {raw}`, `FINISH_REQUESTED`, `QUANTITY_SUBMITTED {...}`, `CANCEL_REQUESTED`, mỗi cái mang một `event_id` riêng.
- **Kích hoạt bởi**: `POST /api/kiosk/v2/events`.
- **Luồng chính**: bảng chuyển trạng thái đầy đủ ở §7.2 — mỗi dòng phải là một testcase riêng, cả chuyển trạng thái được phép lẫn việc từ chối đã liệt kê tường minh của nó.
- **Kết quả mong đợi**: trạng thái projection thiết bị mới + (nếu áp dụng) một session thật được tạo/finish theo quy tắc REQ-SESS-001/002.
- **Chuyển trạng thái**: toàn bộ bảng ở §7.2.
- **Kiểm tra hợp lệ**: QR phải parse được thành `WF|EMP|<key>` hoặc `WF|OP|<key>` (§7.2); bất kỳ gì khác → không parse được, bị từ chối.
- **Lỗi**: `STATE_INVALID_TRANSITION`, `OPERATION_NOT_WORKABLE`, `EMPLOYEE_NOT_FOUND`, `OPERATION_NOT_FOUND`, `DEVICE_NOT_ALLOWED`, `SESSION_NOT_OPEN` — mỗi cái có điều kiện kích hoạt riêng ở §7.2/§11.2.
- **Ranh giới**: một lần quét `EMP` cho một nhân viên đang có session mở **trên một thiết bị khác** với thiết bị đang quét — quy tắc resolve-tươi-mới (§7.2) nghĩa là nó vẫn phải đi tới `QUANTITY_INPUT` trên **thiết bị này**, chứng minh trạng thái thiết bị là theo-từng-thiết-bị, không dính theo-nhân-viên.
- **Quyền**: N/A (xác thực bằng token thiết bị, không theo role).
- **Đồng thời**: idempotent theo `(device_id, event_id)` — một sự kiện trùng/gọi lại không được áp dụng hai lần.
- **Nhật ký kiểm toán**: mỗi hành động scan/session thành công ghi dòng sự kiện kiosk `SCAN_EMPLOYEE`/`SCAN_OPERATION`/v.v. riêng.
- **Liên quan**: §7.2 đầy đủ, REQ-SESS-001/002.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative (mọi dòng bị từ chối), boundary, concurrency, chuyển trạng thái (mọi dòng bảng).

### REQ-KIOSK-003 — Tính đúng đắn của kiosk dùng chung (nhiều nhân viên nối tiếp)

- **Mô-đun**: Kiosk v2
- **Mục đích**: Chứng minh một thiết bị kiosk vật lý có thể phục vụ nhân viên A, rồi B, rồi C theo trình tự, mỗi lần quét thẻ sau đó của một nhân viên chỉ resolve tới đúng session mở của họ, không bao giờ tới session của nhân viên khác hay trạng thái thiết bị còn sót lại từ trước.
- **Đối tượng thực hiện**: thiết bị (nhiều nhân viên dùng lần lượt).
- **Điều kiện tiên quyết**: nhân viên A, B, C đều tồn tại và active; có ít nhất một Operation thao tác được.
- **Đầu vào**: chuỗi quét tuần tự: A(EMP)→A(OP, start một session)→B(EMP)→B(OP, start một session)→C(EMP)→C(OP, start một session).
- **Kích hoạt bởi**: chuỗi lệnh gọi `POST /api/kiosk/v2/events` trên **cùng một** `device_id`.
- **Luồng chính**: sau mỗi lần quét OP của một nhân viên, thiết bị reset về `WAIT_EMPLOYEE` (§7.2) — lượt quét ngay sau đó được đánh giá hoàn toàn mới dựa trên bất kỳ nhân viên nào vừa quét, không bao giờ bị ảnh hưởng bởi session còn mở của nhân viên trước.
- **Kết quả mong đợi**: tồn tại 3 session `OPEN` độc lập (mỗi nhân viên một cái), tất cả trên cùng `device_uuid`/`station_id`; lần quét `EMP` sau đó của mỗi nhân viên trên cùng thiết bị này set `employee_id`/`work_session_id` của thiết bị thành **đúng session của chính họ**, không bao giờ là session của nhân viên khác.
- **Chuyển trạng thái**: thiết bị luân chuyển `WAIT_EMPLOYEE → WAIT_OPERATION → WAIT_EMPLOYEE` 3 lần liên tiếp, mỗi lần một nhân viên.
- **Kiểm tra hợp lệ**: N/A ngoài REQ-KIOSK-002.
- **Lỗi**: N/A (đây là case dương, từng bị hỏng trước đây — một hồi quy ở đây sẽ khiến hiện sai `SESSION_EMPLOYEE_MISMATCH` hoặc tương tự, theo đúng sự cố lịch sử mà quy tắc này đã được sửa để khắc phục).
- **Ranh giới**: B quét thẻ trong khi session của A vẫn còn mở trên cùng thiết bị chính là case từng-bị-hỏng — phải thành công gọn gàng.
- **Quyền**: N/A.
- **Đồng thời**: N/A (tuần tự do bản chất một máy quét vật lý).
- **Nhật ký kiểm toán**: 3 chuỗi sự kiện `SCAN_EMPLOYEE`/`SCAN_OPERATION` độc lập.
- **Liên quan**: §7.2, REQ-KIOSK-002. Đây là kịch bản demo **bắt buộc phải có** "chuyển qua nhiều nhân viên" cho video hướng dẫn.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, boundary (case hồi quy lịch sử cụ thể).

### REQ-KIOSK-004 — Wallboard năng suất nhân viên tại Kiosk

- **Mô-đun**: Kiosk / Năng suất nhân viên
- **Mục đích**: Màn hình TV sàn xưởng hiển thị năng suất nhân viên đã xếp hạng, làm mới liên tục, không cần đăng nhập (công khai trong mạng tin cậy).
- **Đối tượng thực hiện**: không xác thực (cố ý — đây là một màn hình sàn xưởng).
- **Điều kiện tiên quyết**: tồn tại một cấu hình wallboard đã publish (hoặc dùng mặc định); có session tính vào báo cáo trong khoảng thời gian.
- **Đầu vào**: không có từ người xem; cấu hình được set riêng bởi admin/manager (`POST /reports/employee-productivity/wallboard-config`).
- **Kích hoạt bởi**: `GET /api/wallboard/employee-productivity`, và trang `/kiosk/employee-productivity`.
- **Luồng chính**: đọc đúng truy vấn của công thức §8 — danh sách nhân viên đã xếp hạng, sort/cột/số dòng mỗi trang/chu kỳ tự lật trang cấu hình được. Khi tổng số nhân viên có dữ liệu lớn hơn `employees_per_page`, màn hình **phải** tự động chuyển sang trang kế tiếp đúng sau mỗi `auto_page_flip_seconds` giây mà không cần thao tác — đây chính là cơ chế "trình chiếu qua nhiều nhân viên" của riêng wallboard này (khác với REQ-KIOSK-003, xem mục Liên quan).
- **Kết quả mong đợi**: cùng con số với báo cáo Năng suất nhân viên đã xác thực cho cùng khoảng ngày (REQ-PROD-001) — không bao giờ được lệch nhau.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: N/A cho đường đọc.
- **Lỗi / trạng thái đặc biệt** (2026-09-06 QC audit — trước đây ghi "chưa xác nhận N/A"; đã đọc `wallboard-employee-productivity.js` và bổ sung 3 test Playwright xác nhận cả 3 trạng thái dưới đây, xem `tests/e2e/employee-productivity-wallboard.spec.js`):
  1. **Chưa từng publish** (`configured=false`): hiển thị thông báo "Chưa cấu hình trình chiếu — vào Báo cáo năng suất nhân viên để Public lên Kiosk", không phải màn trắng.
  2. **Đã publish nhưng 0 nhân viên khớp bộ lọc** (ví dụ khoảng ngày/bộ phận không có session nào): hiển thị "Chưa có dữ liệu năng suất trong khoảng đang chọn", ẩn nút chuyển trang.
  3. **API lỗi/mất mạng khi đang làm mới**: hiển thị banner nhỏ "Mất kết nối · đang thử lại" nhưng **giữ nguyên** dữ liệu tốt cuối cùng trên màn hình — không bao giờ để trắng màn hình khi lỗi xảy ra tạm thời (đúng yêu cầu §11 gốc).
  4. Nhân viên nghỉ việc/không còn hoạt động: **không có** trạng thái badge riêng — do REQ-PROD-001's cùng công thức chỉ hiện nhân viên có session `CLOSED` hợp lệ trong khoảng ngày đã chọn (JOIN với `work_sessions`, không phải toàn bộ danh mục nhân viên), một nhân viên đã nghỉ nhưng có lịch sử làm việc trong khoảng đang xem **vẫn xuất hiện** đúng như dữ liệu lịch sử của họ — đây là hành vi đúng theo thiết kế, không phải thiếu tính năng.
- **Ranh giới**: một "Preview" của một thay đổi cấu hình chưa publish **không được phép** làm thay đổi những gì wallboard công khai hiện đang hiển thị (yêu cầu đã xác nhận, đã test riêng cụ thể).
- **Quyền**: **không yêu cầu xác thực** cho chính endpoint dữ liệu — đây là cố ý, không phải lỗi; không gắn cờ đây là lỗ hổng bảo mật nếu chưa xác nhận đây không phải thiết kế có chủ đích (đúng là có chủ đích, theo xác nhận trực tiếp từ mã nguồn). Xem REQ-PROD-002 cho quyền cấu hình/publish (chỉ admin, manager).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A (chỉ đọc).
- **Liên quan**: §8 (công thức KPI), REQ-PROD-001, REQ-PROD-002 (cấu hình publish). REQ-KIOSK-003 là một tính năng KHÁC — "nhiều nhân viên nối tiếp" ở đó nghĩa là nhiều công nhân lần lượt quét thẻ trên cùng một Kiosk thao tác thật ngoài xưởng (`/kiosk`), không liên quan tới cơ chế tự-chuyển-trang của wallboard này; 2 tính năng chỉ trùng cụm từ "nhiều nhân viên", tránh nhầm lẫn khi đọc lướt.
- **Độ ưu tiên**: P0 — đây chính là chủ đề chương video hướng dẫn **bắt buộc** "Kiosk năng suất nhân viên" (video 10_employee_productivity trong bộ 15 video hướng dẫn — không phải một chapter riêng, mà là phần cuối của chapter "Báo cáo năng suất nhân viên", đã xác nhận qua audit 2026-09-06 là có mở đúng UI kiosk/slideshow thật, cả bằng "Xem trước" lẫn Kiosk công khai thật, và có chờ + xác nhận đúng 1 chu kỳ tự chuyển trang qua nhiều nhân viên bằng bằng chứng `#wbPageIndicator` đổi giá trị, không chỉ lời thoại).
- **Khía cạnh kiểm thử**: positive, boundary (preview không làm thay đổi dữ liệu thật), truy cập không xác thực (xác nhận là có chủ đích), 3 trạng thái đặc biệt ở trên (not-configured/empty-data/connection-lost), auto-page-flip qua nhiều trang.

### REQ-KIOSK-010 — Kiosk điều hành: chi tiết MỘT Production Order

> **Nguồn sự thật:** Kiosk v1 hiển thị chi tiết cho một PO tại một thời điểm;
> thay đổi từ PO khác chỉ xuất hiện dưới dạng notification summary và không ảnh
> hưởng layout/task ordering của PO đang focus.

- **Mô-đun**: Kiosk điều hành (màn hình lớn treo tường, chỉ đọc). KHÔNG phải
  thiết bị quét thẻ ngoài xưởng (REQ-KIOSK-001/002/003), cũng không phải
  wallboard năng suất (REQ-KIOSK-004).
- **Mục đích**: người đứng trước TV đang theo dõi MỘT đơn hàng. Trộn task/KPI
  của nhiều PO làm mọi con số mất nghĩa — "đạt 120" là của PO nào?
- **Đối tượng thực hiện**: mọi role đăng nhập được (chỉ xem).
- **Điều kiện tiên quyết**: có ít nhất một PO ở `RELEASED`/`IN_PROGRESS`/`PAUSED`.
- **Đầu vào**: `?page=daily-dashboard-kiosk&date=YYYY-MM-DD&po_id=<id>`.
- **Kích hoạt bởi**: `GET /api/kiosk-board` (KPI + task, nhịp 10–15s) và
  `GET /api/kiosk-board/activity` (dòng sự kiện, nhịp 3–5s, có con trỏ `since_id`).

**Luồng chính**

1. Luôn có đúng một PO được focus. Không truyền `po_id` → chọn PO đứng đầu bộ
   chọn (đang có session mở → có hoạt động gần đây → còn lại).
2. Header hiện mã PO + sản phẩm + tiến độ. Mọi KPI, task, NG, session, dòng
   hoạt động chi tiết đều **đã thu hẹp theo PO đó ở phía server**.
3. `po_id` nằm trong URL → refresh/Back/Forward giữ đúng PO.
4. Đổi PO bằng bộ chọn hoặc bấm "Xem PO" ở vùng biến động: toàn bộ context đổi
   **nguyên khối**, không panel nào còn dữ liệu PO cũ.

**Kết quả mong đợi**

| Hạng mục | Yêu cầu |
|---|---|
| Phân trang task | Tự động 8–12 task/trang tùy chiều cao đo thực tế; tự lật mỗi 8–12s; có `Trang x/y` + dots + tổng số task. **Mọi** task active đều có lượt lên màn — không cắt top-N rồi bỏ phần còn lại. |
| Trang ổn định | Danh sách hiển thị được chụp lại (snapshot) trong một chu kỳ. Dữ liệu mới về giữa chừng chỉ có hiệu lực ở ranh giới trang kế tiếp — không sắp xếp lại dưới mắt người đang đọc. |
| Tạm dừng | Hover/chạm vào danh sách task tạm dừng lật trang để đọc. |
| Task hoàn thành | **Không biến mất ngay.** Ở lại 5–10 giây với nhãn `Vừa hoàn thành`, viền xanh nhẹ, kèm người vừa cập nhật và delta sản lượng nếu dữ liệu có. Rời danh sách ở chu kỳ sau. |
| Dòng hoạt động | 8–15 sự kiện gần nhất của PO đang focus. Mỗi dòng trả lời đủ **AI · LÀM GÌ · TRÊN CÁI GÌ · RA SAO · LÚC NÀO**. Không có actor → ghi `Hệ thống`, tuyệt đối không bịa tên người. |
| Biến động PO khác | Vùng riêng, tối đa 5 dòng: thời gian · PO · actor · action · impact ngắn, kèm nút `Xem PO`. **Không** được làm reorder/nhảy task của PO đang focus. |
| Empty state | PO hết task active → `PO này hiện không còn task đang chạy` + gợi ý PO khác đang có session mở, bấm được để chuyển. Không để màn hình trống. |
| Tương phản vùng điều khiển | Kiosk là màn TỐI duy nhất trong một shell SÁNG. Bộ chọn PO, `Làm mới` và `Thoát` dùng **một** bộ token `--k-control-*` của kiosk — không màu viết cứng, không gắn màu vào từng `<option>`. Mọi state (nghỉ/hover/focus/disabled, kể cả `<option>` trong danh sách) phải đạt **≥ 4.5:1** giữa chữ và nền hiệu dụng, ở cả 1920×1080, 1366×768 và mobile. Nền trắng của lớp control chung (`background:#fff!important` cho mọi `select`) phải bị ghi đè có chủ đích — bỏ ghi đè là lỗi chữ-trắng-trên-nền-trắng (đã đo 1.16:1). Popup `<option>` native tối bằng `color-scheme:dark`, không dựa vào kế thừa màu. |
| Mật độ | Breakpoint riêng `kiosk-large` (≥1800px) và 4K (≥3000px): chữ/padding nhỏ lại khi màn rộng ra. Thứ bậc giữ nguyên — **tên** Operation là dòng chính, **mã** là dòng phụ nhỏ và mờ hơn. Dashboard thường/mobile không đổi. |
| Nhịp | KPI/task 10–15s, hoạt động 3–5s; tab ẩn giãn nhịp; quay lại focus thì làm mới ngay. |
| Khử trùng lặp | Theo `id` ổn định của `production_trace_events`, không theo thứ tự DOM. |

- **Chuyển trạng thái**: N/A (chỉ đọc, không ghi gì).
- **Kiểm tra hợp lệ**: `po_id` phải là số nguyên và phải tồn tại.
- **Lỗi**: `po_id` không phải số → `400`. PO không tồn tại → `400`/`404`. **Cố ý
  KHÔNG lặng lẽ rơi về "PO đầu danh sách"**: trên màn hình lớn, người xem tin
  rằng mình đang nhìn đúng PO mình chọn; thay thầm là kiểu hỏng tệ nhất.
  `/api/kiosk-board/activity` thiếu `po_id` → `400`.
- **Ranh giới**: PO có nhiều task hơn một trang → đi hết các trang thấy đủ, không
  trùng, không thiếu. PO khác có biến động → chỉ hiện ở vùng tóm tắt.
- **Quyền**: như quyền đọc dashboard; hai endpoint đều `login_required`, không mở
  rộng quyền, không ghi dữ liệu.
- **Đồng thời**: nhiều màn hình cùng mở là bình thường; đều chỉ đọc.
- **Nhật ký kiểm toán**: N/A.

**Nguồn dữ liệu sự kiện — và phần CHƯA đủ**

Dòng hoạt động đọc `production_trace_events` (nguồn sự thật server-side, không
sinh sự kiện ở client). Đã ánh xạ: nhận việc (`SESSION_STARTED`), kết thúc/tự
đóng (`SESSION_FINISHED`, `SESSION_AUTO_CLOSED`), cập nhật sản lượng
(`GOOD_/DEFECT_/REPAIRABLE_*`), OP/PO đổi trạng thái và hoàn thành, setup xong,
xử lý hàng chờ sửa, chỉnh số liệu thủ công.

Chưa có nguồn đáng tin nên **chưa hiển thị** (không bịa):

| Mong muốn | Tình trạng |
|---|---|
| "task mới trở thành active/next" như một sự kiện nhân quả | Không có event riêng. Suy ra từ việc OP trước `COMPLETED` là **suy diễn**, không phải dữ liệu — hiện chỉ hiện `OPERATION_STARTED` khi nó thật sự xảy ra. |
| task bị pause/blocked/reopened | Hệ thống chưa có khái niệm pause/block ở mức Operation ngoài `status`; `OPERATION_STATUS_CHANGED` là thứ gần nhất. |
| station/kiosk đổi trạng thái | Nằm ở `kiosk_events`/heartbeat thiết bị, không ở `production_trace_events`; chưa gộp vào dòng này. |
| warning được tạo/resolve | `exception_records` có vòng đời riêng, chưa phát ra trace event. |

- **Liên quan**: REQ-KIOSK-004 (wallboard — màn hình khác, cũng tự lật trang),
  REQ-DASH-*, REQ-PO-005 (cùng nguyên tắc: lọc trong truy vấn, không lọc sau khi cắt).
- **Độ ưu tiên**: P1 (màn hình vận hành; "task biến mất" làm mất lòng tin vào số liệu).
- **Khía cạnh kiểm thử**: positive, negative (`po_id` rác/không tồn tại, thiếu
  `po_id`), cô lập PO (task/KPI/feed của PO khác không lọt vào), boundary (nhiều
  hơn một trang task), hành vi theo thời gian (giữ task vừa hoàn thành, lật
  trang, tạm dừng khi hover), responsive 1366/1920/4K.


### REQ-KIOSK-011 — Kiosk web đồng nhất luồng kết thúc session với ESP v2

> **Nguồn sự thật:** luồng nhập sản lượng của Kiosk web phải cho ra cùng kết quả
> và gõ bằng cùng bộ phím như thiết bị ESP v2, trừ những khác biệt được liệt kê
> tường minh ở `docs/KIOSK_ESP_PARITY.md`.

- **Mô-đun**: Kiosk web (`/kiosk`) — trình duyệt tại trạm, khác thiết bị ESP v2
  (REQ-KIOSK-002) và khác màn hình điều hành treo tường (REQ-KIOSK-010).
- **Mục đích**: cùng một người, cùng một thao tác, hai thiết bị — kết quả phải
  như nhau. Hai luồng lệch nhau là chỗ sinh ra số liệu sai mà không ai truy được.
- **Đối tượng thực hiện**: công nhân tại trạm.
- **Điều kiện tiên quyết**: có session đang mở của chính nhân viên vừa quét thẻ.
- **Kích hoạt bởi**: quét thẻ nhân viên khi đang có session mở.

**Luồng chính**

1. `SẢN PHẨM ĐẠT` → `SẢN PHẨM LỖI`.
2. **NG = 0** → bỏ qua hẳn câu hỏi lỗi sửa được (`rework = 0`) → màn xác nhận.
   ESP v2 cũng bỏ qua; không thêm bước vô nghĩa nào.
3. **NG > 0** → hỏi `CÓ LỖI SỬA ĐƯỢC KHÔNG?`
   - `1` = **CÓ** → màn nhập số lỗi sửa được
   - `2`, `#`, `Enter` = **tiếp tục, không nhập**
   - `*` = quay lại màn nhập NG
4. Số lỗi sửa được hợp lệ trong khoảng **0..NG**. Vượt NG → ở lại màn, báo lý do.
   Nhập `0` cho kết quả giống hệt chọn "tiếp tục".
5. Màn xác nhận: `1`/`#`/`Enter` gửi, `2`/`*` quay lại.
6. Gửi xong: giữ màn kết quả vài giây rồi **tự trở về màn chờ quét thẻ**, đồng
   thời xoá nhân viên / session / Operation / mọi ô số đã nhập.

**Phím — bảng đối chiếu đầy đủ ở `docs/KIOSK_ESP_PARITY.md`**

| Màn | `0-9` | `#`/`Enter` | `*` |
|---|---|---|---|
| nhập số | nhập | xác nhận | quay lại màn trước |
| hỏi lỗi sửa được | `1` = có, `2` = tiếp tục | tiếp tục | quay lại |
| xác nhận | `1` gửi, `2` quay lại | gửi | quay lại |

**Vị trí nút trên màn hình — `*` bên TRÁI, `#` bên PHẢI**

Công nhân dùng bàn phím cứng và nhớ **vị trí** nút, không đọc lại chữ mỗi lần
bấm. Firmware chỉ có một đường vẽ hàng nút — `drawFooterTwoActions(left, right)`
(`mesflow_app.cpp:1386`) — và **mọi** lời gọi đều là `("* …", "# …")`. Vì thế
Kiosk web **phải** xếp: ô lùi/huỷ bên trái, ô tiến/xác nhận (`#`) bên phải, trên
**mọi** màn nhập liệu — không có ngoại lệ.

| Màn | Trái | Phải |
|---|---|---|
| `SẢN PHẨM ĐẠT` | `HỦY` | `TIẾP TỤC` |
| `SẢN PHẨM LỖI` | `QUAY LẠI` | `TIẾP TỤC` |
| `CÓ LỖI SỬA ĐƯỢC?` | `1 CÓ, NHẬP SỐ` | `2 TIẾP TỤC, KHÔNG CÓ` (chính là phím `#`) |
| `LỖI SỬA ĐƯỢC` | `QUAY LẠI` | `TIẾP TỤC` |
| `XÁC NHẬN` | `* QUAY LẠI` | `# XÁC NHẬN` — và `# THỬ LẠI` khi gửi hỏng |

Vị trí do **slot** quyết định chứ không do thứ tự DOM: `data-action-slot="back"`
(`order:1`) và `data-action-slot="confirm"` (`order:2`), áp cho cả `.actions`
lẫn `.choice-grid`. Bảng đối chiếu đầy đủ kèm neo dòng firmware ở
`docs/KIOSK_ESP_PARITY.md` §2.0.

**Sản lượng — không đếm hai lần**

`good_qty`, `defect_qty`, `rework_qty` gửi **tách bạch**. `rework_qty` nghĩa là
"trong số NG này, bao nhiêu cái CÓ THỂ sửa" — **không được cộng vào `good_qty`**
tại thời điểm khai báo. Sản phẩm sửa được chỉ thành hàng đạt sau khi có người
sửa thật và ghi nhận qua Hàng chờ sửa.

- **Kiểm tra hợp lệ**: `0 <= rework_qty <= defect_qty`, kiểm ở **cả** giao diện
  **và** server (`WorkSessionRepository._finish_within`).
- **Lỗi**: `rework_qty > defect_qty` → `400`. Gửi thất bại → giữ nguyên số đã
  nhập, **không** mất dữ liệu, **không** tự về màn chờ. Lỗi **tạm thời** được
  lớp mạng tự gửi lại (ESP cũng vậy: giao dịch pending, tự thử lại nền mỗi 10s
  — `mesflow_app.cpp:6136`); nút **Thử lại** thủ công dành cho lỗi **dai dẳng**,
  đúng vai của màn `FINISH_RETRY` trên ESP. Mọi lần gửi lại mang **cùng**
  `request_id` (sinh một lần khi vào luồng) nên backend khử trùng qua
  `kiosk_idempotency` — không có đường nào ghi hai lần.
- **Ranh giới**: NG = 0; `rework = 0`; `rework = NG`; `rework = NG + 1`;
  tải lại trang giữa chừng → về màn chờ thẻ, không giữ state cũ.
- **Quyền**: như Kiosk web hiện tại. **Nhật ký kiểm toán**: qua session/trace sẵn có.

**Khác biệt đã biết với firmware, và vì sao**

| Chỗ | Firmware v5.3.x | Kiosk web | Xử lý |
|---|---|---|---|
| phím `1`/`2` ở màn hỏi | `1` = KHÔNG, `2` = CÓ | `1` = CÓ, `2` = tiếp tục | **Đảo nhau.** Chủ sản phẩm chốt desired UX; web làm theo. Đề xuất sửa firmware ở `docs/KIOSK_ESP_PARITY.md` §2.2 — chưa làm trong lane này. |
| `#` ở màn hỏi | không gán | tiếp tục | web thêm, ESP để trống nên không đụng gì |
| `rework = 0` | từ chối | chấp nhận | tránh kẹt màn hình; kết quả giống "tiếp tục" |
| `*` ở màn nhập số | xoá lùi | quay lại | bàn phím web đã có Backspace |
| `*` ở màn `SẢN PHẨM ĐẠT` | xoá lùi | **chưa gán** | màn đầu luồng không có màn trước để quay lại; nút `HỦY` vẫn nằm đúng ô trái |

- **Liên quan**: REQ-KIOSK-002 (giao thức thiết bị ESP), REQ-KIOSK-001,
  REQ-REWORK-* (Hàng chờ sửa là nơi credit sản phẩm đã sửa).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive (NG=0; NG>0 chọn 2/#/Enter; chọn 1 rồi nhập),
  negative (`rework > NG`), boundary (`rework = 0`), trạng thái cũ (gửi xong,
  tải lại trang, gửi lỗi), phím tắt từng màn.

**Khiếm khuyết đã phát hiện khi audit, CHƯA sửa trong lane này**

`work_sessions.rework_qty` đang mang hai nghĩa ở hai nơi ghi: `resolve()` của
Hàng chờ sửa cộng nó **cùng lúc** với `good_qty` (nghĩa là "đã sửa xong"), còn
`finish()` ghi nó là "khai báo có thể sửa" và không đụng `good_qty`. Vì
`pending = defect - rework - scrap`, số khai báo ở kiosk bị trừ khỏi hàng chờ
sửa nhưng **không bao giờ** được credit về sản lượng đạt. Có test đánh dấu
`xfail(strict)` mô tả đúng khiếm khuyết này ở
`tests/integration/test_kiosk_finish_repairable_contract.py`; nó sẽ **XPASS**
ngay khi ai đó sửa. Sửa đúng cần tách "repairable đã khai báo" khỏi "đã sửa
xong" và chạm vào rollup + hàng chờ sửa + đối soát → thuộc lane Rework.


### REQ-KIOSK-013 — Kiosk web an toàn khi chạm: chạm lặp không được đi xuyên màn

> **Vì sao đây là chuyện riêng của web:** trên ESP v2, `#` là một phím VẬT LÝ cố
> định, không bao giờ đổi nghĩa dưới ngón tay. Trên màn cảm ứng thì CÙNG MỘT
> VÙNG màn hình đổi thành hành động khác ngay khi bước chuyển, nên một ngón tay
> đứng yên có thể chạy qua nhiều bước. Mọi điều dưới đây chỉ ràng buộc Kiosk
> trình duyệt; không đổi hành vi firmware, không đổi trường nào được gửi đi.

- **Module**: luồng nhập sản lượng của Kiosk web (`/kiosk`). Cùng luồng với REQ-KIOSK-011; mục này quy định cách một CÚ CHẠM đi vào luồng đó.
- **Mục đích**: chặn việc chạm lặp ở một điểm chạy hết luồng và ghi sản lượng không ai nhập. Đo trước khi sửa (Pixel 7, cùng một x): `good-next` y 396–444, `defect-next` y 418–466, `rework-next` y 395–443, `finish-confirm-ok` y 382–458 — bốn vùng chồng nhau, nên ba cú chạm ở đúng một điểm đã gửi `good=0, defect=0`.
- **Tác nhân**: người đứng máy. **Tiền điều kiện**: đang ở luồng nhập sản lượng. **Kích hoạt**: hai cú chạm trở lên liên tiếp ở cùng toạ độ.
- **Luồng chính — số 0 dựng sẵn không phải câu trả lời**: ô vẫn luôn hiện `0` (ô rỗng chính là thứ làm người đứng máy tin mình đã nhập), nhưng `0` do ô SINH RA và `0` do người NHẬP là hai trạng thái khác nhau. Khi chưa ai nhập, ô đọc ra "chưa trả lời": màn hình ở lại và hiện dòng thông báo của nó. Ô được đánh dấu đã nhập bởi **mọi** đường vào — chữ số và Backspace theo đường keydown theo state, và `beforeinput`/`input` của bàn phím mềm, IME/Gboard (bắn `keydown key='Unidentified'`, keyCode 229, KHÔNG mang chữ số), dán, đọc chính tả, hay nút tăng-giảm của `<input type=number>`.
- **Luồng chính — nút xác nhận không được nằm chỗ nút đi tiếp vừa bấm**: hàng nút gửi của `#screen-finish-confirm` bị ghim xuống đáy màn, nên vùng XÁC NHẬN **không được giao** với vùng TIẾP TỤC của `quantity-good`, `quantity-defect` hay `quantity-rework`, ở cả bề rộng desktop lẫn Pixel 7. Đây là luật BỐ CỤC, kiểm bằng toạ độ đo được, không phải bằng độ trễ.
- **Đầu ra mong đợi**: chạm lặp ở một điểm để luồng ở nguyên màn đã bắt đầu, không gửi gì, và hiện dòng thông báo nói rõ phải nhập gì. Nhập `0` thật vẫn đi tiếp được bằng đúng một phím.
- **Chuyển trạng thái**: vào luồng kết thúc là đặt lại cả ba ô sản lượng **và** dấu đã-nhập của chúng, nên số của người này không bao giờ chảy sang lượt của người kế tiếp.
- **Cách làm bị CẤM**: không được dùng cửa sổ thời gian để nuốt cú chạm. Một cú chạm luôn phải làm điều gì đó quan sát được — đi tiếp, hoặc nói thiếu gì. Lặng lẽ vứt bỏ một cú chạm đã rơi trúng nút chính là lỗi mà mục này sinh ra để chặn.
- **Ràng buộc hợp lệ**: giữ nguyên như REQ-KIOSK-011 (`0 <= rework_qty <= defect_qty`, cả UI lẫn server).
- **Lỗi / trạng thái đặc biệt**: phiên SETUP vẫn kết thúc với `0/0` mà không qua màn nhập số (nó không tạo ra sản phẩm nào) — mục này không đụng vào đường đó.
- **Biên**: người thật sự làm ra 0 sản phẩm đạt; người chỉ dùng bàn phím mềm; bốn cú chạm ở một điểm; chạm đúp ở bước cuối trước khi gửi; người thứ hai bắt đầu lượt trên trạm người trước bỏ dở.
- **Khác biệt CỐ Ý với firmware**: ESP chấp nhận `#` trên màn chưa gõ gì. Trình duyệt đòi một chữ số tường minh, vì chỉ trình duyệt mới có rủi ro vùng chạm chồng nhau. Ghi ở `docs/KIOSK_ESP_PARITY.md` §2.4. Không đổi nghĩa phím nào, không đổi trường payload nào.
- **Quyền / audit**: như Kiosk web hiện có.
- **Liên quan**: REQ-KIOSK-011 (bản thân luồng và luật `*` trái / `#` phải — cả hai giữ nguyên), REQ-KIOSK-001.
- **Độ ưu tiên**: P0.
- **Chiều kiểm thử**: thuận (bàn phím mềm, bàn phím cứng, số 0 tường minh), nghịch (chạm lặp một điểm; `#` lặp), bố cục tính toán (hai vùng không giao nhau, desktop và Pixel 7), trạng thái thừa (lượt của người kế tiếp).

### REQ-KIOSK-014 — Quét được thì phải nhìn thấy được: kiosk và màn hình điều hành nói cùng một chuyện

> **Nguồn sự thật:** mọi loại Operation mà kiosk MỞ ĐƯỢC session đều phải hiện
> thành một dòng task trên Kiosk điều hành, trong đúng nhịp làm mới của màn hình
> đó. Một lượt quét thành công không bao giờ được là một thay đổi VÔ HÌNH.

- **Mô-đun**: ranh giới giữa Kiosk web/ESP (REQ-KIOSK-001/002 — nơi GHI) và Kiosk
  điều hành (REQ-KIOSK-010 — nơi ĐỌC). Mục này không thuộc hẳn về màn nào: nó
  buộc hai bên dùng chung một định nghĩa "việc đang chạy".
- **Mục đích**: chặn kiểu hỏng im lặng tệ nhất của một hệ MES — máy báo "Đã bắt
  đầu", dữ liệu ghi đúng, và màn hình vẫn không nói gì. Người đứng máy kết luận
  máy hỏng; quản đốc kết luận người đó chưa làm.

**Bảng mô phỏng trong `/kiosk` chạy luồng THẬT, không phải luồng giả**

Bảng "mô phỏng máy quét" (`#demo-panel`) tồn tại vì laptop không có súng quét.
Nó KHÔNG phải chế độ demo và KHÔNG được sinh ra thành công giả: nút quét của nó
bơm đúng chuỗi QR vào cùng hàm `scan()` mà súng quét bơm vào, đi qua đúng
`POST /api/kiosk-web/scan` rồi `POST /api/kiosk-web/start`, và ghi
`work_sessions` thật. `GET /api/kiosk-web/demo-data` chỉ trả về DANH SÁCH mã QR
để chọn (và chỉ cho tài khoản đã đăng nhập, vì nó mang QR thẻ của mọi nhân
viên) — nó không thực hiện thao tác nào. Hệ quả bắt buộc: mọi Operation bảng đó
CHÀO MỜI phải là Operation mà, sau khi start, người dùng NHÌN THẤY được kết quả.

**Hợp đồng**

| Điều | Yêu cầu |
|---|---|
| Tập loại | Tập Operation mà Kiosk điều hành hiện thành task phải BẰNG `STARTABLE_TYPES` (`PRODUCTION` + `SETUP`) — đúng tập `lock_startable_operation()` cho phép mở session, và đúng tập được in tem QR. Ba tập này là MỘT câu trả lời, không phải ba. |
| Xuất hiện | Start thành công một Operation thuộc PO đang được theo dõi → dòng task của Operation đó có mặt ở lần gọi `/api/kiosk-board` kế tiếp, không đòi tải lại trang. |
| Đếm đúng | `open_session_count` và `active_worker_count` phải bằng số thật trong `work_sessions` của PO đó. Một ca đang chạy bị bỏ khỏi KPI là nói dối về năng lực đang dùng. |
| Không có thành công rỗng | `/api/kiosk-web/start` chỉ được trả `2xx` khi đã ghi được session. Ghi hỏng → mã lỗi + hành động, và KHÔNG có dòng task nào xuất hiện. |
| Định danh | Dòng task bám `operation_id` chuẩn. Mã Operation không được quyết định task nào hiện lên; tem mới mang `WF|OPID|<id>` chính vì mã không phải định danh bền. |
| Cô lập PO | Mở rộng tập loại KHÔNG được nới phạm vi PO: task của PO khác vẫn không lọt vào (REQ-KIOSK-010). |

- **Việc hỗ trợ hiện ra sao**: OP phụ ghi nhận CÔNG chứ không ghi nhận sản lượng,
  nên nó KHÔNG có chỉ tiêu để so. Dòng của nó thay ô `Đạt / Kế hoạch` bằng nhãn
  loại việc (`Chuẩn bị máy`), không vẽ thanh tiến độ. Vẽ `0 / 400` ở đây là dựng
  một con số sai trên màn hình treo tường: nó đọc ra như một công đoạn đang tụt
  tiến độ, trong khi công đoạn này không hề có tiến độ để tụt.
- **Ranh giới CỐ Ý giữ nguyên**: "Tiến độ theo Operation" của Dashboard theo ngày
  vẫn CHỈ tính OP sản xuất. Hai panel trả lời hai câu hỏi khác nhau — "tiến độ so
  với chỉ tiêu" và "ai đang làm gì ngay bây giờ" — nên mặc định của
  `DashboardRepository.daily_progress()` giữ nguyên chỉ-sản-xuất, và việc mở rộng
  là một tham số phải nói ra ở nơi gọi. Nới mặc định là để sản lượng OP phụ lọt
  vào tiến độ PO, đúng họ lỗi mà `domain/policy.py` sinh ra để chặn.
- **Lỗi / trạng thái đặc biệt**: PO chưa Start hoặc đang tạm dừng → `409 PO-001`
  ngay ở bước quét, không có session và không có task. Nhân viên đã có ca đang mở
  → start thứ hai bị từ chối, không ghi thêm gì.
- **Quyền / audit**: không đổi. Hai endpoint của màn hình lớn vẫn `login_required`
  và chỉ đọc; đường ghi vẫn là `production_client_required`.
- **Liên quan**: REQ-KIOSK-001 (đường ghi), REQ-KIOSK-010 (đường đọc),
  REQ-QR-001 (tem SETUP phải in được thì mới quét được), REQ-DASH-003/006.
- **Độ ưu tiên**: P0 — một ca làm việc có thật biến mất khỏi màn hình điều hành.
- **Chiều kiểm thử**: thuận (start PRODUCTION và start SETUP đều lên bảng), đối
  chiếu KPI với DB, nghịch (start bị từ chối thì không có task; PO tạm dừng),
  cô lập PO, định danh (hai Operation trùng TÊN không tráo chỗ cho nhau), hành vi
  theo thời gian (lên màn trong nhịp làm mới, không reload).

### REQ-KIOSK-015 — Kiosk web: phím xác nhận là `Enter`, và bàn phím số rời phải dùng được

> **Nguồn sự thật:** phím mà màn hình Kiosk web bảo người ta bấm phải là một phím
> CÓ THẬT trên bàn phím họ đang cầm. Người đứng máy dùng **bàn phím số rời**, và
> bàn phím số rời không có phím `#`.

- **Mô-đun**: luồng nhập sản lượng của **Kiosk web** (`/kiosk`). Mục này quy định
  ÁNH XẠ BÀN PHÍM của web và **chỉ** của web.
- **KHÔNG ĐỤNG ESP**: bàn phím màng 4×4 của thiết bị ESP v2 có `#` **vật lý** và
  firmware vẫn dùng `#` y như cũ. REQ-KIOSK-002 **không đổi một chữ**; không
  trường payload nào đổi, không state nào đổi. Bảng đối chiếu hai bên ở
  `docs/KIOSK_ESP_PARITY.md` §2.5.
- **Mục đích**: người đứng máy gõ sản lượng bằng một tay ở cụm số rời rồi **không
  có cách nào xác nhận** — màn hình in `#`, còn cụm số của họ không có phím đó.
- **Đối tượng thực hiện**: công nhân tại trạm. **Tiền điều kiện**: đang ở luồng
  nhập sản lượng. **Kích hoạt**: bấm phím xác nhận.

**Vì sao đổi — và vì sao chỉ đổi một nửa**

| | Bàn phím ESP v2 (màng 4×4) | Bàn phím số rời của người dùng web |
|---|---|---|
| có `#` | **có** | **KHÔNG** (`#` là Shift+3 ở cụm phím chính) |
| có `*` | có | **có** |
| có `Enter` | không | **có**, và là phím to nhất cụm |

Nên: **phím xác nhận đổi sang `Enter`**, **phím quay lại `*` giữ nguyên**. Thay
đổi cố ý **không đối xứng**, vì phần cứng không đối xứng.

**Hợp đồng**

| Điều | Yêu cầu |
|---|---|
| Phím xác nhận | `Enter` xác nhận/tiếp tục ở **mọi** màn của luồng: `SẢN PHẨM ĐẠT`, `SẢN PHẨM LỖI`, `CÓ LỖI SỬA ĐƯỢC?`, `LỖI SỬA ĐƯỢC`, `XÁC NHẬN`, và `THỬ LẠI`. |
| Cả hai phím Enter | Enter cụm chính và Enter cụm số đều phải chạy. Cả hai tới trình duyệt với `event.key === 'Enter'`; chúng chỉ khác `event.code` (`Enter` / `NumpadEnter`). |
| Một bấm = một hành động | Một lần bấm chỉ được sinh **đúng một** hành động, không đi xuyên hai màn, không gửi hai lần. **CẤM** thêm nhánh `event.code === 'NumpadEnter'` cạnh nhánh `event.key`: nó khớp lần thứ hai trên cùng một lần bấm. |
| `#` bị gỡ hẳn | Kiosk web **không** xử lý `#` nữa và **không** in `#` ở bất kỳ nhãn/hướng dẫn nào. Nhãn và hành vi phải nói cùng một chuyện; để `#` chạy ngầm là tạo ra một phím bí mật. |
| `*` giữ nguyên | `*` vẫn quay lại — cụm số rời có phím này. |
| Nút vẫn bấm được | Mọi nút trên màn (`TIẾP TỤC`, `XÁC NHẬN`, `QUAY LẠI`, `THỬ LẠI`) hoạt động bình thường bằng chuột/chạm; bàn phím là đường **thêm**, không thay thế. |
| Nhắc Num Lock | Ba màn nhập số mang một dòng nhắc cố định: `Bấm Enter để tiếp tục. Nếu phím số không hoạt động, hãy bật Num Lock trên bàn phím rời.` |
| Không nhảy layout | Dòng nhắc **luôn** có trong markup (không popup, không hiện-theo-điều-kiện) và nằm **SAU** hàng nút trong DOM, nên nó không đẩy nút `TIẾP TỤC` một pixel nào — điều kiện bắt buộc để luật đo được của REQ-KIOSK-013 còn đúng. |

- **Lỗi / trạng thái đặc biệt**: không đổi. Ô chưa ai nhập vẫn **ở lại màn** và
  hiện thông báo (REQ-KIOSK-013) — `Enter` không được trả lời hộ người dùng.
  Phiên SETUP vẫn kết thúc `0/0` không qua màn nhập số.
- **Ranh giới**: giữ `Enter` lâu (auto-repeat); bấm `Enter` liên tiếp lúc đang
  gửi (phải đúng một lượt gửi — `request_id` + cờ `submitting`); bấm `#` (không
  được làm gì); 390px.
- **Quyền / audit**: không đổi. Kiosk web vẫn là bề mặt công khai (REQ-KIOSK-001).
- **Liên quan**: REQ-KIOSK-011 (luồng kết thúc), REQ-KIOSK-013 (luật bố cục đo
  được — mục này phải không phá), REQ-KIOSK-002 (ESP, **không đổi**),
  `docs/KIOSK_ESP_PARITY.md` §2.1/§2.2/§2.3/§2.5/§6.
- **Độ ưu tiên**: P1.
- **Chiều kiểm thử**: thuận (Enter và NumpadEnter đi hết luồng), một-bấm-một-hành
  động, nghịch (`#` không làm gì, không chữ nào in `#`), `*` vẫn quay lại, hình
  học (dòng nhắc nằm dưới hàng nút; không dịch khi thông báo lỗi hiện), 390px.

### REQ-KIOSK-016 — Mobile Kiosk: camera điện thoại là NGUỒN QUÉT, không phải kiosk thứ hai

> **Nguồn sự thật:** một máy không có trạm cố định đứng cạnh thì vẫn có điện
> thoại trong túi mọi người. Camera thay cho máy quét USB -- và không thay cho
> bất cứ thứ gì khác.

- **Phạm vi**: giao diện kiosk mở trên điện thoại, ở địa chỉ RIÊNG
  **`/kiosk-mobile`** (71.0.0.309). Đích chính là **Safari trên iPhone**; Chrome
  trên Android là đích phụ.
- **Hai cửa, hai chính sách xác thực, MỘT bản cài đặt** (71.0.0.309). `/kiosk`
  giữ nguyên CÔNG KHAI -- máy ở xưởng không có tài khoản (xem ranh giới
  kiosk_public). `/kiosk-mobile` BẮT BUỘC đã đăng nhập và có quyền `kiosk.view`
  (đã cấp sẵn cho admin/manager/supervisor/operator, không cấp cho viewer);
  chưa đăng nhập thì chuyển sang `/login?next=/kiosk-mobile` rồi quay lại đúng
  chỗ. Tiền tố API riêng của điện thoại `/api/kiosk-mobile/*` mang
  `@kiosk_mobile_required` ở MỌI route, nên một POST thẳng vào URL khi chưa
  đăng nhập bị chặn ở MÁY CHỦ -- giao diện không bao giờ là cái khoá. Token
  thiết bị `X-Kiosk-Token` của trạm cố định KHÔNG mở được cửa điện thoại.
  **Không quyết định truy cập nào đọc User-Agent** (chuỗi do người gọi tự khai);
  có một bài kiểm báo đỏ nếu ai đó thêm. Mỗi route điện thoại là hai dòng gọi
  lại đúng hàm `_*_response()` mà route công khai gọi; template/JS/CSS dùng
  chung -- chỉ khác tiền tố API và manifest, cả hai do máy chủ ghi vào trang
  (`<body data-kiosk-api=…>`). Camera vẫn được phép vì
  `Permissions-Policy: camera=(self)` bám theo tiền tố đường dẫn `/kiosk`.
- **Lỗi nghiệp vụ KHÔNG được xoá kết quả quét** (71.0.0.309, P0). Khi máy chủ đã
  nhận ra tem là gì rồi mới từ chối (PO-001 "PO chưa Start", EMP-001 thẻ đã
  nghỉ), phản hồi 409/404 mang THÊM trường `scanned {kind,title,sub}` -- mọi
  trường cũ giữ nguyên từng byte, nên ESP v2 và trạm cố định không thấy khác
  biệt. Thẻ trên lớp camera khi đó dựng hai lớp: phần ĐÃ NHẬN RA (tên, mã hiển
  thị, và CHUỖI QR THÔ đúng như đã quét -- không trim, monospace, đổ bằng
  `textContent` chứ không bao giờ `innerHTML`), và ngay dưới là dòng riêng cho
  phần ĐÃ TỪ CHỐI (mã lỗi + lý do). Chuỗi thô là thứ DUY NHẤT phân biệt được
  "quét nhầm tem" với "tem in sai". Lần quét bị từ chối vẫn KHÔNG tạo session.
- **Trạm cố định không còn lối vào camera nào** (71.0.0.310). Nút, lớp camera
  và thẻ `<script>` của `kiosk-camera.js` đều nằm trong `{% if mobile %}`, nên
  `/kiosk` không dựng chúng và cũng không tải module về. Ẩn nút thì nó vẫn nằm
  trong DOM -- vẫn focus được bằng bàn phím, vẫn bấm được từ DevTools -- nên
  KHÔNG DỰNG RA chứ không phải giấu đi. Đường USB/GM65 (`scanner-input`, bộ
  đệm `keydown`, `focusScanner`) và ESP v2 không bị đụng; `kiosk.js` xưa nay
  chỉ phát/nghe sự kiện chứ không chạm DOM camera, và chính điều đó khiến việc
  gỡ này gọn trong đúng một tệp template.
- **Ranh giới làm cho việc này an toàn**: `static/kiosk-camera.js` giải mã QR rồi
  phát sự kiện `kiosk:camera-scan` mang đúng chuỗi đọc được. `kiosk.js` đưa chuỗi
  đó vào CHÍNH hàm `scan()` mà máy quét USB/GM65 đang dùng, và hàm đó POST tới
  `/api/kiosk-web/scan`. Module camera không gọi API nào, không biết luật nghiệp
  vụ nào, không giữ session nào. Nhờ vậy mọi kiểm tra quyền, mọi luật và mọi câu
  báo lỗi vẫn chỉ có ĐÚNG MỘT bản. Một bài kiểm tĩnh đọc mã nguồn và báo đỏ nếu
  thấy `fetch(`, `/api/`, `MFNet` hay `XMLHttpRequest` trong phần MÃ (không tính
  chú thích).
- **Đường máy quét cố định không bị đụng tới**: `scanner-input`, bộ đệm `keydown`
  và `focusScanner` giữ nguyên; `kiosk-camera.js` nạp sau cùng và là tuỳ chọn --
  gỡ thẻ `<script>` đó ra là kiosk trở về đúng hành vi cũ. REQ-KIOSK-002 (ESP v2)
  hoàn toàn không bị chạm tới.
- **Bộ giải mã**: dùng `BarcodeDetector` khi trình duyệt có (Chrome/Android).
  **iOS không có `BarcodeDetector` ở bất kỳ trình duyệt nào** -- mọi trình duyệt
  trên iOS đều là WebKit -- nên trên đích CHÍNH, bộ giải mã bằng JavaScript mới
  là đường chính chứ không phải đường dự phòng: nhúng kèm `jsqr@1.4.0`
  (Apache-2.0, trong `static/vendor/`, nguồn gốc và SHA-256 ghi ở
  `static/vendor/README.md`). Nạp **động**, chỉ khi camera được bật VÀ trình
  duyệt thiếu `BarcodeDetector`, nên trạm cố định không bao giờ tải nó.
- **Chống quét trùng**: cùng một mã không gửi lại trong 1,5-2 giây (1800 ms).
  Khoá theo CHÍNH MÃ, không theo thời gian thuần tuý -- quét thẻ rồi quét công
  đoạn là hai mã liền nhau, chặn theo thời gian sẽ nuốt mất cái thứ hai và người
  dùng tưởng máy treo.
- **Báo đã đọc được mã**: ba kênh cùng lúc, vì kênh nào cũng hỏng với một ai đó
  -- khung nhấp nháy xanh (cho xưởng ồn), âm thanh (cho người đang nhìn chỗ
  khác), và `navigator.vibrate` ở nơi có. **iOS không có `navigator.vibrate`**
  nên rung là thứ tốt-thì-có, không bao giờ là tín hiệu duy nhất.
- **ĐỌC ĐƯỢC MÃ khác với QUÉT THÀNH CÔNG**: lúc vừa giải mã xong mới chỉ có một
  chuỗi ký tự -- máy chủ chưa nói mã đó có dùng được không. Nên lúc đó chỉ nhấp
  nháy khung và rung; **tiếng "tít" dành riêng cho lúc `/api/kiosk-web/scan` đã
  trả lời ĐƯỢC**. Kêu tiếng thành công ngay khi giải mã là nói dối: người đứng
  máy nghe xong bỏ đi trong khi màn hình đang báo lỗi.
- **KẾT QUẢ QUÉT PHẢI HIỆN NGAY TRÊN CAMERA, CAMERA VẪN MỞ**: lớp camera là
  `position:fixed; inset:0` nên nó che kín màn kiosk bên dưới. Nếu không làm gì
  thêm thì máy chủ trả về đúng tên nhân viên, `kiosk.js` vẽ đúng tên đó, và
  người cầm điện thoại **vẫn không thấy gì cho tới khi tắt camera đi** (lỗi thật
  gặp trên iPhone, 2026-09-13). Ở xưởng, "tắt để xem rồi bật lại để quét tiếp"
  là bỏ hẳn lý do dùng điện thoại. Vì vậy ngay sau mỗi lần quét, một thẻ kết quả
  hiện lên chính lớp camera, nói đủ **ba thứ**: `Đã quét: <loại mã>` (thẻ nhân
  viên / QR công đoạn), **tên** nhân viên hoặc công đoạn, và **bước tiếp theo**.
  Thẻ tự đổi theo lần quét mới và được **dọn** khi trạm trở về màn chờ, để tên
  người vừa làm không nằm lại cho người kế tiếp đọc.
- **Cách làm, và vì sao không làm cách khác**: `kiosk.js` phát sự kiện
  `kiosk:scan-result` mang đúng nội dung màn bên dưới đang hiện; lớp camera
  NGHE và vẽ. Không cho camera tự gọi API để lấy tên (phá ranh giới ở trên), và
  không cho `kiosk.js` vẽ thẳng vào lớp camera (trạm cố định chạy khi không có
  tệp đó). Thẻ là một **phần tử flex** (`order:-1`), không phải lớp phủ tuyệt
  đối: flex không cho hai phần tử chiếm cùng một chỗ, nên thẻ **không thể** che
  vùng ngắm QR -- đo được bằng diện tích giao nhau = 0 ở cả 390×844 và 844×390.
- **Âm thanh trên iOS, và vì sao `resume()` một mình chưa đủ**: `AudioContext`
  phải được **tạo và thật sự chạy** trong một cử chỉ của người dùng. WebKit chỉ
  mở khoá hẳn khi đã có một node CHẠY trong chính cử chỉ ấy, nên lúc bấm nút mở
  camera phải phát một đoạn đệm 1 mẫu (im lặng) ngay tại đó -- đó là thứ biến
  mọi tiếng bíp về sau từ im lặng thành nghe được. Tiếng **thành công** và tiếng
  **lỗi** phải khác nhau về CAO ĐỘ chứ không về to/nhỏ (tai đeo chống ồn phân
  biệt được cao/thấp, không phân biệt được to/nhỏ). Mất mạng cũng phải kêu tiếng
  lỗi, vì lúc đó không có lần gọi máy chủ nào để sinh ra `kiosk:scan-result`.
- **Không thêm âm thanh cho trạm cố định**: thẻ kết quả và tiếng bíp chỉ chạy khi
  người dùng ĐÃ bật camera. Trạm cố định với máy quét USB chưa bao giờ kêu tiếng
  nào, và một bản vá cho điện thoại không được tự thêm âm thanh vào một cái máy
  đang chạy tốt ở xưởng.
- **Riêng tư**: camera chỉ chạy khi người dùng đã bật và đang ở màn quét. Track
  bị **DỪNG HẲN** -- không phải chỉ ẩn thẻ video -- khi tắt, khi luồng sang màn
  nhập sản lượng, khi rời tab, và khi `pagehide`. Không khung hình, ảnh hay video
  nào rời khỏi máy: chỉ chuỗi đã giải mã được gửi đi, đúng như máy quét USB. Một
  bài kiểm tĩnh cấm `toDataURL`, `toBlob`, `FormData`, `sendBeacon`, `WebSocket`
  trong module này.
- **HTTPS**: `getUserMedia` chỉ tồn tại ở secure context, nên trên trang http
  thường nút camera bị **ẩn** thay vì hiện ra rồi bấm vào là lỗi; từ chối quyền,
  không có camera, và camera đang bị ứng dụng khác giữ -- mỗi trường hợp một câu
  tiếng Việt nói rõ phải làm gì.
- **Mất mạng — CỐ Ý không xếp hàng hành động nghiệp vụ**: một lần QUÉT chỉ là tra
  cứu, gửi lại vô hại, nên chẳng có gì để xếp hàng. `START`/`FINISH` đã chống
  trùng ở phía máy chủ (`kiosk_idempotency`, khoá theo `request_id`) nên gửi lại
  không tạo hai bản ghi -- nhưng một lệnh START bị giữ trong hàng đợi rồi bắn đi
  mười lăm phút sau vẫn tạo ra session có **giờ bắt đầu SAI**, tức dữ liệu sai mà
  không ai biết, tệ hơn hẳn một lỗi hiện ra trên màn hình. Vì vậy: mất mạng thì
  nói thẳng, không giữ gì, và người đứng máy quét lại khi có mạng.
- **Bố cục**: lớp camera phủ toàn màn hình lên màn đang hiện; `viewport-fit=cover`
  cộng `env(safe-area-inset-*)` để tránh tai thỏ; chạy được cả dọc lẫn ngang; bàn
  phím số lớn ở màn nhập sản lượng, CHỈ trên thiết bị con trỏ thô. Bàn phím ghi
  qua đúng state `setQty`/`markQtyTouched` có sẵn -- không ghi thẳng vào DOM --
  nên không có đường dữ liệu thứ hai cho sản lượng; và nó nằm BÊN TRONG màn đang
  dùng nó nên không thể lệch trạng thái rồi đẩy nút của màn khác (việc đó sẽ phá
  đúng luật bố cục đo được của REQ-KIOSK-013).
- **PWA ở mức tối thiểu**: manifest tại `/kiosk.webmanifest` và các thẻ meta của
  Apple, đủ để "Thêm vào màn hình chính". **Không có service worker, cố ý**:
  kiosk đã tự nạp lại khi máy chủ lên phiên bản mới (heartbeat so `data-version`
  của tab), và một service worker phục vụ từ cache sẽ đánh nhau với đúng cơ chế
  đó, có thể giữ một máy ở bản cũ mà không ai biết.
- **Giới hạn đã biết của iOS**: không có `BarcodeDetector` (nên phải dùng jsQR),
  không có `navigator.vibrate`, `<video>` bắt buộc `playsinline` nếu không iOS mở
  trình phát toàn màn hình riêng, và âm thanh cần `AudioContext` được tạo ngay
  trong cú chạm bật camera.
- **Liên quan**: REQ-KIOSK-001 (bề mặt công khai), REQ-KIOSK-011, REQ-KIOSK-013,
  REQ-KIOSK-015, `docs/MOBILE_KIOSK.md`.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive (giải mã -> vào đúng luồng cũ), chống quét
  trùng, negative (từ chối quyền / không có camera / http / mất mạng), vòng đời
  (dừng track khi tắt, khi sang màn nhập số, khi rời tab), bố cục ở 390×844 và
  844×390, và bề mặt hồi quy của trạm cố định.

## 15.9 Ca làm việc / Auto-close (`REQ-SHIFT-*`)

Chi tiết đầy đủ ở §6.4 và schema `work_shifts`/`work_shift_intervals`
ở §4.10 — các yêu cầu dưới đây là điểm-vào để sinh testcase.

### REQ-SHIFT-001 — Định nghĩa ca và sửa khoảng thời gian (interval)

- **Mô-đun**: Lịch làm việc
- **Mục đích**: Định nghĩa cấu trúc khoảng WORK/BREAK của từng ca, kể cả ca qua đêm (cross-midnight).
- **Đối tượng thực hiện**: xem — mọi role có `calendar.view` (admin/manager/supervisor/viewer); sửa — admin, manager.
- **Điều kiện tiên quyết**: không có.
- **Đầu vào**: `{code, name, anchor_start, anchor_end, cross_midnight, target_minutes, working_weekdays[], intervals:[{interval_type, start_minute, end_minute, label}]}`.
- **Kích hoạt bởi**: `GET/PUT /settings/work-shifts`.
- **Luồng chính**: interval là phút tương đối theo ca, không phải wall-clock; ca `cross_midnight=true` (ví dụ ca `NIGHT` đã seed 18:00–03:00) vượt quá phút 1440.
- **Kết quả mong đợi**: `200` kèm định nghĩa ca đã lưu.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: mỗi interval `end_minute > start_minute` (CHECK constraint của DB); `interval_type` ∈ `{WORK, BREAK}`.
- **Lỗi**: interval vi phạm `end > start` → bị từ chối.
- **Ranh giới**: hai interval chồng lấn thời gian trong cùng một ca, và một khoảng trống giữa 2 interval — cả hai đều là case thật, được xử lý khác nhau mà chính editor ca trên UI đã validate (cảnh báo với gap, báo lỗi với overlap theo đúng logic validate của editor) — test cả hai.
- **Quyền**: admin, manager ghi; admin/manager/supervisor/viewer đọc.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt.
- **Liên quan**: §4.10, REQ-SHIFT-002.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary (overlap vs. gap), RBAC.

### REQ-SHIFT-002 — Auto-close một session quá giờ kết thúc ca + ân hạn

- **Mô-đun**: Session / Ca làm việc
- **Mục đích**: Ép đóng các session bị bỏ quên quá giờ kết thúc ca, không tự bịa dữ liệu hay ngụy trang thành finish thủ công.
- **Đối tượng thực hiện**: job hệ thống (`shift_session_reconciliation`), không do người dùng kích hoạt.
- **Điều kiện tiên quyết**: `MESFLOW_SHIFT_AUTO_CLOSE_ENABLED=1` và `MESFLOW_SHIFT_AUTO_CLOSE_DRY_RUN=0` (cả hai đều bắt buộc — mặc định an toàn khi rollout để tắt tính năng này, §6.4); một session đang `OPEN` và giờ kết thúc ca đã resolve của nó + thời gian ân hạn đã trôi qua.
- **Đầu vào**: không có (do hệ thống điều khiển; tự tính `shift_end_at` cho từng session từ dữ liệu ca/interval ở §4.10).
- **Kích hoạt bởi**: lần chạy job theo lịch (không phải một lệnh API mà test có thể gọi trực tiếp theo cùng cách — test qua chính entry point của job, hoặc bằng cách tua nhanh đồng hồ của fixture, theo khả năng của test harness).
- **Luồng chính**: đầy đủ ở §6.4.
- **Kết quả mong đợi**: session `CLOSED`, số liệu giữ nguyên như trước, `close_reason='AUTO_SHIFT_END'`, `closed_by_system=TRUE`, `quantity_confirmed=FALSE`.
- **Chuyển trạng thái**: `OPEN → CLOSED` qua nhánh auto-close của §5.1 (khác với nhánh finish thủ công).
- **Kiểm tra hợp lệ**: `shift_end_at` phải sau `started_at` của session một cách nghiêm ngặt (nếu không job raise lỗi thay vì ghi một khoảng thời gian bất khả thi — đây là guard nhất quán nội bộ, không phải kiểm tra hợp lệ hướng người dùng).
- **Lỗi**: trùng thời gian với session khác của cùng nhân viên → bị từ chối, giống như finish thủ công.
- **Ranh giới**: một session được operator finish thủ công đúng vào đúng thời điểm job reconciliation lẽ ra sẽ auto-close nó — advisory lock của job + kiểm tra lại `status != OPEN` làm cho đây là một no-op an toàn cho job (§6.4), không bao giờ là đóng-hai-lần hay lỗi.
- **Quyền**: N/A (chỉ hệ thống).
- **Đồng thời**: advisory lock theo từng session; các lần chạy reconciliation đồng thời không bao giờ được đóng trùng cùng một session.
- **Nhật ký kiểm toán**: domain event `SESSION_AUTO_CLOSED` (loại khác `SESSION_FINISHED`) + dòng audit.
- **Liên quan**: §6.4, REQ-SESS-004 (bước sửa theo sau), REQ-EXC-002 (`SESSION_PAST_SHIFT_END` khi vẫn còn mở).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, boundary, concurrency, chuyển trạng thái, audit. Đây là **kịch bản lỗi vận hành bắt buộc phải có trong video hướng dẫn**: "quên nhập sản lượng khi kết thúc" / "session vượt giờ kết thúc ca."

## 15.10 Xử lý Ngoại lệ (`REQ-EXC-*`)

Bảng điều kiện phát hiện đầy đủ ở §9.1; vòng đời ở §5.4/§5.5.

### REQ-EXC-001 — Trung tâm ngoại lệ: phát hiện

- **Mô-đun**: Trung tâm ngoại lệ
- **Mục đích**: Tự động phát hiện 7 điều kiện bất thường đã biết thành bản ghi bền vững, khử trùng lặp.
- **Đối tượng thực hiện**: hệ thống kích hoạt; xem bởi mọi role có `exceptions.view` (admin/manager/supervisor/viewer).
- **Điều kiện tiên quyết**: một trong 7 điều kiện kích hoạt ở §9.1 đúng cho một session/Operation tính vào báo cáo.
- **Đầu vào**: không có (reconcile liên tục).
- **Kích hoạt bởi**: chu kỳ reconciliation (nền) hoặc `GET /exceptions` (danh sách, phản ánh trạng thái vừa phát hiện + đã ghi nhận trước đó).
- **Luồng chính**: bảng điều kiện ở §9.1, mỗi cái tạo `fingerprint = "<type>:SESSION:<session_id>"`.
- **Kết quả mong đợi**: một dòng `exception_records` mới cho mỗi điều kiện mới phát hiện, `status=OPEN`.
- **Chuyển trạng thái**: (chưa có bản ghi) → `OPEN` (§5.4).
- **Kiểm tra hợp lệ**: N/A (phát hiện là suy diễn thuần túy).
- **Lỗi**: N/A (phát hiện không thể tự lỗi với một session hợp lệ; một session đã bị loại trừ qua `excluded_from_reports` không bao giờ kích hoạt phát hiện — đã fix tường minh ở §9.1).
- **Ranh giới**: một session ở **đúng** 12h00m00s mở — xác nhận "hơn 12 giờ" của `LONG_OPEN_SESSION` có phải là `>` nghiêm ngặt hay không (session ở đúng 12:00:00 CHƯA được phép kích hoạt) — test chính xác ranh giới, không giả định.
- **Quyền**: xem: admin/manager/supervisor/viewer (`exceptions.view`); operator hoàn toàn không có quyền này.
- **Đồng thời**: N/A (phát hiện idempotent theo fingerprint — chạy lại reconciliation không bao giờ tạo bản ghi active trùng lặp cho cùng một điều kiện).
- **Nhật ký kiểm toán**: `exception_history` có dòng append-only cho chính việc phát hiện.
- **Liên quan**: §9.1, REQ-EXC-002/003.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive (cả 7 điều kiện), boundary (biên ngưỡng), RBAC.

### REQ-EXC-002 — Trung tâm ngoại lệ: acknowledge / resolve / ignore

- **Mô-đun**: Trung tâm ngoại lệ
- **Mục đích**: Luồng xử lý (triage) do con người thực hiện cho một ngoại lệ đã phát hiện.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: tồn tại một bản ghi ngoại lệ `OPEN` (hoặc, với resolve/ignore, `ACKNOWLEDGED`).
- **Đầu vào**: `{expected_version, reason?}`.
- **Kích hoạt bởi**: `POST /exceptions/<id>/acknowledge`, `/resolve`, `/ignore`.
- **Luồng chính**: sơ đồ chuyển trạng thái ở §5.4; kiểm tra version so với `row_version`.
- **Kết quả mong đợi**: `200` kèm bản ghi đã cập nhật (`status`, `row_version` tăng).
- **Chuyển trạng thái**: `OPEN→ACKNOWLEDGED`, `OPEN|ACKNOWLEDGED→RESOLVED`, `OPEN|ACKNOWLEDGED→MANUAL_IGNORED`.
- **Kiểm tra hợp lệ**: `expected_version` phải khớp `row_version` hiện tại của bản ghi.
- **Lỗi**: version không khớp → bị từ chối (ai đó đã xử lý trước rồi) — một case optimistic-concurrency thật, kiểm thử được, không phải lý thuyết.
- **Ranh giới**: cố `resolve` một bản ghi đã `RESOLVED` — phải bị từ chối (không được chấp nhận theo kiểu idempotent) vì đây là trạng thái kết thúc và version đã dịch chuyển rồi.
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: hai supervisor đua nhau acknowledge cùng một ngoại lệ — kiểm tra version đảm bảo chỉ người đầu tiên thành công.
- **Nhật ký kiểm toán**: dòng `exception_history` cho mỗi lần chuyển trạng thái (append-only).
- **Liên quan**: §5.4, REQ-EXC-003 (sửa session ngay trong luồng này).
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC, concurrency.

### REQ-EXC-003 — Sửa một session trực tiếp từ ngoại lệ của nó

- **Mô-đun**: Trung tâm ngoại lệ
- **Mục đích**: Cho phép supervisor sửa session gốc mà không cần rời khỏi màn chi tiết ngoại lệ.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: bản ghi ngoại lệ tham chiếu tới một session thật.
- **Đầu vào**: cùng hình dạng như REQ-SESS-004/005 (đây mở cùng luồng sửa, chỉ khác là theo ngữ cảnh từ ngoại lệ).
- **Kích hoạt bởi**: `POST /session-exceptions/<id>/correct-session`.
- **Luồng chính**: áp dụng quy tắc của REQ-SESS-004/005; modal/drawer **không** tự đóng khi lưu (yêu cầu UI ở §17) để người dùng thấy trạng thái trước/sau.
- **Kết quả mong đợi**: session được sửa đúng như REQ-SESS-004 mô tả; việc sửa sau đó reconcile ngoại lệ ngay (cùng detector reconcile mà mọi lần tải danh sách và `resolve` dùng): nếu điều kiện bất thường không còn đúng, response báo `cleared: true`, `condition_active: false`, và ngoại lệ kết thúc ở AUTO_IGNORED (hoặc RESOLVED), không cần gọi `resolve` riêng; nếu điều kiện vẫn còn đúng, ngoại lệ giữ OPEN/ACKNOWLEDGED với `cleared: false`. (Đã xác minh trực tiếp 2026-12-21; thay thế giả định cũ rằng luôn cần resolve riêng.)
- **Chuyển trạng thái**: phía session theo REQ-SESS-004; phía ngoại lệ theo reconcile — OPEN/ACKNOWLEDGED → AUTO_IGNORED/RESOLVED khi việc sửa làm hết điều kiện, ngược lại không đổi.
- **Kiểm tra hợp lệ**: giống REQ-SESS-004.
- **Lỗi**: giống REQ-SESS-004.
- **Ranh giới**: giống REQ-SESS-004.
- **Quyền**: admin, manager, supervisor.
- **Đồng thời**: giống REQ-SESS-004.
- **Nhật ký kiểm toán**: giống REQ-SESS-004, cộng thêm lịch sử của bản thân ngoại lệ nếu sau đó được resolve riêng.
- **Liên quan**: REQ-SESS-004, REQ-EXC-002, JOURNEY §18 (zero-qty → ngoại lệ → resolve).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, boundary, RBAC.

### REQ-EXC-004 — Luồng Session Exceptions hệ cũ

- **Mô-đun**: Quản lý Session (ngoại lệ hệ cũ)
- **Mục đích**: Luồng review theo từng session cũ hơn, đơn giản hơn, vẫn còn chạy trên Quản lý Session.
- **Đối tượng thực hiện**: admin, manager, supervisor.
- **Điều kiện tiên quyết**: tồn tại một bản ghi `session_exception_reviews`.
- **Đầu vào**: chuyển `{status}`.
- **Kích hoạt bởi**: `PATCH /session-exceptions/workflow`.
- **Luồng chính**: §5.5 — `NEW→IN_PROGRESS→RESOLVED`, hoặc `→IGNORED` từ 1 trong 2 cái đó.
- **Kết quả mong đợi**: `200` kèm dòng review đã cập nhật.
- **Chuyển trạng thái**: enum 4 giá trị của §5.5.
- **Kiểm tra hợp lệ**: `status` phải là 1 trong 4 giá trị enum (CHECK constraint của DB).
- **Lỗi**: giá trị status không hợp lệ → bị từ chối.
- **Ranh giới**: chuyển thẳng `NEW→RESOLVED` (bỏ qua `IN_PROGRESS`) — xác nhận điều này có được cho phép không (bản thân CHECK constraint không cấm điều này; không xác nhận có thứ tự ép buộc nào khác trong mã — test và ghi lại hành vi thực tế thay vì giả định theo hướng nào).
- **Quyền**: admin, manager, supervisor; operator, viewer → `403`.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt so với `exception_history` của Trung tâm ngoại lệ.
- **Liên quan**: §5.5, §4.9 — đây là một **hệ thống riêng biệt** so với REQ-EXC-001..003, không được lẫn lộn mã/fingerprint của chúng.
- **Độ ưu tiên**: P2 (hệ cũ, vẫn đang chạy nhưng Trung tâm ngoại lệ mới là chính).
- **Khía cạnh kiểm thử**: positive, negative, boundary, RBAC.

## 15.11 Năng suất Nhân viên / KPI (`REQ-PROD-*`)

Công thức chính xác ở §8 — các yêu cầu dưới đây là điểm-vào để sinh testcase.

### REQ-PROD-001 — Báo cáo Năng suất nhân viên

- **Mô-đun**: Năng suất nhân viên
- **Mục đích**: Xếp hạng/báo cáo phần trăm hoàn thành trung bình của từng nhân viên trong một khoảng ngày.
- **Đối tượng thực hiện**: mọi role có `session.view` (cả 6 role đều có `session.view` theo §3.2 — xác minh cụ thể ánh xạ quyền này vì mục nav tự nó dùng `session.view`, không phải một mã `productivity.view` riêng).
- **Điều kiện tiên quyết**: có session `CLOSED`, không bị loại trừ, trong khoảng đã yêu cầu.
- **Đầu vào**: `{from, to, employee_id?, department?, team?, limit?}`.
- **Kích hoạt bởi**: `GET /reports/employee-productivity`, `/reports/employee-productivity/<employee_id>` (chi tiết).
- **Luồng chính**: đầy đủ công thức §8.
- **Kết quả mong đợi**: danh sách nhân viên đã xếp hạng kèm `completed_sessions`, `completed_valid_sessions`, `completed_invalid_sessions`, `productivity_percent`, `good_qty`/`defect_qty`, cộng một khối `summary` (`employee_count`, `completed_sessions`, `avg_employee_productivity_percent`, `total_good_qty`, `total_defect_qty`, `top_employee`).
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: `from`/`to` phải là ngày hợp lệ.
- **Lỗi**: chưa xác nhận N/A cho chính đường đọc.
- **Ranh giới**: một nhân viên mà toàn bộ session trong khoảng đều `OPEN`, hoặc toàn bộ session đều `excluded_from_reports=TRUE` — không được xuất hiện trong danh sách, không bao giờ là dòng `0%` (§8).
- **Quyền**: cả 6 role (qua `session.view`).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A (chỉ đọc).
- **Liên quan**: §8 đầy đủ, bảng dữ liệu mẫu §13.4 (fixture test sẵn dùng cho mọi case biên của công thức), REQ-KIOSK-004.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, boundary (mọi case biên của §8), empty-state.

### REQ-PROD-002 — Cấu hình publish Wallboard

- **Mô-đun**: Năng suất nhân viên / Kiosk
- **Mục đích**: Cho phép admin/manager cấu hình những gì Kiosk wallboard công khai hiển thị.
- **Đối tượng thực hiện**: admin, manager (publish); mọi role có `session.view` (lấy cấu hình hiện tại).
- **Điều kiện tiên quyết**: không có.
- **Đầu vào**: `{mode: fixed|dynamic, from?, to?, department?, sort, employees_per_page, auto_page_flip_seconds, columns[]}`.
- **Kích hoạt bởi**: `GET/POST /reports/employee-productivity/wallboard-config`.
- **Luồng chính**: cấu hình đã kiểm tra hợp lệ được lưu; wallboard công khai (REQ-KIOSK-004) đọc nó mỗi lần làm mới.
- **Kết quả mong đợi**: `200` kèm cấu hình đã lưu.
- **Chuyển trạng thái**: N/A (đây là cấu hình, không phải entity có vòng đời).
- **Kiểm tra hợp lệ**: `mode=fixed` yêu cầu cả `from` và `to`; `from` không được sau `to`; `sort` phải là giá trị đã biết; `employees_per_page` và `auto_page_flip_seconds` trong khoảng hợp lệ; `columns` phải là tên cột đã biết.
- **Lỗi**: mỗi lỗi kiểm tra hợp lệ có sự từ chối riêng cụ thể (fixed-mode-thiếu-ngày, from-sau-to, sort-không-xác-định, page-size-ngoài-khoảng, employees_per_page-không-hợp-lệ, columns-không-hợp-lệ, auto_page_flip_seconds-không-hợp-lệ) — 7 case âm riêng biệt, tất cả đã xác nhận độc lập là tồn tại.
- **Ranh giới**: `employees_per_page` tại đúng giá trị min/max.
- **Quyền**: publish: chỉ admin, manager (supervisor/operator/viewer → `403`, đã xác nhận cụ thể với viewer); đọc: rộng hơn.
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt.
- **Liên quan**: REQ-KIOSK-004, REQ-PROD-001.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative (cả 7 case kiểm tra hợp lệ), boundary, RBAC.

## 15.12 Hàng chờ sửa (`REQ-RWK-*`)

Bổ sung 2026-09-12 sau một P0: màn Tổng quan hiển thị "Chờ sửa 1" cho một
session mà công nhân đã khai báo 2 sản phẩm sửa được. Hàng chờ sửa đã lên từ
migration `0044_rework_queue`/`0045_rework_queue_permissions` nhưng chưa từng
được viết vào tài liệu này, và chính khoảng trống đó khiến hai cách hiểu trái
ngược của `rework_qty` cùng tồn tại trong một codebase: định nghĩa ở §4.5
("trong `defect_qty`, bao nhiêu cái có thể sửa được") trên mọi đường ghi, và
docstring của `0044` ("bao nhiêu cái ĐÃ được sửa") trong các rollup dựng trên
nó. §4.5 là và vẫn là định nghĩa; mục này viết rõ phần còn lại của mô hình để
sự mập mờ đó không hình thành lại quanh các cột mới.

### REQ-RWK-001 — Ngữ nghĩa các nhóm hàng lỗi và "Chờ sửa"

- **Module**: Dashboard / Tổng quan / Hàng chờ sửa
- **Mục đích**: Cho mọi màn hình MỘT câu trả lời duy nhất cho "còn bao nhiêu sản
  phẩm đang đợi sửa", suy ra từ chính khai báo của công nhân.
- **Tác nhân**: xem — mọi vai trò có `session.view`.
- **Điều kiện trước**: có ít nhất một session `CLOSED`, không bị loại khỏi báo
  cáo, với `defect_qty > 0`.
- **Đầu vào**: N/A (giá trị suy ra).
- **Kích hoạt**: `GET /dashboard/overview`, `GET /production-control`, `GET /rework/queue`.
- **Luồng chính**: hàng lỗi của một session chia thành đúng bốn nhóm, được
  quyết định ở hai thời điểm khác nhau:

  | Cột | Quyết định lúc | Ý nghĩa |
  |---|---|---|
  | `defect_qty` | kết thúc session | tổng số NG phát hiện |
  | `rework_qty` | kết thúc session, do công nhân khai ("Lỗi sửa được") | trong số NG đó, bao nhiêu cái **có thể** sửa |
  | `repaired_qty` | sau đó, tại bàn SỬA HÀNG | trong nhóm sửa được, bao nhiêu cái đã **phục hồi** |
  | `scrap_qty` | sau đó, tại bàn SỬA HÀNG | trong nhóm sửa được, bao nhiêu cái phải **loại bỏ** sau khi xem xét |

- **Kết quả mong đợi**:
  - **Chờ sửa** = `rework_qty − repaired_qty − scrap_qty`, chặn dưới ở 0.
  - **Phế** = `(defect_qty − rework_qty) + scrap_qty` — loại ngay lúc khai báo,
    cộng với loại tại bàn sửa.
  - **Đã sửa** = `repaired_qty`, và những sản phẩm đó cũng được cộng vào
    `done_qty` của Operation nguồn (chúng là hàng đạt).
  - Số liệu cấp Operation và PO là TỔNG SỐ LƯỢNG của các session thành phần —
    không bao giờ là số session, số dòng ledger hay số dòng hàng đợi.
- **Chuyển trạng thái**: một sản phẩm rời "Chờ sửa" đúng một lần, sang
  `repaired_qty` hoặc `scrap_qty` (REQ-RWK-002).
- **Kiểm tra hợp lệ**: `rework_qty ≤ defect_qty` (BR-006) và
  `repaired_qty + scrap_qty ≤ rework_qty` (BR-020), cả hai là CHECK constraint ở DB.
- **Lỗi**: sửa `rework_qty` xuống dưới `repaired_qty + scrap_qty` bị từ chối
  kèm thông báo nêu rõ đã xử lý bao nhiêu — không phải lỗi constraint thô.
- **Ranh giới**: `rework_qty = 0` trong khi `defect_qty > 0` nghĩa là **toàn bộ
  là phế, không có gì vào hàng đợi** — KHÔNG phải "chưa phân loại nên coi là
  chờ sửa"; `rework_qty = defect_qty` nghĩa là không có phế và toàn bộ số NG
  đang chờ sửa.
- **Quyền**: `session.view` để xem; xem REQ-RWK-002 để xử lý.
- **Đồng thời**: số liệu được suy ra, không lưu, nên không thể lệch khỏi các cột
  gốc; một lần finish từ kiosk gửi lại cùng `request_id` không được cộng đôi.
- **Nhật ký**: `quantity_movements` ghi `REPAIRABLE` cho `rework_qty` và
  `REWORK_RECOVERED` cho `repaired_qty`.
- **Liên quan**: §4.5 (định nghĩa `rework_qty`), REQ-DASH-001, REQ-SESS-002,
  BR-006, BR-019, BR-020, migration `0051_repair_pending_semantics`.
- **Ưu tiên**: P0 — sai số ở đây khiến đưa nhầm số lượng hàng thật xuống bàn
  sửa, hoặc giấu mất hàng cần sửa.
- **Chiều kiểm thử**: positive (khai N hiện N), ranh giới (0 và
  `rework_qty = defect_qty`), cộng dồn nhiều session, sửa một phần, loại một
  phần, gửi lại idempotent, session bị loại khỏi báo cáo.

### REQ-RWK-002 — Xử lý một mục trong hàng chờ sửa

- **Module**: Hàng chờ sửa
- **Mục đích**: Ghi nhận điều đã xảy ra với những sản phẩm đang đợi sửa.
- **Tác nhân**: admin, manager, supervisor (`rework.resolve`).
- **Điều kiện trước**: một session PRODUCTION đã `CLOSED`, không bị loại khỏi
  báo cáo, có Chờ sửa > 0.
- **Đầu vào**: `{request_id, employee_id, repaired_qty?, scrapped_qty?, note?}`.
- **Kích hoạt**: `POST /rework/queue/<source_session_id>/resolve`.
- **Luồng chính**: số sửa được cộng vào `done_qty` và `repaired_qty` của
  Operation NGUỒN; số loại vào `scrap_qty`. Một session chỉ ghi CÔNG được tạo
  trên Operation bàn SỬA HÀNG (tự sinh), và một dòng `rework_ledger` lưu nhật ký
  có ngày giờ của chính hành động này. Khai báo gốc của công nhân (`rework_qty`)
  **không bao giờ** bị ghi đè.
- **Kết quả mong đợi**: `200` kèm session nguồn đã cập nhật và số Chờ sửa còn lại.
- **Chuyển trạng thái**: session đã xử lý hết sẽ rời hẳn hàng đợi.
- **Kiểm tra hợp lệ**: `repaired_qty + scrapped_qty > 0` và `≤ Chờ sửa`;
  `employee_id` phải là nhân viên đang hoạt động.
- **Lỗi**: vượt quá Chờ sửa → `409 BUSINESS_CONFLICT` nêu rõ số dư; tổng bằng 0
  → `ValueError`; không được Start bàn SỬA HÀNG bằng quét QR (đó là bàn làm
  việc, không phải một bước trong quy trình).
- **Ranh giới**: xử lý đúng bằng toàn bộ số dư; gửi lại cùng `request_id` phải
  trả về kết quả lần đầu và không cộng thêm lần nào.
- **Quyền**: `rework.resolve` (migration `0045`).
- **Đồng thời**: một advisory lock cho mỗi session nguồn; dòng nguồn được khóa
  `FOR UPDATE` suốt giao dịch.
- **Nhật ký**: audit + domain event `REWORK_RESOLVED`, kèm dòng `rework_ledger`.
- **Liên quan**: REQ-RWK-001, REQ-SESS-004.
- **Ưu tiên**: P0.
- **Chiều kiểm thử**: positive, ranh giới (đúng số dư), negative (xử lý vượt),
  gửi lại idempotent, RBAC.

## 15.13 Tìm kiếm / Lọc / Phân trang (`REQ-SEARCH-*`)

### REQ-SEARCH-001 — Response danh sách có giới hạn

- **Mô-đun**: Xuyên suốt (cross-cutting)
- **Mục đích**: Ngăn response toàn bảng không giới hạn.
- **Đối tượng thực hiện**: mọi role đọc một endpoint danh sách.
- **Điều kiện tiên quyết**: có nhiều dòng hơn giới hạn mặc định/tối đa.
- **Đầu vào**: param `limit` tùy chọn, tùy màn hình.
- **Kích hoạt bởi**: bất kỳ `GET` danh sách nào (ví dụ `GET /work-sessions`, limit mặc định 200; `GET /reports/employee-productivity`, limit mặc định 1000).
- **Luồng chính**: server giới hạn số dòng trả về ở một mặc định cố định trừ khi có yêu cầu `limit` nhỏ hơn.
- **Kết quả mong đợi**: số dòng response ≤ mặc định/tối đa đã tài liệu hóa của endpoint.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: `limit`, nếu có, được clamp về một khoảng hợp lý (xác minh chính xác min/max theo từng endpoint thay vì giả định một hằng số chung).
- **Lỗi**: chưa xác nhận N/A.
- **Ranh giới**: yêu cầu `limit` vượt xa mức tối đa — xác nhận nó bị clamp xuống, không được tôn trọng theo đúng nghĩa đen (một lỗ hổng thật tiềm ẩn nếu không bị clamp — test tường minh).
- **Quyền**: kế thừa quyền của endpoint chủ.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: REQ-PROD-001.
- **Độ ưu tiên**: P2.
- **Khía cạnh kiểm thử**: positive, boundary.

## 15.14 Hướng dẫn / Trợ giúp (`REQ-TUT-*`)

### REQ-TUT-001 — Manifest hướng dẫn và phục vụ video

- **Mô-đun**: Hướng dẫn (Tutorial)
- **Mục đích**: Phục vụ thư viện video hướng dẫn chỉ cho người dùng đã xác thực, có bảo vệ chống path-traversal.
- **Đối tượng thực hiện**: mọi role đã xác thực (không có mã quyền riêng — chỉ cần `login_required`).
- **Điều kiện tiên quyết**: tồn tại một `manifest.json` và các file video nó tham chiếu, nằm dưới thư mục tutorial đã cấu hình.
- **Đầu vào**: không có cho manifest; đoạn đường dẫn `filename` cho một video cụ thể.
- **Kích hoạt bởi**: `GET /api/tutorials`, `GET /tutorials/<filename>`.
- **Luồng chính**: 1) yêu cầu session hợp lệ. 2) đọc manifest. 3) lọc `items` chỉ giữ những cái có `file` resolve tới một file thật, tồn tại, **nằm bên trong** thư mục gốc — mục nào trỏ ra ngoài gốc (`..`, đường dẫn tuyệt đối) bị âm thầm loại bỏ, không bao giờ được phục vụ.
- **Kết quả mong đợi**: `200` kèm manifest đã lọc; một file video hợp lệ stream với `Content-Type: video/mp4` và `Content-Length` chính xác.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: kiểm tra chứa-trong-phạm-vi (path containment) trên mọi giá trị `file`.
- **Lỗi**: không có session → `401`; `filename` nằm ngoài gốc, hoặc không tồn tại → `404`.
- **Ranh giới**: một mục manifest có `file: "../../etc/passwd"` hoặc đường dẫn tuyệt đối — phải bị loại khỏi danh sách trả về, và một request trực tiếp tới nó phải `404`, không được phục vụ bất kỳ thứ gì.
- **Quyền**: chỉ `login_required`, không có quyền chi tiết hơn — mọi role đã xác thực đều truy cập được mọi video đã publish.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: §2 (mục nav), toàn bộ danh sách chương là một **artifact sống**, không đặc tả theo ID cố định ở đây — xem §21 về lỗi lịch sử cụ thể "15 so với 14" và yêu cầu regression-test của nó.
- **Độ ưu tiên**: P0 (bảo vệ path-traversal là một ranh giới bảo mật thật).
- **Khía cạnh kiểm thử**: positive, negative (path traversal), boundary, empty-state (0 video đã publish).

## 15.15 Quản trị / Hệ thống (`REQ-SYS-*`)

### REQ-SYS-001 — Quản lý Người dùng & Phân quyền

- **Mô-đun**: Người dùng & Phân quyền
- **Mục đích**: Quản lý tài khoản và role được gán; quản lý mỗi role cấp những quyền nào.
- **Đối tượng thực hiện**: xem: `users.view` (chỉ admin, theo bảng cấp quyền §3.2 — lưu ý điều này hẹp hơn hầu hết quyền view khác); quản lý: `users.manage`/`roles.manage` (chỉ admin).
- **Điều kiện tiên quyết**: không có cho list; user/role đích tồn tại cho sửa.
- **Đầu vào**: tạo — `{username, display_name, password, role}`; sửa — tập con của cùng field; cập nhật quyền role — `{permission_codes[]}`.
- **Kích hoạt bởi**: `GET/POST /users`, `PATCH /users/<id>`, `POST /users/<id>/reset-password`, `GET /roles`, `PUT /roles/<role_code>/permissions`.
- **Luồng chính**: CRUD tiêu chuẩn, cộng case đặc biệt ở quy tắc 1 §3.3 (sửa quyền của `admin` không có tác dụng).
- **Kết quả mong đợi**: `200` kèm (các) dòng bị ảnh hưởng.
- **Chuyển trạng thái**: N/A (không phải entity có vòng đời).
- **Kiểm tra hợp lệ**: `role` phải là 1 trong 6 mã hợp lệ; mọi mã trong payload cập nhật quyền phải tồn tại trong danh mục (§3.1) — mã không xác định → `ValueError`, "Unknown permissions: {codes}".
- **Lỗi**: mã role/quyền không xác định → bị từ chối; xem §11.
- **Ranh giới**: gửi `role_code=admin` tới `PUT /roles/admin/permissions` với danh sách quyền đã bị thu hẹp rõ rệt — phải bị âm thầm ghi đè trở lại thành bộ đầy đủ (quy tắc 1 §3.3 — một no-op thật, kiểm thử được cụ thể).
- **Quyền**: chỉ admin cho mọi lệnh ghi trong module này; `users.view` cho list (chỉ admin theo bảng cấp quyền).
- **Đồng thời**: chưa xác nhận N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt (xác minh có tồn tại một dòng audit thay đổi user/role).
- **Liên quan**: §3 đầy đủ (ma trận RBAC).
- **Độ ưu tiên**: P0 (tự-quản-lý RBAC — một lỗi ở đây có thể lan sang mọi kiểm tra quyền khác).
- **Khía cạnh kiểm thử**: positive, negative, boundary (no-op dòng admin), RBAC.

### REQ-SYS-002 — Tự đổi mật khẩu

- **Mô-đun**: Người dùng & Phân quyền
- **Mục đích**: Cho phép bất kỳ người dùng đã đăng nhập nào tự đổi mật khẩu của chính mình.
- **Đối tượng thực hiện**: mọi role đã xác thực.
- **Điều kiện tiên quyết**: session đã xác thực.
- **Đầu vào**: `{current_password, new_password}`.
- **Kích hoạt bởi**: `POST /auth/change-password`.
- **Luồng chính**: 1) xác minh `current_password` với hash của chính caller. 2) nếu đúng, hash và lưu `new_password`; luôn tác động lên **tài khoản của chính caller**, không bao giờ dùng param `user_id`.
- **Kết quả mong đợi**: `200` khi thành công.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: quy tắc độ mạnh mật khẩu (quy tắc chính xác chưa xác nhận đầy đủ trong lượt này — xem khoảng trống §21; test với một mật khẩu rõ ràng yếu và ghi lại hành vi thực tế thay vì giả định một policy cụ thể).
- **Lỗi**: `current_password` sai → bị từ chối.
- **Ranh giới**: chưa xác nhận N/A ngoài khoảng trống về độ mạnh mật khẩu ở trên.
- **Quyền**: mọi role đã xác thực — đây là self-service, không bị gate theo quyền ngoài việc có session.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: chưa xác nhận N/A riêng biệt.
- **Liên quan**: REQ-SYS-001.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary.

### REQ-SYS-003 — System Console (chỉ Super Admin)

- **Mô-đun**: System Console
- **Mục đích**: Khu vực health/chẩn đoán/điều khiển dịch vụ kỹ thuật, hoàn toàn tách biệt với quản trị nghiệp vụ thông thường.
- **Đối tượng thực hiện**: **chỉ super_admin** — không bao giờ là `admin`, dù `admin` có cơ chế bypass quyền nghiệp vụ ở nơi khác (quy tắc 2 §3.3).
- **Điều kiện tiên quyết**: session `super_admin`.
- **Đầu vào**: tùy màn hình (id dịch vụ cho restart, tên component cho chạy chẩn đoán, v.v.).
- **Kích hoạt bởi**: `GET/POST /api/system-health/errors|services|diagnostics|audit`, `POST /api/system-health/services/<id>/restart`, `POST /api/system-health/diagnostics/<component>`.
- **Luồng chính**: kiểm tra chuỗi role, không phải kiểm tra bảng quyền (quy tắc 2 §3.3) — kiểm tra đúng nghĩa đen `session.role == 'super_admin'`.
- **Kết quả mong đợi**: `200` kèm dữ liệu kỹ thuật/kết quả hành động được yêu cầu cho `super_admin`.
- **Chuyển trạng thái**: hành động restart dịch vụ làm thay đổi trạng thái chạy của dịch vụ đích (ngoài phạm vi mô hình dữ liệu của tài liệu này — coi đây là hành động hạ tầng, không phải chuyển trạng thái entity nghiệp vụ MESFlow).
- **Kiểm tra hợp lệ**: chưa xác nhận N/A ngoài kiểm tra role.
- **Lỗi**: bất kỳ role nào khác `super_admin`, **kể cả `admin`**, → `403`, "Chỉ Super Admin mới có quyền truy cập khu vực Hệ thống."
- **Ranh giới**: một session `admin` (không phải `super_admin`) là case biên then chốt — phải bị từ chối dù `admin` có bypass toàn diện ở mọi nơi khác trong hệ thống (ngoại lệ tường minh ở §3.3).
- **Quyền**: chỉ đúng chuỗi role `super_admin`.
- **Đồng thời**: chưa xác nhận N/A cho phạm vi tài liệu này.
- **Nhật ký kiểm toán**: trang/API `system-audit` tồn tại chuyên biệt để hiển thị ai đã làm gì ở đây — audit trail tự tham chiếu cho chính module này.
- **Liên quan**: §2 (mục nav), quy tắc 2 §3.3.
- **Độ ưu tiên**: P0 (đây là ranh giới nhạy cảm bảo mật nhất toàn hệ thống — rò rỉ ở đây nghĩa là một admin thường có thể restart dịch vụ production).
- **Khía cạnh kiểm thử**: positive, negative (ranh giới admin-phải-thất-bại — testcase RBAC quan trọng nhất toàn hệ thống), RBAC.

## 15.16 Nhật ký / Lịch sử (`REQ-AUDIT-*`)

### REQ-AUDIT-001 — Action log & error trace (chỉ admin)

- **Mô-đun**: Nhật ký hệ thống
- **Mục đích**: Log kỹ thuật action/lỗi, tách biệt với audit nghiệp vụ và với System Console.
- **Đối tượng thực hiện**: **chỉ admin** (gate bởi `roles.manage`, decorator `@admin_required` ở §3.4 — hẹp hơn hầu hết cặp admin+manager khác ở nơi khác).
- **Điều kiện tiên quyết**: tồn tại các dòng log.
- **Đầu vào**: param filter (khoảng ngày, đã xử lý/chưa xử lý, v.v.).
- **Kích hoạt bởi**: `GET /action-logs`, `/error-traces`, `/log-retention/*`.
- **Luồng chính**: list/chi tiết/resolve đã lọc tiêu chuẩn.
- **Kết quả mong đợi**: `200` kèm danh sách log đã lọc.
- **Chuyển trạng thái**: một dòng log có thể được đánh dấu đã xử lý.
- **Kiểm tra hợp lệ**: chưa xác nhận N/A ngoài việc parse filter.
- **Lỗi**: chưa xác nhận N/A riêng biệt.
- **Ranh giới**: chưa xác nhận N/A.
- **Quyền**: **chỉ admin** — manager, dù nắm nhiều quyền tương đương admin ở nơi khác, **không** được cấp `logs.manage`/truy cập màn hình cụ thể này theo bảng cấp quyền §3.2 (manager chỉ nắm `logs.view`, ánh xạ tới một màn hình *khác*, hẹp hơn, hiển thị trên nav — xác minh chính xác ranh giới giữa `logs.view` và khu vực action-log/error-trace chỉ-admin này khi thiết kế test, vì bảng cấp quyền cho thấy `manager: logs.view` nhưng decorator route của yêu cầu này là `@admin_required`; đây là một điểm tinh tế đáng có một test ranh giới riêng thay vì giả định nhất quán).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: đây **chính là** hệ thống audit/log.
- **Liên quan**: §3.2, REQ-SYS-003 (một hệ thống liên quan nhưng khác, khu vực log cấp hệ thống còn hạn chế hơn nữa).
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, RBAC (ranh giới admin vs. manager — xác minh chính xác).

### REQ-AUDIT-002 — Nhật ký nghiệp vụ (Business Audit Trail)

- **Mô-đun**: Nhật ký nghiệp vụ
- **Mục đích**: Dấu vết "ai thay đổi gì, khi nào, vì sao" dễ đọc, xuyên suốt các thay đổi PO/Session/số lượng/ngoại lệ.
- **Đối tượng thực hiện**: `business_audit.view` — do manager, supervisor nắm giữ (không trực tiếp admin trong bảng cấp quyền, dù cơ chế bypass của admin khiến nó truy cập được trên thực tế — §3.2/§3.3).
- **Điều kiện tiên quyết**: đã có thay đổi nghiệp vụ xảy ra.
- **Đầu vào**: param filter (loại entity, khoảng ngày, người thực hiện).
- **Kích hoạt bởi**: `GET /audit-logs`.
- **Luồng chính**: đọc chính các dòng audit mà mọi hành động thay đổi trạng thái trong tài liệu này ghi (REQ-PO-*, REQ-SESS-*, REQ-EXC-* đều tham chiếu tới đây).
- **Kết quả mong đợi**: `200` kèm danh sách thay đổi dễ đọc, đã lọc.
- **Chuyển trạng thái**: N/A (chỉ đọc).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: chưa xác nhận N/A.
- **Ranh giới**: chưa xác nhận N/A.
- **Quyền**: manager, supervisor (và admin qua bypass); operator không có, viewer không có (theo bảng cấp quyền §3.2 — cả hai đều không được liệt kê cho `business_audit.view`).
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: đây CHÍNH LÀ view audit.
- **Liên quan**: mọi field **Nhật ký kiểm toán** trên các yêu cầu khác của Phần B đều đổ vào màn hình này.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, RBAC.

## 15.17 Hành vi API xuyên suốt (`REQ-API-*`)

### REQ-API-001 — Idempotency (chống áp dụng trùng)

- **Mô-đun**: Xuyên suốt
- **Mục đích**: Đảm bảo một lệnh ghi bị gọi lại (mạng chập chờn, kiosk retry) không bao giờ bị áp dụng hai lần.
- **Đối tượng thực hiện**: bất kỳ caller nào của một endpoint có khóa idempotency (start, finish, group-finish, adjust).
- **Điều kiện tiên quyết**: một `request_id` giống hệt đã được xử lý thành công một lần trước đó.
- **Đầu vào**: payload giống hệt bao gồm cùng `request_id`.
- **Kích hoạt bởi**: bất kỳ cái nào trong REQ-SESS-001/002/003/004.
- **Luồng chính**: server nhận diện `request_id` trong `kiosk_idempotency`, trả về response gốc đã lưu thay vì xử lý lại.
- **Kết quả mong đợi**: body response giống hệt lần gọi đầu, kèm thêm `idempotent_replay: true`.
- **Chuyển trạng thái**: không có gì ở lần gọi lại (đã áp dụng ở lần gọi đầu).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: N/A — đây tự nó là một cơ chế ngăn lỗi.
- **Ranh giới**: cùng `request_id` được dùng lại với payload **khác** — xác nhận server trả về đúng response gốc đã lưu (bỏ qua payload mới) thay vì báo lỗi hoặc áp dụng payload mới (xác minh hành vi chính xác, đây là một case biên có ý nghĩa).
- **Quyền**: N/A (độc lập với kiểm tra quyền).
- **Đồng thời**: đây chính xác là cơ chế an toàn đồng thời (NFR-001).
- **Nhật ký kiểm toán**: không có dòng audit trùng lặp khi replay.
- **Liên quan**: NFR-001, REQ-SESS-001/002.
- **Độ ưu tiên**: P0.
- **Khía cạnh kiểm thử**: positive, boundary (case payload không khớp), concurrency.

### REQ-API-002 — Thứ tự lock-PO-trước (chống deadlock)

- **Mô-đun**: Xuyên suốt
- **Mục đích**: Ngăn deadlock khi ghi đồng thời chạm vào các Operation của cùng một PO.
- **Đối tượng thực hiện**: bất kỳ cặp lệnh gọi start/finish/adjust/auto-close đồng thời nào dưới cùng một PO.
- **Điều kiện tiên quyết**: hai hoặc nhiều lệnh gọi đồng thời nhắm vào các Operation khác nhau dưới cùng một PO.
- **Đầu vào**: N/A (đây là một đảm bảo implementation nội bộ, kiểm thử qua đồng thời, không phải đầu vào của một request đơn).
- **Kích hoạt bởi**: load test đồng thời gửi các lệnh start/finish đồng thời qua nhiều Operation của một PO.
- **Luồng chính**: mọi đường ghi đều lock dòng PO **trước tiên**, trước bất kỳ lock dòng nào khác, theo một thứ tự cố định.
- **Kết quả mong đợi**: mọi lệnh gọi cuối cùng đều hoàn tất (tuần tự hóa, không deadlock); không có lệnh nào timeout do xung đột thứ tự lock.
- **Chuyển trạng thái**: N/A (đây là một đảm bảo phi chức năng về *cách* các chuyển trạng thái xảy ra dưới tải).
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: một lỗi deadlock xuất hiện dưới tải đồng thời sẽ là một **hồi quy (regression)** của đảm bảo này.
- **Ranh giới**: trường hợp xấu nhất thực tế — nhiều kiosk cùng chạm vào nhiều Operation của *cùng* một PO cùng lúc (thời điểm đầu ca bận rộn) — chính xác là kịch bản tính năng này tồn tại để giữ đúng.
- **Quyền**: N/A.
- **Đồng thời**: đây **chính là** yêu cầu về đồng thời (NFR-002).
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: NFR-002.
- **Độ ưu tiên**: P0 (quan trọng cho ổn định production, không chỉ là điểm cộng).
- **Khía cạnh kiểm thử**: concurrency (load test).

### REQ-API-003 — Hợp đồng Health/Readiness

- **Mô-đun**: Xuyên suốt / Deploy
- **Mục đích**: Cho công cụ deploy và QA một tín hiệu liveness+readiness đáng tin cậy, không cần xác thực.
- **Đối tượng thực hiện**: không xác thực (script deploy, giám sát).
- **Điều kiện tiên quyết**: tiến trình app đang chạy.
- **Đầu vào**: không có.
- **Kích hoạt bởi**: `GET /api/system/ready`, `GET /api/system/version`.
- **Luồng chính**: `/ready` kiểm tra kết nối DB và báo cáo `version`, `commit`, `migration_head`, `server_role`, `db_ok`, `schema_version`; `/version` chỉ trả field xác định từ mã nguồn.
- **Kết quả mong đợi**: `200 {"ok": true, "status": "ready", ...}` khi khỏe.
- **Chuyển trạng thái**: N/A.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: DB không truy cập được → `ok:false`/status chưa ready (cấu trúc chính xác: xác minh với hợp đồng thật đang chạy thay vì giả định).
- **Ranh giới**: N/A.
- **Quyền**: **không xác thực theo chủ đích** — không gắn cờ đây là lỗ hổng bảo mật.
- **Đồng thời**: N/A.
- **Nhật ký kiểm toán**: N/A.
- **Liên quan**: NFR-006/007/008. **Lưu ý quan trọng**: field của `/api/system/version` không bao giờ định danh *máy chủ vật lý nào* đã trả lời — không dùng nó để kết luận hai endpoint là "cùng một server" (một điều tra thật, đã xác nhận trong lịch sử hệ thống này từng phát hiện hai host thực sự khác nhau báo JSON version giống hệt nhau từng byte).
- **Độ ưu tiên**: P0 (quan trọng cho pipeline deploy).
- **Khía cạnh kiểm thử**: positive, negative (case DB down).

### REQ-API-004 — Chính sách thử lại phía client (chỉ lỗi tạm thời, không bao giờ ghi hai lần)

- **Mô-đun**: Xuyên suốt / frontend (`static/core/net.js`)
- **Mục đích**: Lỗi mạng tạm thời phải tự hồi phục mà người vận hành không thấy gì, và không bao giờ được biến một lệnh ghi thành hai.
- **Đối tượng thực hiện**: mọi màn trình duyệt — admin app và Kiosk web dùng CHUNG một lớp gọi mạng.
- **Điều kiện tiên quyết**: một request hỏng trong lúc người dùng đang ở trên màn.
- **Đầu vào**: N/A (đây là chính sách về cách gửi lại, không phải payload).
- **Kích hoạt bởi**: `fetch` reject (network `TypeError`, connection reset, DNS tạm thời, mất mạng), request quá thời gian chờ (15s cho đọc / 30s cho ghi), hoặc phản hồi mang mã 408/425/429/500/502/503/504.
- **Luồng chính**: lớp dùng chung CHỈ thử lại GET/HEAD — hoặc một lệnh ghi tự khai `idempotent: true`, điều chỉ được phép khi payload mang `request_id` thuộc phạm vi REQ-API-001 — tối đa 3 lần, backoff lũy tiến kèm jitter ±25% (≈300–500 ms → 1 s → 2 s). `Retry-After` được tôn trọng khi nó dài hơn backoff tự tính; `Retry-After` vượt 10 s thì DỪNG thử lại ngay thay vì treo giao diện chờ.
- **Kết quả mong đợi**: lần thử lại thành công thì màn cập nhật bình thường và KHÔNG nói gì về lần hỏng.
- **Chuyển trạng thái**: không — một lệnh ghi idempotent được gửi lại sẽ nhận lại phản hồi đã lưu theo REQ-API-001 thay vì áp dụng lần thứ hai.
- **Kiểm tra hợp lệ**: N/A.
- **Lỗi**: 400/401/403/404/409/422 **không bao giờ** được thử lại — đó là câu trả lời dứt khoát của server. 401 vào luồng đăng nhập nhiều nhất một lần mỗi trang (có chốt chống lặp, và không bao giờ kích hoạt từ chính `/login`).
- **Ranh giới**: đúng tình huống sinh ra yêu cầu này — một POST/PATCH/DELETE **không có** `request_id` hỏng sau khi server đã áp dụng xong. Chỉ gửi đúng một lần; người dùng được báo, và quyền quyết định gửi lại là của họ.
- **Quyền**: N/A.
- **Đồng thời**: các GET trùng nhau đang bay được gộp làm một; một request bị thay chỗ bởi request mới hơn trong cùng slot (đổi bộ lọc) hoặc thuộc về màn người dùng đã rời sẽ bị huỷ và kết thúc bằng **không gì cả** — không thành công cũng không lỗi, nên một phản hồi về muộn không thể vẽ đè mà cũng không thể báo động.
- **Nhật ký kiểm toán**: N/A — một lần replay idempotent không sinh dòng audit trùng (REQ-API-001).
- **Liên quan**: REQ-API-001 (dedupe phía server là ĐIỀU KIỆN TIÊN QUYẾT để được thử lại một lệnh ghi), REQ-UI-020 (thứ người dùng nhìn thấy), NFR-001.
- **Độ ưu tiên**: P1.
- **Khía cạnh kiểm thử**: positive, negative, boundary, concurrency.

---

# PHẦN C — Quy Tắc Nghiệp Vụ (Business Rules)

Đánh số độc lập `BR-###`; một `REQ-*` có thể trích dẫn một hoặc nhiều rule.

| ID | Quy tắc | Kiểm thử được như |
|---|---|---|
| BR-001 | Role `admin` bỏ qua toàn bộ bảng quyền đối với các quyền nghiệp vụ thông thường — luôn được phép. | Case biên REQ-SYS-001 |
| BR-002 | `super_admin` được thừa hưởng cơ chế bypass nghiệp vụ của `admin` nhưng truy cập System Console đòi hỏi đúng chuỗi role, không bao giờ thỏa mãn bởi `admin`. | REQ-SYS-003 |
| BR-003 | Một nhân viên được giữ **nhiều session `OPEN` cùng lúc trên các Operation khác nhau**, nhưng **không bao giờ hai session `OPEN` trên cùng một Operation** — ép ở mức DB, không chỉ ở mức app (migration 0054). | Case biên REQ-SESS-001 |
| BR-004 | Một Operation phía dưới có bật input-flow không thể `start()` cho tới khi Operation nguồn phía trên đã có **ít nhất một session được start** (không nhất thiết đã finish). | REQ-SESS-001 |
| BR-005 | `qty=0` khi finish không bao giờ bị từ chối; nếu session đã mở > 4h, nó bị gắn cờ `ZERO_QUANTITY_LONG` để review, không bị chặn. | REQ-SESS-002, REQ-EXC-001 |
| BR-006 | `rework_qty` không bao giờ được vượt quá `defect_qty`, ép cả khi finish lẫn adjust. | Case biên REQ-SESS-002/004 |
| BR-007 | Một session `CLOSED` **không bao giờ** bị xóa, kể cả khi bị loại khỏi báo cáo — lịch sử/audit là vĩnh viễn; "loại trừ" chỉ làm nó ngừng tính vào tổng hợp. | REQ-SESS-007 |
| BR-008 | Auto-close là một vòng đời riêng biệt, không phải finish thủ công ngụy trang — phân biệt được sau này qua `close_reason`/`closed_by_system`, và bắn một domain event khác. | REQ-SHIFT-002 |
| BR-009 | Một session bị auto-close có `quantity_confirmed=FALSE` cho tới khi một sửa đổi của con người xác nhận lại; bất kỳ sửa đổi nào cũng luôn đặt lại thành `TRUE`. | REQ-SHIFT-002, REQ-SESS-004 |
| BR-010 | "Loại khỏi báo cáo" chỉ ảnh hưởng tới **tổng hợp**; bản thân trạng thái của session và sự hiện diện của nó trong lịch sử/audit không đổi. | REQ-SESS-007 |
| BR-011 | Ràng buộc dòng vật tư/input-flow: một Operation đích không thể tiêu thụ nhiều hơn số lượng GOOD (hoặc REWORK, theo `input_source_kind` đã cấu hình) từ nguồn của nó so với `source.produced − đã_phân_bổ_ở_chỗ_khác`. | REQ-SESS-002 (finish, kiểm tra vật tư) |
| BR-012 | Phụ thuộc Operation là hai quan hệ độc lập: một **predecessor** thuần thời gian/thứ tự (chỉ cần tồn tại) và một **input source** số lượng (phải có session đã start) — cùng một Operation có thể là cả hai, khi đó chỉ quy tắc input-source chặt hơn được áp dụng. | REQ-SESS-001 |
| BR-013 | Sửa toàn bộ session hỗ trợ optimistic concurrency qua `expected_updated_at` — một sửa đổi cũ bị từ chối, không bao giờ âm thầm bị ghi đè. | REQ-SESS-005 |
| BR-014 | Xóa PO/Part bị từ chối bất cứ khi nào có bất kỳ Operation con nào có lịch sử sản xuất thật, nêu rõ (các) loại tìm thấy. | REQ-PO-004, REQ-PART-002 |
| BR-015 | `fingerprint` của một bản ghi Trung tâm ngoại lệ là duy nhất **trong khi đang active**; cùng điều kiện xảy ra lại sau khi một bản ghi trước đó đã resolved/ignored sẽ tạo một bản ghi mới, không bao giờ hồi sinh bản ghi cũ. | REQ-EXC-001 |
| BR-016 | Một request UI cũ, đã bị thay thế không bao giờ được phép ghi đè kết quả render của một request mới hơn. | REQ-DASH-002 |
| BR-017 | Toán học timezone/ca luôn tính theo phút-tương-đối-theo-ca so với timezone của site, không bao giờ trừ wall-clock ngây thơ — bắt buộc cho ca qua đêm (cross-midnight). | REQ-SHIFT-001 |
| BR-018 | Truy vấn KPI/báo cáo/phát hiện ngoại lệ dùng chung một điều kiện lọc (`status='CLOSED' AND NOT excluded_from_reports`) thay vì mỗi cái tự viết riêng. | REQ-PROD-001, REQ-EXC-001 |
| BR-019 | "Chờ sửa" là nhóm sửa được do công nhân khai trừ đi phần đã xử lý (`rework_qty − repaired_qty − scrap_qty`), và mọi màn hình đều lấy từ một hàm dùng chung thay vì tự viết lại công thức. Hàng NG công nhân **không** khai là sửa được thì là Phế, không bao giờ là chờ sửa. | REQ-RWK-001 |
| BR-020 | Một lần sửa không bao giờ ghi đè khai báo của công nhân: `rework_qty` cố định từ lúc finish, và `repaired_qty + scrap_qty ≤ rework_qty` được DB ép buộc để mỗi sản phẩm rời nhóm chờ sửa đúng một lần. | REQ-RWK-001, REQ-RWK-002 |
| BR-901 | Mọi lần thử đăng nhập (thành công hay thất bại) đều ghi một dòng audit trail (`LOGIN_SUCCESS`/`LOGIN_FAILED`); password gửi lên không bao giờ được log dưới bất kỳ hình thức nào, bất kể kết quả. | REQ-AUTH-001 |
| BR-902 | Một lần đăng xuất chủ động không bao giờ được phép bật ngay lại thành một session đã xác thực kể cả khi autologin đang bật — nút đăng xuất của chính app luôn tự thêm `?noauto=1`. | REQ-AUTH-002/005 |
| BR-903 | Autologin yêu cầu `MESFLOW_ENV != production`, **hoặc** cả điều kiện đó không thỏa **và** một cờ thứ hai tường minh (`MESFLOW_TEST_AUTO_LOGIN_ALLOW_PRODUCTION=1`) — không bao giờ chỉ thỏa mãn bởi cờ cơ bản trên một môi trường gắn cờ production. | REQ-AUTH-004 |
| BR-904 | Chuyển nhanh persona ánh xạ tới một username **đúng bằng đúng nghĩa đen** tên persona, từ một allowlist 5 giá trị cố định — không bao giờ là một username tùy ý, không bao giờ là `super_admin`. | REQ-AUTH-004 |
| BR-905 | Một lần thử autologin bị từ chối (guard fail) luôn tới được luồng audit/log dưới dạng cảnh báo bảo mật, cả lúc khởi động tiến trình (nếu tổ hợp rủi ro được cấu hình) lẫn ở mỗi lần thử bị từ chối riêng lẻ. | REQ-AUTH-004 |

---

# PHẦN D — Yêu Cầu Chấp Nhận UI/UX

Chỉ giới hạn ở **hành vi mà một agent QC có thể kiểm tra máy móc được**
— không đánh giá chủ quan kiểu pixel-perfect.

| ID | Yêu cầu |
|---|---|
| REQ-UI-001 | Mọi checkbox/radio trên cùng một form phải render với chiều rộng/chiều cao đã tính (px) giống hệt mọi checkbox/radio khác trên cùng form đó. |
| REQ-UI-002 | Một field mà giá trị luôn ngầm định đúng theo quy tắc nghiệp vụ hiện tại thì không được hiển thị như một tùy chọn bật/tắt được — không để lại bề mặt cấu hình chết. |
| REQ-UI-003 | Trang đăng nhập luôn hiển thị bố cục chia đôi màn hình cố định: panel thương hiệu/ngữ cảnh (bên trái) với tagline sản phẩm và footer version, và form đăng nhập (bên phải) — hiện diện bất kể trạng thái autologin. |
| REQ-UI-004 | Một role không có quyền `.view` của một trang (§2/§3.3) sẽ không hiển thị mục sidebar của trang đó — biến mất hẳn, không phải bị mờ/disable. |
| REQ-UI-005 | Viewport desktop chính được hỗ trợ là chính xác 1366×768 — mọi QA về layout phải bao gồm đúng độ phân giải này. |
| REQ-UI-006 | Ma trận breakpoint responsive tối thiểu cho bất kỳ kiểm tra "không bị vỡ" ở cấp trang nào: 1920×1080, 1366×768, 390×844 (mobile). |
| REQ-UI-007 | Tương tác modal/drawer để sửa exception/session không tự đóng khi lưu — người dùng phải thấy trạng thái trước/sau đã lưu rồi tự đóng. |
| REQ-UI-008 | Các phần tử sticky (ví dụ header nhóm PO của Production Schedule) không được nhân đôi khi cuộn và phải xếp lớp đúng thứ tự z-index. |
| REQ-UI-009 | Trạng thái filter và vị trí cuộn phải giữ nguyên qua một lần làm mới dữ liệu — một lần refresh không bao giờ được phép âm thầm reset filter của người dùng hay nhảy cuộn về đầu trang. |
| REQ-UI-010 | Trạng thái rỗng hiển thị thông báo tiếng Việt tường minh (ví dụ "Không có Session hoàn thành trong khoảng ngày đã chọn") thay vì một khung trống. |
| REQ-UI-011 | Bất kỳ hành động tự động bất đồng bộ nào (ví dụ POST của autologin) đều phải hiện văn bản trạng thái tường minh trong lúc chờ, không phải một khoảng chờ im lặng không nhãn. |
| REQ-UI-012 | Ngôn ngữ giao diện là tiếng Việt xuyên suốt app quản trị — một chuỗi tiếng Anh trong label/lỗi/toast hướng người dùng là một lỗi. |
| REQ-UI-013 | **Ngôn ngữ thị giác của khối nội dung là "soft rounded industrial SaaS"**: card / list item / panel / section / vỏ bảng bo góc rõ và mềm, viền rất nhẹ, đổ bóng vừa đủ để phân lớp (không bóng nặng), nền sáng. Cùng một LOẠI khối phải cho cùng `border-radius` / `border` / `background` / `box-shadow` đã tính, bất kể nó nằm ở màn nào. |
| REQ-UI-014 | **Thang bo góc là canonical, ba bậc, không có bậc thứ tư tuỳ hứng**: `--radius-surface` (12px — khối nội dung ngoài cùng: card, list item, panel, section, vỏ bảng), `--radius-surface-row` (8px — khối LỒNG bên trong một surface: row của card-list, subrow, ô inset), `--radius-control` (8px — input, select, button, chip). Lớp phủ (modal/sheet) dùng bậc riêng `--radius-overlay` (16px) vì nó nổi trên mặt phẳng khác. Một surface KHÔNG được tự phát minh giá trị bo góc bằng số cứng. |
| REQ-UI-015 | **Cái gì PHẢI giống và cái gì ĐƯỢC khác, quyết định bởi ngữ nghĩa chứ không bởi màn hình**: (a) mọi card/list item = cùng một mặt, bo `--radius-surface`; (b) row của BẢNG dữ liệu dày có thể phẳng bên trong, nhưng vỏ ngoài của bảng phải cùng ngôn ngữ bo tròn; (c) khối lồng / subrow / nguồn-đầu-vào dùng `--radius-surface-row` và inset (thụt lề hoặc `border-left`), không tự bo như khối ngoài; (d) khối Part cố ý dùng viền đậm hơn (`--border-block`) để thấy ranh giới giữa các Part; (e) thứ bậc chữ thống nhất: tiêu đề là chữ chính, metadata nhỏ và mờ, hành động nằm bên phải. |
| REQ-UI-016 | Nhóm sidebar có thể chứa tiêu đề nhóm con (ví dụ `Quản trị › Theo dõi & Nhật ký`). Tiêu đề nhóm con chỉ hiện khi role hiện tại mở được ít nhất một mục bên dưới nó — role không có quyền nào trong nhóm con sẽ không thấy cả mục lẫn tiêu đề. Chuyển một trang sang nhóm nav khác KHÔNG bao giờ đổi ai được mở nó: hiển thị vẫn do đúng `PAGE_PERMISSION` sẵn có của trang đó quyết định. |
| REQ-UI-017 | **Danh sách bản ghi nhiều dữ kiện là DANH SÁCH THẺ, không phải bảng nhiều cột**: khi mỗi bản ghi mang nhiều dữ kiện không đồng dạng (tiến độ, người đang làm, sản lượng, trạng thái cần quyết định), danh sách phải là các THẺ ĐỘC LẬP — mỗi thẻ bo `--radius-surface`, viền khép kín bốn cạnh, nền/đổ bóng của mặt thẻ chuẩn, và các thẻ TÁCH nhau bằng `gap` dọc lấy từ thang spacing. Không hàng tiêu đề kiểu bảng, không đường kẻ ngang chia dòng, và ở màn hẹp KHÔNG được cuộn ngang để đọc một bản ghi. Trong thẻ, thứ bậc là: tên bản ghi = chữ chính bên trái; mã/PO/Part = chữ phụ; dữ kiện định lượng (thời gian/session/trạng thái) căn phải. Dải màu trạng thái vẽ bằng `::before`, không bằng `border-left` (rule quét surface đặt `border:...!important`, nên `border-left` trên thẻ bị quét không hiển thị). |
| REQ-UI-018 | **Nút "Lên đầu trang" là primitive DÙNG CHUNG cho mọi màn dài**, không phải nút riêng của một màn. Chỉ hiện khi trang DÀI hơn 1.5 viewport VÀ người dùng đã cuộn quá 1.5 viewport; ẩn khi ở gần đỉnh; ẩn hẳn khi có modal/drawer đang mở (không chỉ dựa vào z-index, vì nút vẫn bắt được click ở vùng không bị che). Đặt ở góc phải dưới, tôn trọng `env(safe-area-inset-*)` để không nằm dưới thanh gạt home của iPhone, vùng bấm tối thiểu 44px, cuộn mượt (`smooth`) trừ khi người dùng bật giảm chuyển động, và trả tiêu điểm bàn phím về đầu nội dung. |
| REQ-UI-019 | **Màn nhiều PO x nhiều Operation phải progressive disclosure, không mất thông tin**: tầng đầu là tóm tắt toàn xưởng (PO đang chạy, PO trễ/nguy cơ, Operation, NG/cần sửa); mỗi PO là một thẻ bo `--radius-surface` với header nêu rõ mã PO, mô tả, % tiến độ, trạng thái và hạn; mặc định chỉ mở TỐI ĐA một PO (PO được chọn qua bộ lọc/URL, nếu không thì PO cần chú ý nhất) và có "Mở tất cả"/"Thu gọn". Thu gọn là GIẤU chứ không phải cắt dữ liệu: số thẻ PO và số dòng Operation trong DOM không đổi. Dùng `<details>/<summary>` thật để bàn phím, screen-reader và Ctrl+F của trình duyệt hiểu sẵn. Có tìm nhanh theo PO/Part/Operation và lọc theo trạng thái OP, trạng thái bộ lọc đi theo URL. |
| REQ-UI-020 | Lỗi mạng tạm thời KHÔNG BAO GIỜ được hiện ra dưới dạng exception thô của trình duyệt. Trong lúc một request đọc đang được thử lại, màn **giữ nguyên dữ liệu đang hiển thị** và chỉ hiện một chỉ báo nhỏ `Đang kết nối lại…` — một nhịp tự làm mới hỏng không bao giờ được thay nội dung đã vẽ bằng khối lỗi. Chỉ khi hết lượt thử lại mới có thông báo, và nó là đúng một trong ba câu tiếng Việt: `Mất kết nối mạng` (trình duyệt báo offline), `Máy chủ tạm thời không phản hồi` (500/502/503/504), `Kết nối chưa ổn định, vui lòng thử lại` (mọi lỗi mạng/quá thời gian chờ còn lại). `Failed to fetch` — hay bất kỳ chuỗi exception thô nào — lọt ra bề mặt người dùng là một defect (REQ-UI-012). Lỗi nghiệp vụ 4xx giữ nguyên câu tiếng Việt của server. Trạng thái lỗi cuối cùng có nút `Thử lại` và tự nạp lại khi trình duyệt online trở lại. |
| REQ-UI-021 | **Rail điều hướng trái là MỘT mặt tối với MỘT thang trạng thái.** Mọi hàng điều hướng — mục cấp một, nút nhóm, mục con, tiêu đề nhóm con — nằm trên chính nền navy của rail (`--nav-surface`); một mặt sáng hay trắng ở bất kỳ đâu trong rail là defect, kể cả khi nó là một `<button>` rơi về mặt nút mặc định của trình duyệt. Màu điều hướng CHỈ đến từ các token `--nav-*` trong khối `:root` duy nhất — không rule nào chạm hàng điều hướng được mang mã màu viết cứng, và mọi khai báo nền `.app-sidebar` trỏ về cùng một token. Bốn trạng thái phải phân biệt được ngay bằng mắt, và chúng khác nhau về HƯỚNG chứ không chỉ về độ đậm: nhóm đang mở (`--nav-surface-open`) và hàng dưới con trỏ (`--nav-surface-hover`) LÕM xuống dưới mặt rail, còn hàng ứng với trang đang mở NỔI lên (`--nav-surface-active`) và là hàng DUY NHẤT mang thanh accent `inset 3px var(--nav-accent)` — giống hệt nhau ở rail mở rộng và rail thu gọn. Chữ điều hướng giữ tương phản ≥4.5:1 ở mọi trạng thái, kể cả dòng mô tả của mục con; focus bàn phím vẽ vòng riêng bằng `--nav-accent` thay cho vòng chung vốn gần như không thấy trên nền navy; nhóm xổ được phải khai `aria-expanded` đi cùng trạng thái thị giác. |
| REQ-UI-022 | **Danh sách Production Order là DANH SÁCH THẺ, không phải bảng** (bản áp dụng của REQ-UI-017 cho danh sách PO). Mỗi PO trên `/app?page=production-orders` là một `.po-card` riêng: viền đóng đủ bốn cạnh, có nền riêng và shadow nhẹ, bo góc bằng token canonical `--radius-surface` (không bao giờ viết cứng px). Hai thẻ liền nhau cách nhau bằng KHOẢNG CÁCH DỌC THẬT (> 0px) do khung danh sách cấp — một `border-bottom` chạy xuyên suốt KHÔNG thoả điều kiện này. Bên trong thẻ, phân cấp là cố định: mã PO là tiêu đề chính, tên sản phẩm nằm dưới; còn trạng thái, ưu tiên, template nguồn và mốc bắt đầu/kết thúc dự kiến là metadata PHỤ, cỡ chữ nhỏ hơn tiêu đề; khối thao tác gọn (nhiều nhất một primary theo trạng thái, cộng menu thao tác phụ, theo đúng quy tắc row-menu của REQ-UI-018). Mọi biến thể trạng thái đi qua CÙNG một renderer, nên DRAFT/PLANNED/RELEASED/IN_PROGRESS/PAUSED/COMPLETED/CANCELLED đều là thẻ — kể cả những trạng thái không có nút primary. Ở 390px danh sách không được trượt ngang và không được giấu trạng thái/hạn/thao tác sau một thanh cuộn ngang: thẻ xuống một cột và mọi thông tin vẫn đọc được tại chỗ. Yêu cầu này KHÔNG đụng tới business logic — lọc, sắp xếp, phân trang, bấm mở PO, RBAC và deep-link `?po_id=` giữ nguyên hành vi cũ. |
| REQ-UI-023 | **Trên điện thoại, bộ lọc của "Tiến trình sản xuất" là CÔNG CỤ, không phải nội dung** (bản áp dụng của REQ-UI-019 cho màn Gantt). Ở bề rộng <= 700px, `/app?page=production-schedule` chỉ giữ TỐI ĐA MỘT hàng gọn sticky (44-60px) ngay dưới workspace header: nút `Bộ lọc` kèm số bộ lọc đang bật, một dòng tóm tắt tình hình xưởng, và nút cập nhật. Khối lọc chi tiết — các ô lọc, bốn thẻ KPI tóm tắt và chú giải màu — KHÔNG được nằm thường trực trong dòng chảy sticky; nó mở ra thành một tấm nằm NGOÀI dòng chảy (`position:fixed`), không bao giờ che kín viewport (vẫn thấy một dải danh sách bên dưới), có nút đóng rõ ràng, tự cuộn bên trong với `overscroll-behavior:contain`, và tự đóng sau khi người dùng đã chọn xong một giá trị lọc (gõ vào ô tìm nhanh thì KHÔNG đóng). Offset sticky cấp cho header từng nhóm PO (`--schedule-toolbar-height`) phải bám đúng chiều cao THẬT của hàng sticky đó, để mở tấm lọc không bao giờ đẩy header PO ra ngoài màn hình. Sau khi đóng tấm lọc, phần màn hình còn lại dưới cụm chrome sticky cấp trang (workspace header + thanh lọc) phải còn ít nhất 70% chiều cao viewport cho chính Gantt. Vuốt dọc, lăn chuột hoặc kéo con trỏ BẮT ĐẦU trên thanh công cụ, trên bộ lọc, hoặc bên trong chart đều phải cuộn trang bình thường — không `touch-action`, `overflow` hay listener `preventDefault` nào được nuốt cử chỉ đó — trong khi vuốt ngang trong chart vẫn kéo được timeline, và chart không được sinh thêm một vùng cuộn DỌC lồng nhau. Trang không được tràn ngang ở 390px, 375px và 320px. Desktop (>700px) giữ nguyên: khối lọc đầy đủ vẫn nằm trong dòng chảy và hàng gọn không được vẽ ra. Yêu cầu này KHÔNG đụng tới business logic — lọc, tìm nhanh, mở/thu gọn, tự làm mới, trạng thái URL `?po=/?q=/?opstate=` và RBAC giữ nguyên hành vi cũ. |

**Không bao phủ / không khẳng định**: audit khả năng tiếp cận
(accessibility) về điều hướng bàn phím/thứ tự focus, gắn nhãn cho
screen-reader, tỷ lệ tương phản màu — không có tiêu chuẩn
accessibility chính thức nào được xác nhận cho hệ thống này (khoảng
trống §21); coi mọi thứ ngoài "nhãn phân biệt được với giá trị, không
chỉ dựa vào màu sắc" là khám phá (exploratory), không phải pass/fail.

---

# PHẦN E — Hành Trình Người Dùng Đầu-Cuối (End-to-End Journey)

Mỗi journey chuyển đổi trực tiếp được thành một testcase E2E dùng
schema ở §20. Mọi giá trị tham chiếu đều lấy được từ dữ liệu mẫu §13.

### JOURNEY-001 — Admin dựng một PO từ Template tới khi một Operation được thao tác

1. Admin đăng nhập (REQ-AUTH-001). **Kỳ vọng**: vào trang `overview`, sidebar đầy đủ (§2).
2. Admin mở `TPL-DEMO-01` (§13.2), xác nhận cây của nó (REQ-TPL-001). **Kỳ vọng**: `GET /templates/<id>/validate` (REQ-TPL-002) không báo lỗi.
3. Admin khởi tạo nó (REQ-PO-001). **Kỳ vọng**: PO mới `PO-DEMO-001` tồn tại, `status=PLANNED`, Part/Operation đã copy.
4. Supervisor Start PO (REQ-PO-002). **Kỳ vọng**: `status→IN_PROGRESS`; mọi Operation con trở nên thao tác được tại kiosk.
5. Nhân viên `EMP-DEMO-01` (active) quét vào qua Kiosk v2, start `OP-DEMO-01-CUT` (REQ-SESS-001/REQ-KIOSK-002). **Kỳ vọng**: Operation `→IN_PROGRESS` (quy tắc 2 §5.2).
6. Nhân viên finish với `good_qty=10` (REQ-SESS-002). **Kỳ vọng**: session `CLOSED`, `quantity_confirmed=TRUE`; nếu `good_qty ≥ plan_qty`, Operation `→COMPLETED`.
7. Dashboard được làm mới (REQ-DASH-001). **Kỳ vọng**: số liệu tiến độ PO phản ánh session vừa đóng.

### JOURNEY-002 — Kiosk dùng chung nhiều nhân viên nối tiếp (kịch bản tutorial bắt buộc)

1. Thiết bị Kiosk v2 ở `WAIT_EMPLOYEE`. Nhân viên A quét → `WAIT_OPERATION` → quét `OP-DEMO-01-CUT` → session start, thiết bị reset về `WAIT_EMPLOYEE` (REQ-KIOSK-002/003).
2. Nhân viên B quét ngay sau đó (session của A vẫn `OPEN`) → resolve hoàn toàn mới, `WAIT_OPERATION` → quét một Operation khác → session của chính B start, thiết bị reset lại.
3. Nhân viên C lặp lại tương tự. **Kỳ vọng**: tồn tại 3 session `OPEN` độc lập; lần quét lại sau đó của mỗi nhân viên trên cùng thiết bị này resolve về đúng session của họ, không bao giờ của người khác (bằng chứng cốt lõi của REQ-KIOSK-003).
4. Mỗi nhân viên lần lượt finish session của mình với số lượng đạt/lỗi khác nhau.
5. Mở báo cáo Năng suất nhân viên / Kiosk wallboard (REQ-PROD-001/REQ-KIOSK-004). **Kỳ vọng**: cả 3 nhân viên xuất hiện với số liệu đúng, độc lập.

### JOURNEY-003 — Quên nhập sản lượng → auto-close → admin xử lý

1. Operator start một session, không bao giờ finish nó (hết ca trong khi vẫn `OPEN`).
2. Hết giờ ca + thời gian ân hạn trôi qua; job reconciliation chạy (REQ-SHIFT-002). **Kỳ vọng**: session tự đóng, giữ nguyên số lượng đã có, `close_reason='AUTO_SHIFT_END'`, `quantity_confirmed=FALSE`.
3. Trung tâm ngoại lệ hiện nó ra (`SESSION_PAST_SHIFT_END` khi còn mở, hoặc `ZERO_QUANTITY_LONG` khi đã đóng nếu áp dụng — REQ-EXC-001).
4. Supervisor mở session, sửa đúng số lượng thật qua adjust kèm lý do (REQ-SESS-004). **Kỳ vọng**: `quantity_confirmed→TRUE`; có dòng audit + event `VALUE_CHANGED`; tiến độ Operation/PO reconcile đúng.

### JOURNEY-004 — Giao nhầm Operation → sửa/reassign → audit/báo cáo đúng

1. Một session bị lỡ start nhầm Operation.
2. Supervisor dùng transfer-operation (REQ-SESS-006). **Kỳ vọng**: session giờ thuộc đúng Operation; tiến độ cả Operation cũ lẫn mới đều reconcile (§5.2); audit ghi lại trước/sau.
3. Báo cáo của cả hai Operation phản ánh đúng sự sửa đổi — phần đóng góp của session di chuyển, không bao giờ nhân đôi.

### JOURNEY-005 — Session sai → loại trừ (exclude) → không ảnh hưởng báo cáo

1. Một session được xác định là rác (quét trùng/dữ liệu test).
2. Supervisor exclude nó kèm lý do (REQ-SESS-007/BR-010). **Kỳ vọng**: vẫn còn trong lịch sử, `excluded_from_reports=TRUE`; tiến độ Operation/PO, KPI, và phát hiện ngoại lệ đều ngừng tính nó.
3. Restore kèm lý do đảo ngược lại. **Kỳ vọng**: được tính lại từ lần reconcile tiếp theo trở đi.

### JOURNEY-006 — Ngoại lệ sản lượng 0/NG → Trung tâm ngoại lệ → resolve/xác nhận

1. Một session đóng 0/0 sau khi mở >4h. **Kỳ vọng**: `ZERO_QUANTITY_LONG` (MEDIUM) xuất hiện ở Trung tâm ngoại lệ (REQ-EXC-001).
2. Supervisor acknowledge nó (`OPEN→ACKNOWLEDGED`, REQ-EXC-002).
3. Supervisor sửa session trực tiếp từ chi tiết ngoại lệ (REQ-EXC-003). **Kỳ vọng**: việc sửa reconcile ngoại lệ — vì điều kiện sản lượng bằng 0 đã hết, ngoại lệ kết thúc ở AUTO_IGNORED (`cleared: true`), không cần resolve riêng.
4. Nếu điều kiện vẫn còn đúng, supervisor resolve ngoại lệ tường minh (`→RESOLVED`). **Kỳ vọng**: không còn "active" nữa (BR-015); một lần xảy ra lại mới sẽ mở một bản ghi mới, không bao giờ mở lại bản ghi này.

### JOURNEY-007 — Năng suất Nhân viên: dữ liệu session → KPI/bảng/wallboard phải khớp nhau

1. Seed 5 session mẫu ở §13.4 cho một nhân viên, bao phủ mọi case biên của công thức KPI.
2. `GET /reports/employee-productivity` (REQ-PROD-001). **Kỳ vọng**: số `completed_sessions`, trung bình `productivity_percent`, đúng chính xác theo công thức §8.
3. Vào chi tiết của nhân viên đó. **Kỳ vọng**: mọi session liệt kê khớp 1:1 với số đếm của summary.
4. So sánh với Kiosk wallboard (REQ-KIOSK-004) cho cùng khoảng/filter. **Kỳ vọng**: cùng số liệu nền, chỉ khác về cách trình bày/phân trang.

### JOURNEY-008 — RBAC theo từng persona

1. Dùng chuyển persona autologin (§12.2, chỉ trên sandbox không phải production), đăng nhập lần lượt từng role admin/manager/supervisor/operator/viewer.
2. Với mỗi role, thử mọi hành động ranh giới của từng module ở Phần B (ví dụ `operator` thử Start PO phải thành công theo quy tắc mở rộng ở §3.4; `viewer` thử bất kỳ route `.edit`/`.manage` nào phải `403`).
3. **Kỳ vọng**: mọi ranh giới trong bảng cấp quyền §3.2 (cộng các ngoại lệ §3.4) đều đúng chính xác, cả ở API (`403` kèm đúng mã `permission`) lẫn trên UI (mục nav biến mất, §3.3).

### JOURNEY-009 — Đi qua bộ dữ liệu sản xuất nhiều ngày, realistic (chuẩn tutorial)

1. Seed một bộ dữ liệu trải dài ≥5 ngày làm việc, ≥10 nhân viên, ≥3 PO, với thời lượng session phân bố theo định hướng hình dạng ở §13.4 (phần lớn 4–8h, phân bố năng suất tự nhiên trung bình quanh ~85%, không phải một giá trị đồng đều).
2. Đi qua lần lượt Dashboard → Quản lý Session → Năng suất nhân viên → Trung tâm ngoại lệ. **Kỳ vọng**: cùng số liệu nền nhất quán trên cả 4 màn hình cho cùng khoảng ngày (không có màn hình nào hiện một tổng PO/nhân viên/số lượng mâu thuẫn với màn khác).
3. Thể hiện tối thiểu mỗi loại một lần: một session hoàn thành bình thường, một session `OPEN` (đang thực hiện), một session bị auto-close, một session đã được sửa/adjust, và một bản ghi Trung tâm ngoại lệ đang active. **Kỳ vọng**: mỗi cái phân biệt được về mặt hình ảnh và số liệu trên màn hình liên quan.

---

# PHẦN F — Ma Trận Truy Vết (Traceability Matrix)

Chú giải: **A** = đã có coverage tự động (pytest/Playwright) tại thời
điểm viết, **P** = một phần, **—** = chưa tìm thấy coverage tự động.

| Nhóm yêu cầu | Coverage tự động hiện có (tên file) | Trạng thái |
|---|---|---|
| REQ-AUTH-001..003 (đăng nhập/session thật) | `tests/e2e/tutorial-video.spec.js` (mật khẩu thật), `test_local_8080_login_contract.py`, `test_internal_qa_login_contract.py` | A |
| REQ-AUTH-004/005 (autologin) | `tests/test_autologin_guard_unit.py`, `tests/integration/test_autologin_persona.py`, `tests/test_v6584431_production_hardening.py` | A |
| Ma trận RBAC §3 | `tests/integration/test_permission_matrix.py`, `test_super_admin_system_console.py`/`_unit.py`, `test_rbac_self_heal.py` | A (ở mức ma trận); bảng theo-từng-route đầy đủ của tài liệu này rộng hơn bất kỳ file test đơn lẻ nào hiện có |
| REQ-DASH-001/002 | `tests/e2e/overview-and-calendar.spec.js`, `overview-production-summary.spec.js`, `dashboard-employee-timeline.spec.js` | A |
| REQ-DASH-003 (Kiosk điều hành) | `tests/e2e/daily-dashboard-kiosk.spec.js`, `tests/test_daily_dashboard_kiosk_contract.py` | A |
| REQ-DASH-004 (chưa nhập ≠ 0; tên > mã) | `tests/e2e/qty-recorded-vs-zero.spec.js`, `tests/e2e/dashboard-op-name-hierarchy.spec.js`, `tests/e2e/row-text-hierarchy.spec.js` | A |
| REQ-DASH-005 (thang giờ timeline) | `tests/e2e/timeline-scale-density.spec.js` | A |
| REQ-PO-*, REQ-PART-*, REQ-TPL-* | `tests/e2e/catalog-crud.spec.js`, `catalog-visual.spec.js`, `template-ui.spec.js`; `test_p1_audit_2026_08_28.py`, `test_production_state_integrity.py`, `test_production_consistency_p1.py` | A (P cho quy tắc chuyển trạng thái PO ngoài enum, khoảng trống §5.3) |
| REQ-PO-005 (liệt kê Part/Operation trong phạm vi một PO) | `tests/integration/test_po_detail_operation_scope.py`, `tests/test_po_detail_fetches_scoped_data.py` | A |
| REQ-EMP-* | `tests/e2e/catalog-crud.spec.js` | P — chưa có file test riêng cho vòng đời nhân viên |
| REQ-SESS-* | `test_session_lifecycle_state_machine_property.py`, `test_session_lifecycle_observability_phase13.py`, `test_session_overlap_and_exceptions.py`, `test_shift_session_lifecycle.py`, `test_write_path_po_lock_contention.py`, `tests/e2e/session-management-*.spec.js` (3 file) | A |
| REQ-KIOSK-001 (v1) | `tests/test_public_kiosk_boundary_contract.py` (ranh giới công khai, mức mã nguồn), `tests/e2e/kiosk-public-no-login.spec.js` (trình duyệt thật, context trắng), `tests/integration/test_p0_scan_auth_and_support_op_rollups.py` (scan/start/finish ẩn danh đầu-cuối, idempotency khi gửi lại ẩn danh, và vế phủ định đi kèm: API quản trị vẫn 401/403), `tests/e2e/kiosk-setup-flow.spec.js`, `tests/e2e/kiosk-esp-parity.spec.js`, `tests/e2e/kiosk-quantity-entry-p0.spec.js`, `tests/e2e/kiosk-result-auto-return.spec.js` (vòng đời màn hình 15 giây, đồng hồ giả), `tests/test_kiosk_web_result_auto_return_15s.py`; phần còn lại gián tiếp qua `tests/e2e/mesflow.spec.js` | A |
| REQ-KIOSK-002/003 (v2) | `test_kiosk_v2_bootstrap_environment.py`, `test_kiosk_v2_disabled_identity_rejection.py`, `test_kiosk_v2_heartbeat_liveness.py`, `test_kiosk_v2_p0_device_authorization.py`, `test_kiosk_v2_reset_projection_safety.py`, `test_kiosk_v2_shared_terminal.py`, `test_legacy_kiosk_security_phase10.py`, `test_kiosk_offline_sync.py`, `test_offline_sync_concurrency_blocker6.py`, `test_offline_burst_gate14.py`, `test_offline_trusted_timestamp_phase7.py`, `test_kiosk_rebind_security_blocker2.py`, `test_kiosk_lookup_po_status.py` | A — module được test nhiều nhất hệ thống |
| REQ-KIOSK-004 (wallboard) | `test_employee_productivity_wallboard.py` (23 case), `tests/e2e/employee-productivity-wallboard.spec.js` | A |
| REQ-KIOSK-010 (kiosk điều hành, PO focus) | `tests/integration/test_kiosk_board_po_focus.py`, `tests/e2e/kiosk-po-focus.spec.js` | A |
| REQ-KIOSK-010 (tương phản vùng điều khiển kiosk) | `tests/e2e/kiosk-control-contrast.spec.js`, `tests/test_daily_dashboard_kiosk_contract.py` | A |
| REQ-KIOSK-011 (Kiosk web ↔ ESP v2 parity) | `tests/integration/test_kiosk_finish_repairable_contract.py`, `tests/e2e/kiosk-esp-parity.spec.js` (gồm nhóm "Ô XÁC NHẬN nằm bên phải" — đo toạ độ thật, cả ở 390px), `tests/test_kiosk_confirm_slot_position.py`, `docs/KIOSK_ESP_PARITY.md` | A |
| REQ-KIOSK-013 (Kiosk web an toàn khi chạm — chạm lặp không đi xuyên màn) | `tests/e2e/kiosk-double-tap-p0.spec.js` (desktop + Pixel 7; đo vùng không giao nhau, đường bàn phím mềm/IME, negative proof bằng mutation) | A |
| REQ-KIOSK-014 (quét được thì phải nhìn thấy được — kiosk ↔ màn hình điều hành) | `tests/integration/test_kiosk_scan_to_board_contract.py` (10 case: start PRODUCTION và start SETUP đều lên bảng, KPI đối chiếu DB, start bị từ chối không sinh task, PO tạm dừng, cô lập PO, hai OP trùng tên không tráo chỗ, `WF|OPID|`), `tests/test_kiosk_board_shows_everything_kiosk_can_start.py` (khoá `BOARD_TASK_TYPES == STARTABLE_TYPES` và giữ mặc định chỉ-sản-xuất của `daily_progress()`), `tests/e2e/daily-dashboard-kiosk.spec.js` (task mới lên màn trong nhịp làm mới, không reload; dòng việc hỗ trợ không mượn ô sản lượng) | A — negative proof: gỡ bản vá thì 3 bài đỏ (`assert 1 == 2` ở KPI), 7 bài canh vẫn xanh |
| REQ-KIOSK-015 (Kiosk web: phím xác nhận `Enter` + nhắc Num Lock; ESP KHÔNG đổi) | `tests/e2e/kiosk-web-enter-key.spec.js` (12 case: Enter và NumpadEnter đi hết luồng, một-bấm-một-hành-động, giữ/bấm liên tiếp lúc đang gửi vẫn đúng MỘT lượt, `#` không làm gì và không xuất hiện trong chữ, `*` vẫn quay lại, dòng nhắc nằm dưới hàng nút / không dịch khi lỗi hiện / 390px), `tests/e2e/kiosk-esp-parity.spec.js` + `tests/e2e/kiosk-double-tap-p0.spec.js` (luật bố cục đo được vẫn đúng), `tests/test_kiosk_confirm_slot_position.py`, `tests/test_web_kiosk_rework_v658442.py`, `tests/test_rework_visibility_v658444.py`, `tests/test_kiosk_choice_button_hidden_css.py` (nhãn + ánh xạ phím tĩnh), `docs/KIOSK_ESP_PARITY.md` §2.5 | A |
| REQ-KIOSK-016 (Mobile Kiosk: camera điện thoại là nguồn quét; kết quả hiện realtime trên camera + tiếng bíp iOS) | `tests/test_mobile_kiosk_camera_contract.py` (24 case: ranh giới không gọi API, cửa sổ chống trùng, dừng track, không gửi khung hình đi đâu, jsQR nạp động kèm SHA-256 ghim sẵn, manifest, không service worker, safe-area, bàn phím số ghi qua state sản lượng có sẵn, và 8 case mới: kết quả đi qua SỰ KIỆN chứ không phá ranh giới, thẻ là phần tử flex nên không che vùng quét, thẻ nói đủ loại/tên/bước tiếp, dọn thẻ khi về màn chờ, mở khoá audio trong cử chỉ chạm, cao độ tiếng thành công vs lỗi, bíp chỉ dành cho người đang dùng camera, đọc-được-mã khác quét-thành-công), `tests/e2e/kiosk-mobile-camera.spec.js` (25 case trên WebKit THẬT + iPhone 13, gồm ảnh QR PNG THẬT qua camera giả, và 4 case mới: PO chưa Start vẫn hiện tên + chuỗi thô, lỗi nằm bên cạnh, không gửi lệnh start; quét trúng thì có chuỗi thô và không có dòng lỗi; `/kiosk-mobile` chưa đăng nhập bị đẩy về login; API điện thoại trả 401 trong khi `/api/kiosk-web/scan` vẫn trả 400), `tests/test_kiosk_mobile_route_boundary.py` (14 case: chuyển hướng kèm ?next, 401 ở cả năm route điện thoại, User-Agent iPhone và kiosk token đều vô dụng, camera=(self) ở cả hai đường, manifest riêng, /kiosk vẫn công khai, uỷ quyền chứ không chép bản thứ hai, viewer không có kiosk.view), `tests/test_scan_result_survives_a_business_error.py` (13 case: trường `scanned` bổ sung ở PO-001/EMP-001, vắng mặt khi không nhận ra gì, không chạm WorkSessionRepository khi từ chối, chuỗi thô giữ nguyên và có mặt ở mọi lần công bố, textContent chứ không innerHTML) | A — negative proof: chạy 9 bài e2e mới + 8 bài tĩnh mới trên cây mã trước bản vá (71.0.0.307) thì 8/9 e2e và 8/8 tĩnh ĐỎ; bài canh "trạm cố định không phát tiếng nào" xanh ở cả hai bên đúng như thiết kế |
| REQ-KIOSK-001 (không nhảy layout vì loading trong luồng quét) | `tests/e2e/kiosk-scan-no-loading-layout-shift.spec.js` (đo bounding box vùng chính trước/trong/sau request bị làm chậm, ở 1280/820/390px; gồm cả lần tự làm mới nền 10 giây/lần bằng đồng hồ giả) | A — chỉ báo chờ phải không chiếm chỗ (`#demo-busy`, `position:absolute`), không chèn/xoá chữ chờ, không ẩn `#demo-content` giữa chừng |
| REQ-DASH-006 (lọc Dashboard theo PO + cầu nối Kiosk) | `tests/integration/test_dashboard_day_po_scope.py`, `tests/e2e/dashboard-po-filter.spec.js` | A |
| REQ-SHIFT-* | `test_shift_dashboard.py`, `test_shift_session_lifecycle.py`, `test_scheduling_time_p2.py`, `test_daily_progress_day_state_semantics.py` | A |
| REQ-EXC-* | `test_v67_exception_center.py`, `test_session_exception_workflow.py`, `test_session_exception_resolution_modal.py`, `test_session_audit_phase14.py`, `tests/e2e/exception-center-v67.spec.js`, `session-exception-detail-drawer.spec.js` | A |
| REQ-PROD-* | `tests/integration/test_employee_productivity.py` (14 case), `test_employee_productivity_wallboard.py` (23 case) | A |
| REQ-RWK-001/002, BR-019/BR-020 | `tests/integration/test_repair_pending_semantics.py` (14 case, chạy qua đúng đường finish của kiosk), `test_rework_queue_v1.py`, `test_rework_overview_rollup.py`, `test_rework_qr_kiosk_scan.py`, `test_rework_input_flow_supply.py`, `test_dashboard_po_summary.py`, `tests/test_repair_backlog_v6584422.py` | A |
| REQ-TPL-005 (import/export) | chưa tìm thấy file pytest riêng | — |
| REQ-TPL-007 (nhập Router: đọc hết field, tạo cả PO) | `tests/test_router_import_field_semantics.py` (36 case: đơn vị s/phút/giờ + biến thể, ví dụ 60 phút/180 s/6,5 h, 0 vs `-` vs trống, tổng thời gian giữ nguyên khi lệch, số lượng Part độc lập QTY), `tests/test_router_po_import_flow.py`, `tests/integration/test_migration_0052_router_source_semantics.py`, `reports/ROUTER_IMPORT_FIELD_AUDIT_6126_20260912.md` | A |
| REQ-TPL-008 (xuất Router: ô `QRCODE` quyết định chỗ dán) | `tests/test_router_qr_marker.py` (22 case: marker→Operation, vùng SETUP, marker mồ côi/trùng/thiếu, thu vừa và căn giữa, không đổi cỡ ô), `tests/test_router_qrcode_form_export.py` (14 case trên chính biểu mẫu của xưởng, marker ghi thẳng vào gói .xlsx gốc, kiểm trên FILE ĐÃ GHI RA RỒI MỞ LẠI), `tests/test_router_export_real_workbook.py` | A |
| REQ-TPL-006 (router: tự tạo OP Setup + xuất Excel kèm QR) | `tests/test_excel_router_setup_parser.py` (25 case), `tests/test_router_export_qr.py` (20 case, giải mã ngược ảnh QR), `tests/integration/test_router_setup_import_export.py` (19 case, API + PostgreSQL thật, gồm round-trip file thật), `tests/test_router_export_real_workbook.py` (12 case, chạy trên chính file 44 sheet của xưởng), `tests/e2e/template-import-setup-preview.spec.js` (8 case), `tests/test_excel_import_export_source.py` | A |
| REQ-QR-001 (payload nhãn QR Operation) | `tests/integration/test_qr_label_payload_is_scannable.py` (4 case: đổi mã, mơ hồ chéo cột, và hai ca giữ an toàn cho nhãn thường/SETUP) | A |
| REQ-SEARCH-* | `tests/e2e/session-management-dependent-filters.spec.js`, `production-schedule-sticky.spec.js` | A (cho đúng 2 màn hình đó) |
| REQ-TUT-* | `tests/e2e/tutorial-*.spec.js` (3 file), 5 file `test_v6584*.py` | A |
| REQ-SYS-001/002 | họ file `test_v69_system_health.py` | P |
| REQ-SYS-003 (System Console) | `test_super_admin_system_console.py`/`_unit.py` | A |
| REQ-AUDIT-* | `test_v66_session_service.py`, `test_v72_audit_operations_separation.py`, `test_v74_audit_presentation.py`, `tests/e2e/audit-operations-v72.spec.js`, `business-audit-v74.spec.js` | A |
| REQ-API-001/002 | `test_write_path_po_lock_contention.py`, các test offline-sync ở trên | A |
| REQ-API-003 | `test_postgres_schema.py`, `test_migration_matrix_blocker7.py`, `test_deploy_rollback_migration_aware.py`, `test_api_contract.py` | A |
| REQ-UI-016 (nhóm con sidebar + quyền) | `tests/e2e/nav-admin-monitoring.spec.js` | A |
| REQ-UI-017 (danh sách thẻ cho bản ghi nhiều dữ kiện) | `tests/e2e/dashboard-list-surface-contract.spec.js`, `tests/e2e/rework-queue-card-contract.spec.js` | A |
| REQ-UI-018 (back to top dùng chung) + REQ-UI-019 (progressive disclosure) | `tests/e2e/production-progressive-disclosure.spec.js` | A |
| REQ-UI-020 (UX lỗi mạng) | `tests/e2e/network-resilience.spec.js`, `test_request_layer_contract.py` | A |
| REQ-UI-021 (mặt nav + thang trạng thái) | `tests/e2e/sidebar-nav-surface.spec.js`, `test_sidebar_nav_single_palette.py` | A |
| REQ-UI-022 (tách thẻ danh sách PO) | `tests/e2e/po-list-card-contract.spec.js`, `tests/e2e/po-action-menu.spec.js` | A |
| REQ-UI-023 (thanh lọc Gantt trên điện thoại) | `tests/e2e/schedule-mobile-scroll-contract.spec.js`, `tests/e2e/schedule-mobile-layout.spec.js`, `tests/e2e/production-progressive-disclosure.spec.js` | A |
| REQ-API-004 (chính sách thử lại phía client) | `tests/e2e/request-layer-unit.spec.js`, `tests/e2e/network-resilience.spec.js`, `test_request_layer_contract.py` | A |
| Phần D (UI/UX) | `tests/e2e/*-visual.spec.js` (catalog, system, ops), `mobile-navigation.spec.js`, `back-navigation.spec.js` | P |
| Phần A §14 (NFR) | concurrency/idempotency: A; security/CSRF, hỗ trợ trình duyệt, SLA hiệu năng: — | P |

---

# PHẦN G — Hướng Dẫn Sinh Testcase QC

## 20.1 Schema output bắt buộc

Mỗi testcase được sinh ra **bắt buộc** dùng đúng cấu trúc này (tên
field khớp §20's schema tiếng Việt bên dưới, xem chi tiết đầy đủ ở
cuối tài liệu, mục "Schema testcase tiếng Việt"):

```
TC-ID | Requirement ID | Priority | Type | Preconditions | Test Data |
Steps | Expected Result | Postconditions | Environment | Role |
Automation Candidate
```

- **TC-ID**: định dạng `TC-<REQ_ID>-<số thứ tự 2 chữ số>`, ví dụ
  `TC-SESS-001-01`.
- **Requirement ID**: đúng một ID từ Phần B/C/D (`REQ-*`/`BR-*`), có
  thể liệt kê nhiều nếu case bao phủ nhiều rule liên quan.
- **Priority**: kế thừa từ field **Độ ưu tiên** của yêu cầu (xem §20.3
  về ngoại lệ).
- **Type**: một trong `positive`, `negative`, `boundary`, `RBAC`,
  `concurrency`, `idempotency`, `state-transition`, `audit`,
  `empty-state`, `responsive` — lấy từ field **Khía cạnh kiểm thử**
  của yêu cầu nguồn.
- **Preconditions**: trạng thái dữ liệu/hệ thống cụ thể cần có trước
  khi chạy — luôn dùng dữ liệu mẫu ở §13 khi có thể, không mô tả mơ hồ.
- **Test Data**: giá trị cụ thể, đầy đủ — không tham chiếu "dữ liệu
  hiện có" mà không nêu rõ giá trị.
- **Steps**: các bước tuần tự, mỗi bước một hành động rõ ràng (gọi API
  gì, click gì).
- **Expected Result**: khẳng định chính xác, đối chiếu trực tiếp với
  field **Kết quả mong đợi**/**Lỗi**/**Chuyển trạng thái** của yêu cầu
  nguồn — không diễn giải lỏng lẻo.
- **Postconditions**: trạng thái dữ liệu sau khi case chạy xong (để
  dọn dẹp hoặc để case tiếp theo dựa vào).
- **Environment**: một trong DEV/DEMO/PRODTEST theo §12 (không bao giờ
  chạy case có tác dụng phụ trên production thật).
- **Role**: persona cụ thể từ §13.1, không phải "một người dùng nào
  đó".
- **Automation Candidate**: `Có` hoặc `Không`, kèm framework gợi ý nếu
  `Có` (pytest / Playwright).

## 20.2 Quy tắc sinh — một yêu cầu → nhiều testcase

Với mỗi yêu cầu, sinh tối thiểu:
1. **Positive** — happy path chính xác như **Luồng chính**/**Kết quả
   mong đợi** mô tả.
2. **Negative** — mỗi nhánh trong **Lỗi** là một case riêng, không
   gộp.
3. **Boundary** — mỗi câu trong field **Ranh giới** là (các) case
   riêng.
4. **RBAC** — chỉ khi **Quyền** liệt kê nhiều hơn 1 role hoặc có ngoại
   lệ ở §3.4 — mỗi role được phép và mỗi role bị `403` là case riêng.
5. **Idempotency** — chỉ cho các yêu cầu liên quan tới REQ-API-001
   (start/finish/adjust/group-finish).
6. **Concurrency/idempotency** — chỉ cho các yêu cầu mà field **Đồng
   thời** khác `N/A` — không tự bịa case đồng thời cho yêu cầu rõ ràng
   không có.
7. **Recovery (khôi phục)** — với bất kỳ yêu cầu mô tả một điều kiện
   lỗi có đường xử lý đã tài liệu hóa (auto-close→sửa, phát hiện ngoại
   lệ→acknowledge/resolve), một case đi qua toàn bộ chuỗi
   lỗi→khôi phục, không chỉ riêng phần lỗi.
8. **Responsive** — chỉ cho các yêu cầu UI/UX ở Phần D — dùng ma trận
   3 viewport từ REQ-UI-006.

## 20.3 Kế thừa độ ưu tiên

Dùng **Độ ưu tiên** tự thân của yêu cầu làm mặc định cho mỗi case
sinh ra; một case có thể được nâng (không bao giờ hạ) nếu nó bao phủ
cụ thể một ranh giới nhạy cảm về bảo mật/toàn vẹn dữ liệu (ví dụ một
case âm RBAC cho một yêu cầu P1 mà ranh giới của nó lại đúng là phân
biệt `admin`-với-`super_admin` nên được coi là P0).

## 20.4 Kiểm tra tự-đầy-đủ (làm điều này trước khi chốt bất kỳ testcase nào)

Trước khi chốt một testcase đã sinh, xác nhận mọi giá trị trong "Test
Data" và "Steps" đều hoặc (a) lấy nguyên văn từ dữ liệu mẫu/persona ở
§13, hoặc (b) được đặc tả đầy đủ tại chỗ, không có tham chiếu chưa
giải quyết kiểu "dữ liệu hiện tại" hay "một bản ghi đã có" — nếu một
testcase không thể được đặc tả đầy đủ mà không cần hỏi lại, đó là tín
hiệu tài liệu này đang thiếu điều gì đó; không được tự bịa câu trả
lời, hãy ghi lại thành một khoảng trống (theo định dạng ở §21).

---

# PHẦN H — Khoảng Trống / Câu Hỏi Mở Đã Biết

Tách riêng khỏi hành vi bình thường của Phần A–G — không có gì ở đây
được coi là hành vi đã đặc tả cho việc sinh testcase; mỗi mục hoặc là
một sự thật thật sự chưa xác minh được (`SPEC-GAP`) hoặc một quyết
định chỉ con người mới quyết được (`OPEN-QUESTION`).

| ID | Khoảng trống |
|---|---|
| SPEC-GAP-001 | Việc mọi trang có role quyền hạn thấp có nhất quán *ẩn* (thay vì hiện-rồi-403) các control sửa hay không chưa được audit từng trang một — §3.3 nói rõ `403` ở mức API là tín hiệu có thẩm quyền, sự hiện diện của nút bấm thì không. |
| SPEC-GAP-002 | Không có đồ thị chuyển trạng thái Production Order nào chặt hơn ngoài việc thuộc enum + hành động Start đã được xác nhận (§5.3) — liệu bản thân UI có tự hạn chế thêm, ví dụ chặn `PAUSED→COMPLETED` trực tiếp hay không, thì chưa xác minh. |
| SPEC-GAP-003 | Thuật toán giải quyết ranh giới ca chính xác cho một timestamp rơi vào khoảng trống giữa các ca, hoặc trong một cửa sổ qua-nửa-đêm mơ hồ, đã được tóm tắt (§4.10/§6.4) nhưng chưa được lần theo từng dòng một cách kiệt cùng. |
| SPEC-GAP-004 | Không tìm thấy đường mã nào cho "mở lại một session đã CLOSED". Không được giả định tính năng này tồn tại; nếu được yêu cầu test nó, hãy gắn cờ thay vì đoán. |
| SPEC-GAP-005 | `exception_records.status='AUTO_IGNORED'` — điều kiện/kích hoạt chính xác để hệ thống (không phải con người) tự động ignore một ngoại lệ chưa được lần tới tận nguồn. |
| SPEC-GAP-006 | Chưa xác nhận có cơ chế CSRF-token nào tồn tại. Có thể đây là chủ đích (SameSite=Lax + frontend cùng origin) hoặc là một khoảng trống thật — cần một security review riêng, không đoán theo hướng nào trong tài liệu này. |
| SPEC-GAP-007 | Không có tuyên bố nào về trình duyệt được hỗ trợ trong hệ thống. Coverage e2e tự động chỉ chạy Chromium qua Playwright. Không được khẳng định tương thích đa trình duyệt. |
| SPEC-GAP-008 | Không có mục tiêu hiệu năng/SLA bằng số nào được tài liệu hóa ở bất kỳ đâu trong hệ thống. `MESFLOW_ACTION_LOG_SLOW_MS` là một ngưỡng log nội bộ, không phải mục tiêu hướng người dùng — không được nhầm lẫn hai cái này. |
| SPEC-GAP-009 | Không tìm thấy file test tự động riêng cho các quy tắc kiểm tra hợp lệ import/export Excel (§10/REQ-TPL-005) — các quy tắc này được tài liệu hóa từ đọc mã trực tiếp, không phải từ một test đang pass sẵn xác nhận từng quy tắc. |
| SPEC-GAP-010 | Policy độ mạnh mật khẩu cho REQ-SYS-002 (tự đổi) và tạo tài khoản chưa được xác nhận đầy đủ — test với một mật khẩu cố tình yếu và ghi lại hành vi thực tế. |
| SPEC-GAP-011 | Liệu một import Excel có một dòng không hợp lệ giữa nhiều dòng hợp lệ có hoàn toàn transactional (tất-cả-hoặc-không-gì) hay áp dụng một phần các dòng hợp lệ trước khi gặp dòng không hợp lệ thì chưa được xác nhận dứt khoát. |
| SPEC-GAP-012 | Ranh giới chính xác giữa `logs.view` (manager nắm giữ) và màn hình action-log/error-trace `@admin_required` (REQ-AUDIT-001) cần một test ranh giới riêng — bảng cấp quyền và decorator route có vẻ mô tả hai thứ khác nhau dưới các tên gần giống nhau. |
| OPEN-QUESTION-001 | Server gốc thật sự đứng sau `mesflow.net` công khai thật, tại nhiều thời điểm trong lịch sử vận hành hệ thống này, thực sự mơ hồ/chưa xác nhận được từ môi trường dev nội bộ — bất kỳ kế hoạch test nào giả định một môi trường cụ thể là "production thật" nên xác nhận lại danh tính đó qua một kiểm tra trực tiếp, xác định (không phải một ánh xạ tên miền giả định) trước khi chạy bất cứ gì nhắm vào nó. |
| OPEN-QUESTION-002 | Liệu System Console (nhóm nav "Hệ thống" ở §2, chỉ super_admin) và Business Audit Trail (REQ-AUDIT-002) có được coi là trong phạm vi của hệ thống coverage video-tutorial hay không là một quyết định sản phẩm, không phải một sự thật tài liệu này có thể tự giải quyết — gắn cờ ở đây, không giả định theo hướng nào. |

---

## 21. Tự kiểm tra tính tự-đầy-đủ

**Câu hỏi đặt ra cho tài liệu này**: *nếu chỉ đưa
`docs/MESFLOW_MASTER_REQUIREMENTS_VI.md` này cho một agent QA không có
quyền truy cập mã nguồn MESFlow, không có hệ thống đang chạy, và không
nhớ hội thoại này, agent đó có sinh được testcase hợp lệ mà không cần
đọc mã hay hỏi lại không?*

**Trả lời**: Có, với các ngoại lệ tường minh đã liệt kê ở Phần H, vốn
được cố tình gọi tên ra chứ không giấu đi. Mọi yêu cầu chức năng ở
Phần B đều mang theo hình dạng đầu vào cụ thể, quy tắc kiểm tra hợp lệ
chính xác, thông báo lỗi/mã lỗi chính xác, và hoặc một chuyển trạng
thái cụ thể hoặc một `N/A` tường minh kèm lý do. Field "Ranh giới" và
"Quyền" của mọi yêu cầu đều trỏ tới dữ liệu test thật, có tên, ở §13
thay vì một "người dùng nào đó" trừu tượng. 14 phụ lục của Phần A chứa
mọi công thức, enum, schema bảng, và sơ đồ luồng mà một yêu cầu tham
chiếu tới — một agent không bao giờ cần rời khỏi file này để giải
quyết một trích dẫn kiểu "§8" hay "§13.4," vì các mục đó nằm trong
cùng tài liệu này. Ở nơi tài liệu này tự nó không chắc chắn (Phần H),
sự không chắc chắn đó chính là output cố ý, đúng đắn — một agent gặp
một `SPEC-GAP` nên sinh một testcase *kiểm tra và ghi lại* hành vi
thực tế thay vì khẳng định một kỳ vọng đã đoán, đúng như §20.4 hướng
dẫn.

---

## 22. Schema testcase tiếng Việt (bắt buộc, dùng khi sinh testcase từ tài liệu này)

Đây là schema **chính thức bằng tiếng Việt**, tương đương 1:1 với
schema ở §20.1 (dùng tên field tiếng Anh cho tương thích công cụ) —
khi bàn giao testcase cho một agent/công cụ chỉ hiểu tiếng Việt, dùng
đúng thứ tự và tên cột này:

| # | Tên cột | Ý nghĩa |
|---|---|---|
| 1 | **TC-ID** | Mã testcase, định dạng `TC-<REQ_ID>-<STT 2 chữ số>` |
| 2 | **Requirement ID** | ID yêu cầu nguồn (`REQ-*`/`BR-*`/`NFR-*`), có thể nhiều ID |
| 3 | **Priority (Độ ưu tiên)** | P0/P1/P2, kế thừa từ yêu cầu nguồn (§20.3) |
| 4 | **Type (Loại)** | positive / negative / boundary / RBAC / concurrency / idempotency / state-transition / audit / empty-state / responsive |
| 5 | **Preconditions (Điều kiện tiên quyết)** | Trạng thái dữ liệu/hệ thống cụ thể cần có trước khi chạy, dùng dữ liệu mẫu §13 |
| 6 | **Test Data (Dữ liệu test)** | Giá trị cụ thể, đầy đủ, không mơ hồ |
| 7 | **Steps (Các bước)** | Danh sách bước tuần tự, mỗi bước một hành động |
| 8 | **Expected Result (Kết quả mong đợi)** | Khẳng định chính xác, đối chiếu trực tiếp với yêu cầu nguồn |
| 9 | **Postconditions (Điều kiện sau)** | Trạng thái dữ liệu sau khi case chạy xong |
| 10 | **Environment (Môi trường)** | DEV / DEMO / PRODTEST (không bao giờ production thật, §12) |
| 11 | **Role (Vai trò)** | Persona cụ thể từ §13.1 |
| 12 | **Automation Candidate (Ứng viên tự động hóa)** | Có/Không + framework gợi ý (pytest/Playwright) nếu Có |

**Ví dụ minh họa (không phải testcase thật, chỉ để minh họa cấu
trúc)**:

```
TC-ID: TC-SESS-001-03
Requirement ID: REQ-SESS-001
Priority: P0
Type: negative
Preconditions: Nhân viên EMP-DEMO-01 (§13.3) đã có 1 session OPEN
  trên OP-DEMO-01-CUT (§13.2).
Test Data: employee_id=EMP-DEMO-01, operation_id=OP-DEMO-01-BEND,
  request_id="tc-sess-001-03-req1".
Steps:
  1. Gọi POST /work-sessions/start với Test Data ở trên.
Expected Result: HTTP 409, thông báo "employee already has an open
  session"; không có dòng work_sessions mới được tạo.
Postconditions: Session gốc của EMP-DEMO-01 trên OP-DEMO-01-CUT vẫn
  OPEN, không đổi.
Environment: DEV
Role: N/A (lệnh gọi hệ thống, không qua role người dùng)
Automation Candidate: Có — pytest (test_session_lifecycle_state_machine_property.py)
```
