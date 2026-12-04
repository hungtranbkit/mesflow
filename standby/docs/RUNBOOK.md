# Runbook: Local Standby (DEV MVP)

> Chỉ cho DEV hoặc bench cho tới khi nghiệm thu trên laptop thật (xem `BACKLOG.md` SB-P0-09). Không dùng dữ liệu, URL hay secret production trong diễn tập.

## RB-0 Cài đặt (laptop Ubuntu, quyền root, sau go của owner)
1. **Build:** trên máy build, chạy `standby/packaging/build-package.sh`. Lệnh in `PACKAGE=…tar.gz` kèm sha256.
2. **Cài:** `sudo ./install-dev.sh mesflow-standby-<ver>.tar.gz`. Script kiểm sha256, tạo user `mesflow-standby` và thư mục `0700`.
3. **Admin MESFlow chuẩn bị trên Main:**
   - `POST /api/standby/v1/admin/nodes {node_id, name}` trả token **một lần**. Lưu vào `/etc/mesflow-standby/node.token` với quyền `0640 root:mesflow-standby`.
   - `POST /api/standby/v1/admin/grants {node_id, station_id}` cấp quyền ghi cho từng trạm (epoch).
   - Mỗi tổ trưởng, quản lý hoặc admin tự đặt PIN standby (≥ 8 ký tự) qua `POST /api/standby/v1/activator-pin`. Đây **không** phải mật khẩu đăng nhập.
   - Cung cấp `site_id`, `key_id` và **public key** (hex) cho `config.json` → `trusted_keys`.
4. **Bật dịch vụ:** `sudo systemctl enable --now mesflow-standby`, rồi kiểm tra bằng `curl -s http://127.0.0.1:8765/standby/v1/health`. Kết quả phải là `ok:true` và snapshot `FRESH`.
5. **Laptop:**
   - mask `sleep/suspend/hibernate/hybrid-sleep.target`;
   - đặt snap refresh cho Firefox ngoài ca;
   - đo thời gian chạy bằng pin (SB-P0-09).

## RB-1 Chế độ thường (mỗi ngày)
- Kiosk vẫn mở trang **Main** như cũ; không đổi gì.
- Standby tải snapshot mỗi 5 phút (read-only). Xem `http://127.0.0.1:8765/dashboard.html`:
  - snapshot `mới`, tuổi < 12 h;
  - nhật ký `Bình thường`;
  - dung lượng trống > dự trữ.
- **Cảnh báo cần xử lý:**
  - snapshot `CŨ`/`HẾT HẠN`: kiểm tra mạng và token;
  - `last_snapshot_error` khác rỗng (`KEY_UNKNOWN`, `SIGNATURE_INVALID` hay `VERSION_NOT_NEWER` lặp lại): báo admin, **không** sửa tay;
  - `KHÓA GHI`: xem RB-6.

## RB-2 Kích hoạt khẩn cấp (tổ trưởng, quản lý hoặc admin)
1. **Xác minh Main lỗi bằng hai đường:**
   - kiosk Main báo lỗi hoặc không tải, và IT/admin đã được báo. Ghi giờ;
   - **đường thứ hai (bắt buộc):** mở Main bằng điện thoại 4G (tắt Wi‑Fi xưởng), hoặc từ một máy khác, hoặc admin/IT xác nhận Main sự cố. Nếu đường thứ hai vẫn vào Main được: **không kích hoạt**, lỗi nằm ở mạng/laptop này.
2. **Chuyển trình duyệt sang trang standby:** trên laptop, mở `http://127.0.0.1:8765/` (bookmark "Standby"). Trang hiển thị **Chế độ thường**.
3. **Kích hoạt:**
   1. Chọn đúng trạm, mở *Kích hoạt chế độ khẩn cấp*.
   2. Nhập tài khoản, PIN standby và lý do (giờ, triệu chứng, đã báo ai).
   3. Chọn *Đã kiểm tra Main bằng đường thứ hai* và ghi kết quả (VD "4G 08:12 cũng lỗi"). Thiếu thì máy từ chối `SECOND_PATH_UNVERIFIED`.
   4. Tick *Đã xác minh Main lỗi*.
4. **Máy tự kiểm tra Main:**
   - Nếu Main còn `ready`, máy **từ chối**: quay lại kiosk Main.
   - Chỉ admin được tick *Main vẫn trả lời nhưng xưởng không dùng được*. Khi đó **mọi giao dịch là TẠM**.
5. **Đọc kết quả:**
   - Badge `KHẨN CẤP` nghĩa là đã bật.
   - Nếu badge kèm *chưa xác minh quyền trạm* (không có grant), mọi giao dịch là TẠM.
6. **Bị từ chối thì dùng phiếu giấy:** `PIN_INVALID` (5 lần thì khóa 15 phút), `ACTIVATOR_NOT_AUTHORISED`, `SNAPSHOT_EXPIRED` → dùng phiếu giấy (RB-7).

## RB-3 Thao tác khi khẩn cấp
- **Quét bằng gì:** máy quét USB (ô quét luôn focus), nút **Camera**, hoặc gõ tay rồi Enter.
- **Bắt đầu:** quét thẻ nhân viên, rồi quét tem công đoạn.
- **Kết thúc:** chọn phiên ở *Phiên đang mở* → nhập Đạt/Lỗi/Sửa → *Kết thúc phiên*.
- **Kết quả:**
  - **Đã lưu trên máy (tạm)** = ghi bền tại máy. **Chưa** là sản lượng chính thức: người thứ hai phải duyệt trên Main.
  - **Đã lưu trên máy (tạm, cần xem xét)** = Main sẽ đánh dấu để người duyệt xem kỹ.
- **Không chắc lần quét trước khi Main lỗi đã ghi chưa?** Tích ô *Lần quét trước khi khẩn cấp chưa rõ kết quả* rồi quét lại. Main sẽ kiểm tra trùng trước khi áp dụng. **Không** quét thành nhiều phiên.
  - **Từ chối** = không ghi, đọc lý do. Ví dụ: QC đang giữ, công đoạn chưa sẵn sàng, người này đang có phiên mở.
- **Chưa nhận được xác nhận:**
  - Trang tự gửi lại **cùng** mã giao dịch. Không quét lại thành giao dịch mới.
  - Đóng hay mở lại trình duyệt không mất hàng chờ (localStorage).
- **Tuyệt đối không:** sửa file SQLite, xóa `/var/lib/mesflow-standby`, hay bật standby trên hai laptop cho cùng một trạm. Grant chỉ cấp cho một node, nên laptop thứ hai cũng sẽ chỉ ghi TẠM.

## RB-4 Main phục hồi → dừng nhận việc → đóng băng → gửi staging → người thứ hai duyệt → bàn giao
1. **Kiểm tra Main:** IT xác nhận `/api/system/ready` là `ready` và đúng release. Máy standby **không** tự quay về.
2. **Dừng nhận việc mới:**
   - Tổ trưởng mở *Dừng nhận việc mới*, nhập tài khoản + PIN + lý do.
   - Trạm vào DRAINING: không nhận BẮT ĐẦU, chỉ kết thúc phiên đang mở.
   - Hết phiên mở thì trạm tự **đóng băng** và chốt *Mốc đóng băng: seq N*.
   - Còn phiên không kết thúc được tại máy (người đã về, đổi ca): bấm **Đóng băng ngay** (PIN + lý do). Các phiên đó chuyển sang Main: sau khi START được áp, kết thúc trên kiosk Main.
3. **Gửi lên staging Main:**
   - Bấm **1. Gửi lên staging Main**, lặp lại tới khi *Chỉ lưu trên máy = 0*. Báo `NO_RESPONSE` thì bấm lại; gửi lại là an toàn.
   - **Gửi lên chỉ là staging**: trang hiện *Đã gửi Main – chờ duyệt (CHƯA chính thức)*.
4. **Đối soát:** bấm **2. Đối soát tới mốc đóng băng**. Kết quả phải là `ok:true`.
5. **Người thứ hai duyệt trên Main** (quản lý/admin, **khác** người đã bật khẩn cấp):
   - Mở `/api/standby/v1/admin/console` → *Sự cố* → **Xem staging**.
   - Chọn các sự kiện sạch → **Xem trước: áp dụng** → kiểm manifest/tóm tắt → **Xác nhận**.
   - Sự kiện có cờ: đọc *Cần xem xét* / *Kiểm tra hiện tại*. Áp dụng có ghi chú, hoặc **Huỷ** có lý do. Sự kiện có cờ cứng (`FENCED`, `ACTIVATOR_*`, …) **chỉ được huỷ**.
   - `REJECTED_ON_APPLY`: Main từ chối theo luật hiện tại (QC đang giữ, chồng lấn, …). Sửa nguyên nhân rồi **thử lại**, hoặc **huỷ** có lý do.
   - `RETRY` (lỗi hạ tầng): **thử lại** khi Main ổn định.
   - Mạng rớt lúc bấm xác nhận: bấm lại. Cùng mã quyết định thì kết quả không bị áp hai lần.
6. **Yêu cầu bàn giao:** trên máy standby bấm **3. Yêu cầu bàn giao** (nhập tài khoản người yêu cầu).
7. **Duyệt bàn giao trên Main** (console → *Handback* → **Duyệt**):
   - Người duyệt phải khác người bật và khác người yêu cầu.
   - Bị từ chối nếu còn sự kiện chưa quyết, hoặc ledger/hash tới mốc đóng băng lệch.
   - Duyệt xong, grant bị thu hồi (fencing).
   - **Từ chối** (có lý do) thì máy standby về *Đã đóng băng*: xử lý rồi yêu cầu lại.
8. **Kiểm tra duyệt:**
   - Bấm **4. Kiểm tra duyệt**. Badge về `Thường` chỉ khi có biên nhận ký số khớp mốc đóng băng.
   - Mở lại trang kiosk Main trên Firefox. **Không có tự động quay về.**
9. **Cấp grant mới** cho lần sau (RB-0 bước 3), nếu vẫn muốn dùng standby cho trạm đó.

## RB-5 Mất điện, treo hoặc khởi động lại laptop
- **Không cần thao tác đặc biệt:** SQLite WAL + `synchronous=FULL` giữ mọi giao dịch đã báo "Đã ghi" (diễn tập kill -9: 120/120). Systemd tự khởi động lại; `ExecStartPre` kiểm tra integrity và chuỗi hash.
- **Nếu dịch vụ không lên:** chạy `journalctl -u mesflow-standby`. Gặp `CHAIN_OR_INTEGRITY`: đừng sửa, xem RB-6.

## RB-6 Khóa ghi (fail closed)
- `DISK_FULL_READONLY`:
  1. Giải phóng dung lượng (log, cache snap). **Không xóa** `/var/lib/mesflow-standby` hay backup.
  2. `systemctl restart mesflow-standby`.
  3. Trong lúc chờ, dùng phiếu giấy.
- `CHAIN_OR_INTEGRITY:*` hoặc `STORAGE_ERROR`:
  1. Dừng dịch vụ.
  2. Sao một bản DB hiện tại để làm bằng chứng.
  3. Khôi phục bản backup gần nhất: `python3 -m mesflow_standby restore <backup>`. Lệnh từ chối backup hỏng và giữ lại DB cũ.
  4. Báo admin; giao dịch sau thời điểm backup phải nhập lại từ phiếu giấy.

## RB-7 Phiếu giấy (lớp cuối)
- Dùng khi standby từ chối kích hoạt, snapshot hết hạn, khóa ghi, hoặc laptop chết.
- Ghi giờ bắt đầu và kết thúc, mã nhân viên, mã công đoạn, Đạt/Lỗi/Sửa và người xác nhận.
- Khi Main phục hồi, nhập lại qua Main **có người thứ hai xác nhận**. Nhập lại bằng UI chưa có trong MVP (SB-P1-05).

## RB-8 Rollback
- **Node:**
  - `sudo ./install-dev.sh --rollback` quay về **đúng release đã ghi lúc cài** (`/opt/mesflow-standby-releases/.rollback-target`), không theo mtime.
  - Ghi nhận này bị xóa sau một lần rollback thành công. Chạy lần hai sẽ **từ chối**, không tự roll-forward. Muốn chọn bản khác thì gọi tường minh `--rollback <tên release>`.
  - Từ chối nếu journal có `schema_version` mới hơn bản đích hỗ trợ. Journal giữ nguyên; có backup trước khi đổi.
- **Gỡ node (bench xong hoặc bỏ cài):**
  - `sudo ./install-dev.sh --uninstall`: backup, tắt và gỡ unit, xoá `/opt/mesflow-standby*`. **Giữ** journal `/var/lib/mesflow-standby`, backup và `/etc/mesflow-standby` (journal Emergency chưa gửi là bản duy nhất).
  - `sudo ./install-dev.sh --uninstall --purge-data`: xoá thêm journal, backup, config và user `mesflow-standby`. **Từ chối** khi còn bất kỳ event nào Main chưa chốt (khác `APPLIED`/`DISCARDED`/`RECORDED`).
- **Main, cách ưu tiên: không downgrade.**
  - Giữ `71.0.0.401` + schema `0064`, **bỏ `MESFLOW_STANDBY_ENABLED`** (cờ OFF): mọi route standby trả 404 và app chạy như `.400`. 0064 chỉ thêm bảng.
  - Image `.400` **không khởi động được** trên DB ở `0064`: entrypoint chạy `alembic upgrade head` và không tìm thấy revision `0064`. Vì vậy "rollback app, giữ schema" về `.400` là **không tương thích**.
- **Main, chỉ khi thật sự phải về `.400`:**
  1. Cờ OFF, mọi trạm đã handback `APPROVED`, không còn event `STAGED`/`RETRY`/`REJECTED_ON_APPLY`.
  2. Backup và kiểm: `pg_dump -Fc -t 'standby_*' …` rồi `pg_restore -l` để xác nhận đủ 8 bảng.
  3. `alembic downgrade 0063_kiosk_device_details` (bằng image `.401`):
     - **Bảng rỗng** (cờ chưa từng dùng): xóa 8 bảng, đúng nghịch đảo của upgrade.
     - **Còn bất kỳ dòng nào** (node, grant, activator, activation, event, quyết định, handback, audit): **TỪ CHỐI**, không đổi gì. Cả transaction rollback; giữ `0064` và mọi dòng.
     - Migration **khóa** cả 8 bảng (ACCESS EXCLUSIVE, theo `lock_timeout`) trước khi đếm, nên không có ghi nào chen vào giữa lúc kiểm tra và lúc xóa/di chuyển.
  4. Nếu đã backup ở bước 2 và vẫn phải downgrade:
     - chạy lại với `MESFLOW_STANDBY_DOWNGRADE=archive`. Bảng và hàm trigger được **di chuyển** sang schema `standby_archive_<UTC>`, không xóa;
     - số dòng được đếm lại sau khi chuyển, lệch là hủy;
     - giá trị khác `archive` bị từ chối.
  5. Deploy `.400` theo digest.
  6. **Khôi phục sau này:** nâng cấp lại `0064` (bảng mới rỗng), **trước khi** bật cờ, rồi chạy
     `psql -v ON_ERROR_STOP=1 -v archive=standby_archive_<UTC> -f packaging/restore-standby-archive.sql`.
     - Script chạy trong một transaction.
     - Nó từ chối nếu bảng mới đã có dữ liệu hoặc archive thiếu bảng.
     - Nó đếm lại số dòng, gắn lại trigger append-only và xóa schema archive.
     - Cách khác: `pg_restore` dump ở bước 2.
- **Journal laptop:** không bao giờ bị xóa.
  - Event đã báo `STAGED` sẽ **không tự gửi lại** (node chỉ gửi `PENDING`/`RETRY`). Sau khi khôi phục archive, ledger Main đã có sẵn chúng.
  - **Không** có re-import tự động hay âm thầm nào. Đây là lý do downgrade từ chối khi còn dữ liệu.
  - Đã diễn tập: rollback schema khi event còn `PENDING` (chưa import) giữ đủ 125/125 và import lại sau khi nâng cấp.
- **Tắt hẳn tính năng:** cờ OFF. Node chỉ còn thấy snapshot cũ dần tới hết hạn và tự từ chối kích hoạt khi hết hạn cứng.

## RB-9 Bench DEV user-level: tự khởi động và tự nối lại (chỉ DEV, không production)
Áp dụng cho bản cài user-level trên laptop kiosk (`~/mesflow-standby-devtest`) và Main DEV tổng hợp `sbkiosk` trên Dell. File nằm ở `standby/packaging/devtest/`.
- **Thứ tự khởi động (không cần đăng nhập, cả hai máy đã có linger; script chỉ đọc linger, không đổi):**
  1. Dell: Docker (system, enabled) dựng lại `sbkiosk-pg/api/strict` nhờ `--restart unless-stopped`; API gọi Postgres bằng **tên** trên mạng riêng `sbkiosk-net` (không phụ thuộc IP bridge).
  2. Dell: user unit `sbkiosk-route.service` mở `ssh -R 127.0.0.1:18421` sang laptop. Lỗi thì thử lại 5 s, tăng dần tới 120 s, không bao giờ bỏ cuộc.
  3. Laptop: user unit `mesflow-standby-devtest.service` chạy `verify` rồi `serve` trên 127.0.0.1:8765. **Không cần mạng**: Main chỉ được đọc qua lượt poll snapshot (5 phút/lần).
  Các bước độc lập nhau, khởi động theo thứ tự nào cũng được.
- **Giám sát:**
  - `mesflow-standby-devtest-health.timer` (laptop, mỗi phút): node treo 3 lần liền thì chỉ restart **unit của chính nó** (tối đa 1 lần/5 phút). Mất Main chỉ được **ghi log** (`MAIN_UNREACHABLE`), không bao giờ kích hoạt khẩn cấp.
  - `sbkiosk-route-check.timer` (Dell, mỗi 2 phút): Main DEV sẵn sàng tại chỗ mà đầu laptop không trả lời 2 lần liền thì restart **route**. Main bị dừng có chủ ý thì `HOLD` (không restart, không bật container).
- **Xem trạng thái:**
  - Laptop: `systemctl --user status mesflow-standby-devtest`, `journalctl --user -u mesflow-standby-devtest-health -n 5 -o cat`.
  - Dell: `systemctl --user status sbkiosk-route`, `journalctl --user -u sbkiosk-route-check -n 5 -o cat`, `packaging/devtest/sbkiosk-persist.sh status`.
- **Khẩn cấp vẫn chỉ do người bấm** (tổ trưởng + PIN + đường thứ hai, RB-2). Ở chế độ thường node từ chối mọi ghi (409 `STANDBY_NOT_ACTIVE`).
- **Cài / cài lại:**
  - Laptop: `bash setup-user-units.sh laptop`.
  - Dell: `bash setup-user-units.sh dell` và `bash sbkiosk-persist.sh apply`.
  Cả hai idempotent, không cần root.
- **Gỡ / quay lại như trước** (journal, config, release và dữ liệu Main DEV giữ nguyên):
  - `bash setup-user-units.sh laptop --uninstall`. Unit node cũ (`Restart=on-failure`) được lưu ở `~/mesflow-standby-install/devtest/unit-before.service`.
  - `bash setup-user-units.sh dell --uninstall`.
  - `docker update --restart no sbkiosk-pg sbkiosk-api sbkiosk-strict` (bỏ tự khởi động container).
