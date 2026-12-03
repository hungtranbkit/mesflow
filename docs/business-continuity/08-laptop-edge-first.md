# 08: Edge-first trên laptop Web Kiosk hiện hữu (thay vì mua mini PC)

Bổ sung cho ADR-001 ([02](02-adr-001-continuity-strategy.md)), ngày 2026-12-03. **Chỉ phân tích thiết kế:** không có thay đổi trên laptop, production hay thiết bị.

> Repo public: không có IP, hostname, tên Wi‑Fi/hotspot, MAC, đường dẫn người dùng hay secret. Phát hiện bảo mật chi tiết được báo riêng cho owner, ngoài Git (§2.3).

## 1. Hiện trạng laptop (đã xác minh bằng lệnh đọc-only qua kênh quản trị, 2026-12-03 ~18:01 ICT)
| Hạng mục | Thực tế | Ý nghĩa cho edge-first |
| --- | --- | --- |
| OS | **Ubuntu 26.04 LTS**, kernel 7.0, x86_64 (**không phải Windows**) | dùng **systemd** system service; Windows Service chỉ áp dụng nếu có laptop Windows khác (§4.9) |
| Máy | laptop (chassis type 10), Intel Core i3‑7100U 2 nhân/4 luồng, **7,1 GiB RAM** (~4,8 GiB khả dụng lúc đo) | đủ cho một dịch vụ nhỏ + SQLite; **không** dư cho thêm một bản sao MESFlow đầy đủ |
| Đĩa | **một** SSD SATA 128 GB; `/` 70 GB, đã dùng 38 % (42 GB trống); ext4, **không mã hóa** | single disk nên **không hứa RPO 0** khi hỏng laptop/ổ (§4.7); cần mã hóa nếu lưu dữ liệu sản xuất |
| Pin (UPS tự nhiên) | còn 99 %, dung lượng đầy 43,75 Wh / thiết kế 47,52 Wh (~92 %), cắm AC, "Not charging" | giữ laptop + ESP cắm USB sống khi mất điện; **thời gian chạy CHƯA XÁC MINH** (cần đo, §6 T-16); switch/router không có pin |
| Nắp/ngủ | `HandleLidSwitch*=ignore`, `IdleAction=ignore`, GNOME ngủ khi cắm AC = `nothing`; nhưng `sleep/suspend/hibernate.target` **chưa mask** | cần mask; đặt hành động pin cạn = tắt máy sạch (§4.6) |
| Đăng nhập | **tự đăng nhập** người dùng kiosk; trình duyệt kiosk mở từ autostart desktop | dịch vụ edge phải là **system service chạy trước login**, không phải autostart desktop/user service |
| Trình duyệt | Firefox (snap) `--kiosk` trỏ **trang kiosk trên cloud** | hôm nay mất cloud thì Web Kiosk dừng; phải chuyển sang trang do edge phục vụ |
| Cập nhật | `unattended-upgrades` bật, tự reboot = tắt; Firefox là **snap** (tự refresh) | cần cửa sổ bảo trì ngoài ca; giữ snap refresh ngoài giờ |
| Thời gian | NTP (chrony) đồng bộ, múi giờ +07 | laptop làm nguồn thời gian cho ESP/LAN được |
| Mạng | Ethernet có dây vào LAN xưởng; card Wi‑Fi chạy **hotspot riêng cho ESP** (NAT); kênh quản trị VPN | ESP đã nói chuyện trực tiếp với laptop qua hotspot, có sẵn **địa chỉ ổn định** (gateway hotspot) |
| ESP32 | **một ESP32‑S3 cắm USB** vào laptop (cấp nguồn + console) | ESP sống bằng pin laptop khi mất điện lưới |
| Firewall | `ufw` active (luật chưa đọc, cần sudo) | CHƯA XÁC MINH luật hiện tại |
| Wi‑Fi văn phòng | theo ghi chép 2026-10: **cô lập client không dây** | máy khác qua Wi‑Fi có thể **không tới được** laptop: CHƯA XÁC MINH lại (§4.8) |
| Thời gian chạy | uptime 11 ngày | ổn định |

## 2. Stack đã có sẵn trên laptop (audit, đọc-only)
### 2.1 Những gì đang chạy
Có một bộ dịch vụ **user systemd** (linger bật) do một lane khác dựng, trong đó có POC 2026-10-11:
- PostgreSQL 18 riêng;
- một bản sao ứng dụng MESFlow ("production candidate") sau nginx loopback;
- worker snapshot;
- backup DB 30 phút/lần;
- "HA shadow" làm mới từ máy chủ trung tâm (dump → restore vào DB A/B luân phiên, đặt **read-only**);
- probe "edge-health";
- preflight failover (**không tự promote**);
- hai cấu hình Cloudflare tunnel (standby và "direct origin").

### 2.2 Đánh giá: đây là mô hình **standby cache / bản sao đầy đủ** (phương án B của ADR-001)
| Tiêu chí | Kết quả kiểm tra | Đánh giá |
| --- | --- | --- |
| Fencing / chống split-brain | preflight ghi rõ `fencing: NOT_IMPLEMENTED_DO_NOT_AUTO_PROMOTE`, `auto_promotion=false` | **không được promote** để nhận ghi |
| Độ tươi | snapshot shadow cũ **~6,8 ngày**; unit làm mới **failed** | shadow không dùng được làm dữ liệu vận hành |
| Phiên bản | bản sao app 71.0.0.390, production 71.0.0.398; Postgres 18 vs 17 | lệch release, đúng rủi ro "lỗi chung/lệch code" ADR-001 nêu |
| Ghi khi mất cloud | không có: shadow read-only, không có outbox | không giải quyết "lưu khi MESFlow sập rồi đồng bộ lại" |
| Tài nguyên | Postgres + nhiều tiến trình waitress/nginx đang chạy trên 4 luồng/7 GiB | cạnh tranh tài nguyên với trình duyệt kiosk |
| Bảo mật dữ liệu | (chi tiết báo riêng) | xem §2.3 |

**Kết luận:** giữ được làm **POC đọc/báo cáo**, nhưng **không** làm đường ghi liên tục. Edge-first phải là một dịch vụ **riêng**, không dùng chung DB, code hay khóa với bản sao này. Owner quyết định giữ, giới hạn tài nguyên hay gỡ (§7, M0).

### 2.3 Phát hiện cần owner xử lý (lớp lỗi; chi tiết gửi riêng, ngoài Git)
- **S-1:** laptop đang chứa **secret cấp production** và **bản dump dữ liệu production thật** trên đĩa **không mã hóa**, kèm tự đăng nhập.
- **S-2:** một cấu hình tunnel có thể **xuất bản bản sao cũ ra Internet** đang ở trạng thái enabled (chưa chạy lúc kiểm tra).
- **S-3:** stack standby lệch release và không có fencing (như trên).
- **S-4:** một tiến trình restore shadow đang chạy dù unit làm mới đã tắt: nguồn kích hoạt chưa rõ.

## 3. Edge-first vs standby cache, áp vào laptop này
| Tiêu chí | **Edge-first** (SQLite outbox bền trước ACK + replay upstream) | **Standby cache** (bản sao DB/app, promote khi cần) |
| --- | --- | --- |
| Khi cloud sập | ghi tiếp ngay, không cần ai quyết | phải promote (người quyết) → rủi ro hai nơi cùng ghi |
| Ghi song song / split-brain | **một đường ghi duy nhất** cho mỗi trạm (luôn qua edge); fencing per station (§4.5) | hai DB đầy đủ; cần fencing toàn cục, hiện **chưa có** |
| Đồng bộ lại | replay outbox idempotent (backend đã có `client_event_id` + hash, `01` §2) | gộp hai lịch sử DB, rất khó |
| Lỗi release chung | code và DB edge độc lập | cùng code MESFlow → một bug hỏng cả hai |
| Tài nguyên laptop | ~50–150 MB RAM, vài trăm MB đĩa | Postgres + app ~ GB đĩa, RAM lớn |
| QC/an toàn | snapshot ký, QC fail-closed | đủ quy tắc nếu bản sao tươi; hiện cũ 6,8 ngày |
| Phù hợp mục tiêu "lưu khi sập, đồng bộ sau" | **đúng mục tiêu** | không (read-only) |

**Khuyến nghị:** edge-first trên laptop là phương án chính, thay cho mua mini PC giai đoạn đầu. Standby cache **không** dùng làm đường ghi.

## 4. Thiết kế dịch vụ edge trên laptop
### 4.1 Tiến trình và tự khởi động
- **systemd system service** `mesflow-edge.service`:
  - chạy bằng **user hệ thống riêng** (không phải tài khoản kiosk tự đăng nhập), `WantedBy=multi-user.target`, nên chạy **trước login** và độc lập phiên GNOME;
  - `Restart=always`, `RestartSec=2`, `TimeoutStopSec=20` (đủ checkpoint SQLite);
  - `MemoryMax=300M`, `CPUQuota=100%`, `Nice=5`;
  - `ProtectSystem=strict`, `ReadWritePaths=` chỉ thư mục dữ liệu edge, `NoNewPrivileges=yes`, `PrivateTmp=yes`;
  - `After=network.target`. **Không** `network-online`: phải chạy được khi mất mạng.
- **Watchdog:** `WatchdogSec=30` + sd_notify; health `GET /edge/v1/health`.
- **Không phụ thuộc** Postgres POC, nginx POC hay tunnel nào.

### 4.2 Lưu trữ bền và ACK
- **SQLite** (WAL, `synchronous=FULL`, `foreign_keys=on`) trong thư mục dữ liệu riêng (0700).
- **Bảng:**
  - `events` (append-only, `event_id` PK, `device_id`+`device_seq` UNIQUE, `payload_hash`, `edge_seq` AUTOINCREMENT, trạng thái);
  - `outbox` (theo `edge_seq`);
  - `quarantine`;
  - `snapshots` (đã ký);
  - `leases`;
  - `devices`.
- **ACK cho kiosk = sau `COMMIT`** của transaction ghi `events` + `outbox`. Không ACK từ bộ nhớ.
- **Khởi động:** `PRAGMA quick_check`. Lỗi thì chuyển chế độ **chỉ đọc + báo động**, không tự xóa; khôi phục từ bản sao (§4.7).
- **Replay upstream:**
  - theo thứ tự `edge_seq`, batch ≤ 25, dùng contract v2 (`04` §2) hoặc v1 hiện có (`/api/station/events/sync`) trong giai đoạn đầu;
  - giữ bản ghi đã sync ≥ 14 ngày để phục vụ reconciliation sau DR (`04` §9).

### 4.3 Web assets offline và trình duyệt
- Edge phục vụ **bundle giao diện kiosk có version, có chữ ký** (tải từ cloud khi online, giữ 2 bản).
- Firefox kiosk trỏ **`http://127.0.0.1:<port>/kiosk`** (loopback).
  - Trình duyệt coi loopback là **secure context**, nên **camera chạy được mà không cần chứng chỉ**.
  - Máy quét USB (HID bàn phím) và nhập tay cũng chạy được.
- Trang kiosk **không** gọi cloud trực tiếp: mọi lookup/START/FINISH đi qua edge. Edge trả lời từ snapshot, rồi đồng bộ sau.
- Hiển thị trạng thái rõ:
  - "**Đã lưu trên máy, chờ đồng bộ**" (provisional);
  - "Đã đồng bộ";
  - "Bị từ chối (lý do)".

### 4.4 Địa chỉ ổn định, HTTPS LAN, ESP32
| Client | Địa chỉ | TLS | Ghi chú |
| --- | --- | --- | --- |
| Trình duyệt cùng laptop | loopback | không cần (secure context) | an toàn nhất |
| ESP qua **hotspot của laptop** | gateway hotspot: **cố định** theo chế độ shared của NetworkManager | giai đoạn 1: HTTP trong mạng hotspot cô lập + **device token**. Firmware 5.6.17 chỉ cho plain HTTP tới host private. Giai đoạn 2: HTTPS với CA nội bộ (firmware phải nạp thêm CA; hiện chỉ có root công khai) | đổi máy chủ bằng cơ chế switch có journal (#63) |
| Máy khác trên LAN | IP dành riêng qua DHCP reservation, hoặc tên `.local` (avahi đang chạy) | **bắt buộc HTTPS**: CA nội bộ cài vào trình duyệt máy đó; camera trên máy khác **cần HTTPS** | CHƯA XÁC MINH khả năng tới được (§4.8) |

**Lưu ý firmware ESP:**
- Cần **candidate 5.6.17** (đổi server có journal, HTTPS-only cho host public). Bản này chưa nghiệm thu phần cứng (P0-10 của `07`).
- Bản đang chạy ở field còn lỗi đổi server #60/#57, nên **không đổi server ESP sang edge trên firmware cũ**.

### 4.5 Ownership / fencing per station (chống ghi song song)
- Mỗi **trạm** (`station`) có **đúng một chủ ghi**: `edge_id` của laptop, hoặc `CLOUD`. Cloud cấp **lease** `(station, edge_id, lease_epoch, valid_until ≤ 72 h)`.
- **Khi lease thuộc edge:**
  - mọi thiết bị của trạm (ESP và Web kiosk) **chỉ ghi qua edge**, kể cả lúc cloud khỏe, nên không có hai đường ghi;
  - cloud **từ chối** sự kiện trực tiếp cho trạm đó (`FENCED`, trả về lý do), trừ đường nhập tay có duyệt.
- **Chuyển chủ** (laptop hỏng, thay laptop): admin thu hồi lease trên cloud, tăng epoch. Sự kiện epoch cũ đến sau sẽ vào **quarantine**, không tự áp.
- **Không tự failover theo heartbeat.**
- **Nhiều laptop:** mỗi laptop là edge cho **các trạm của nó**; không replicate chéo giữa laptop.

### 4.6 Nguồn điện, ngủ, cập nhật
- **Pin là UPS:**
  - **mask** `sleep.target`, `suspend.target`, `hibernate.target`, `hybrid-sleep.target`;
  - upower `CriticalPowerAction=PowerOff` với ngưỡng 10 %. Edge nhận SIGTERM, checkpoint WAL, thoát sạch.
- **Đo thời gian chạy pin** (T-16) với trình duyệt + edge + ESP qua USB. Kế hoạch giả định **chưa có số liệu**.
- **Router/switch không có pin:**
  - mất điện thì máy khác trên LAN mất kết nối tới edge;
  - ESP qua hotspot và trình duyệt cùng laptop vẫn chạy.
  - Cân nhắc UPS nhỏ cho router (P1).
- **Cập nhật:**
  - `unattended-upgrades` chỉ chạy bản vá bảo mật, **không tự reboot**;
  - snap Firefox `refresh.timer` đặt ngoài ca;
  - reboot nằm trong **cửa sổ bảo trì** có checklist (§7).
  - Edge tự khởi động lại và kiểm tra trước khi trình duyệt mở.

### 4.7 Backup riêng thiết bị và RPO thật
- **Một ổ đĩa**, nên **mất laptop hoặc ổ = mất mọi sự kiện chưa sync và chưa sao chép**.
- **Không hứa RPO 0.** RPO = min(chu kỳ đồng bộ cloud khi có mạng, chu kỳ sao chép cục bộ).
- **Sao chép cục bộ:** `sqlite3 .backup` (online, nhất quán) mỗi **5 phút** sang:
  - (a) USB gắn cố định trên laptop: chống hỏng file, **không** chống mất laptop;
  - (b) **một máy khác** trong xưởng qua LAN có xác thực: chống mất laptop.
  - Mã hóa bản sao.
- **Khi có mạng:** cloud là bản thứ ba (RPO ≈ thời gian outbox, thường < 1 phút).
- **Mã hóa đĩa:** LUKS khi cài lại máy là phương án sạch nhất (P1). Trước đó, tối thiểu mã hóa thư mục dữ liệu edge và các bản sao.

### 4.8 Máy khác / nhiều laptop
- **Ưu tiên:** mỗi máy chạy Web Kiosk **có edge riêng** (cùng thiết kế). Không phụ thuộc mạng LAN giữa các máy.
- **Nếu máy khác dùng chung edge của laptop này:**
  - cần HTTPS với CA nội bộ và token thiết bị;
  - kiểm tra được kết nối LAN: Wi‑Fi văn phòng từng ghi nhận cô lập client không dây, **CHƯA XÁC MINH** lại.
  - Không mở port ra mạng công cộng.
- **Laptop Windows** (nếu có): cùng dịch vụ đóng gói thành **Windows Service**:
  - tài khoản `LocalService`, khởi động `Automatic (Delayed)`, Recovery = restart;
  - chạy trước đăng nhập;
  - Windows Update đặt *Active hours* theo ca, tắt tự khởi động lại trong giờ;
  - chính sách nguồn: không ngủ, nắp = không làm gì, pin cạn = tắt máy;
  - BitLocker.
  - **CHƯA XÁC MINH** tại xưởng có laptop Windows nào.

### 4.9 Firewall / ACL / auth cục bộ
- **ufw:**
  - cổng edge chỉ cho phép từ (a) loopback, (b) subnet hotspot ESP, (c) danh sách IP LAN đã duyệt;
  - **từ chối** trên giao diện VPN và mọi giao diện khác;
  - **không** có tunnel/Cloudflare cho edge.
  - Edge tự kiểm tra thêm (bind theo giao diện, allowlist).
- **Auth không phụ thuộc main auth/DNS/Internet:**
  - **thiết bị:** token do edge cấp khi enroll có mặt vật lý (USB/QR), lưu hash;
  - **trình duyệt cùng laptop:** token cục bộ do edge cấp lúc cài, chỉ chấp nhận từ loopback;
  - **giám sát/bảo trì:** tài khoản cục bộ (Argon2), quyền nhỏ: xem trạng thái, nhập phiếu 2 người, khóa thiết bị.
  - Không dùng mật khẩu mặc định/yếu.
- **Không bao giờ** có endpoint ghi nào nhận request không xác thực từ LAN.

## 5. Yêu cầu an toàn nghiệp vụ trên laptop
Tham chiếu `03` §4 và `04`. Những điểm riêng:
- **Provisional:** sự kiện edge đã nhận là *tạm*. Báo cáo cloud chỉ tính bản đã `accepted`. UI kiosk và màn hình giám sát hiện số chờ đồng bộ.
- **Không đếm đôi:**
  - một đường ghi cho mỗi trạm (§4.5);
  - `event_id` sinh tại nơi phát sinh (ESP giữ ID của nó; Web kiosk sinh UUIDv7 **trước** khi gửi và lưu tạm trong trang cho tới khi có ACK);
  - edge trả cùng kết quả cho lần gửi lại;
  - cloud idempotent.
- **Mất ACK / retry:**
  - kiosk → edge: gửi lại cùng `event_id`;
  - edge → cloud: replay theo `edge_seq` với backoff (1 s → 5 phút, có jitter);
  - `transient` giữ, `rejected` vào quarantine.
- **Dữ liệu cũ / thu hồi / QC:**
  - snapshot ký có hạn;
  - QC hold **fail-closed**;
  - NV bị thu hồi chặn START ngay khi nhận;
  - quá hard-expiry thì chỉ còn FINISH phiên đang mở.
- **Crash/mất điện:** ACK chỉ sau COMMIT. Trang Web kiosk sau reload đọc lại trạng thái phiên từ edge (`GET /edge/v1/session/...`).
- **Reconciliation / failback:**
  - như `04` §9;
  - thêm báo cáo đối soát theo ca: số START/FINISH/sản lượng ở edge so với cloud; chênh thì cảnh báo, không tự sửa.

## 6. Ma trận kiểm thử DEV (chỉ DEV/bench, không production)
**PASS chung:**
- 0 sự kiện đã ACK bị mất;
- 0 phiên/sản lượng đếm đôi;
- 0 phiên vi phạm QC hold;
- UI và health báo đúng trạng thái.

| ID | Kịch bản | Cách làm | Tiêu chí nghiệm thu |
| --- | --- | --- | --- |
| T-01 | Kill Main | dừng app DEV giữa ca | kiosk vẫn START/FINISH qua edge; outbox tăng; khi app lên, outbox về 0, tổng khớp |
| T-02 | Mất WAN | chặn egress laptop DEV | như T-01; trang kiosk không gọi Internet (kiểm bằng log firewall) |
| T-03 | Restart laptop | `systemctl reboot` giữa ca; và rút điện khi pin 0 % mô phỏng | edge chạy **trước login**; phiên mở phục hồi; không mất ACK |
| T-04 | Lost ACK | proxy bỏ 30 % phản hồi edge → cloud và kiosk → edge | không đếm đôi; kết quả `duplicate` khớp gốc |
| T-05 | Disk-full | lấp đĩa đến 85/95 % | START mới bị chặn đúng ngưỡng, FINISH vẫn nhận; không xóa bản chưa sync |
| T-06 | Lệch đồng hồ | lệch giờ laptop ±10 phút, ESP không đồng bộ | `time_source` đúng; thứ tự theo sequence; cloud không nhận giờ tương lai quá 5 phút |
| T-07 | Trùng | quét lại một mã 2 lần, gửi nhân đôi 10 % request | trùng nghiệp vụ → `ALREADY_OPEN`; trùng truyền tải → `duplicate` |
| T-08 | 72 h | không cloud 72 h, tải giả lập các trạm thật | chạy đủ; snapshot soft/hard đúng; QC hold fail-closed ở 12 h; đồng bộ xong sau khi mở |
| T-09 | Auth cũ | thu hồi token thiết bị/NV khi edge offline, rồi online | sau khi nhận revoke: bị chặn; trước đó: theo snapshot, gắn cờ khi sync |
| T-10 | Xung đột | hai trạm/hai edge cùng gửi cho một trạm; chuyển chủ giữa chừng | sự kiện epoch cũ → `FENCED` + quarantine; không hai chủ |
| T-11 | QC | đặt QC hold khi online, cắt mạng, thử START | bị chặn với lý do; không có cách bỏ qua |
| T-12 | Restore | restore DB DEV từ bản cũ 2 h + bump generation | edge reconcile và gửi lại phần thiếu; tổng khớp 100 % |
| T-13 | Hỏng SQLite | cắt điện khi ghi (nhiều lần); làm hỏng file bản sao | `quick_check` phát hiện; chỉ đọc + báo động; khôi phục từ bản sao |
| T-14 | Mất laptop | tắt hẳn laptop DEV, khôi phục từ bản sao máy thứ hai | mất ≤ một chu kỳ sao chép (đo được); thu hồi lease, chuyển chủ |
| T-15 | ESP qua hotspot | ESP DEV trỏ edge, cắt WAN, rút AC laptop | ESP vẫn ghi qua edge bằng pin laptop |
| T-16 | Pin | đo thời gian chạy pin với tải thật | ghi số phút; đặt ngưỡng tắt máy theo số đo |
| T-17 | Cập nhật | unattended-upgrades + snap refresh trong giờ ca (mô phỏng) | không reboot/đóng trình duyệt trong ca |
| T-18 | LAN ACL | quét cổng từ LAN và VPN | chỉ loopback/hotspot/allowlist mở; endpoint ghi không xác thực = 0 |

## 7. Migration từng bước (không ảnh hưởng production)
| Bước | Nội dung | Production bị ảnh hưởng? | Điều kiện qua bước |
| --- | --- | --- | --- |
| M0 | Owner xử lý S-1..S-4 (§2.3); quyết định số phận stack standby (giữ có giới hạn / gỡ) | không (chỉ laptop, có owner duyệt) | biên bản |
| M1 | Xây edge + test T-01..T-18 trên **laptop/VM DEV**, trỏ MESFlow DEV | không | mọi T PASS |
| M2 | Cài edge lên laptop xưởng ở **shadow mode**: nhận bản sao sự kiện (trình duyệt vẫn dùng cloud), không đồng bộ lên production | không (chỉ đọc/ghi local) | 7 ngày shadow: tổng edge = tổng cloud theo ca |
| M3 | Trình duyệt kiosk chuyển sang **trang edge** cho **một trạm thử**; edge đồng bộ lên production qua contract v1 hiện có; lease trạm thuộc edge | một trạm (có rollback: trỏ lại URL cloud, giữ outbox) | 14 ngày không lệch đối soát |
| M4 | ESP trên hotspot chuyển server sang edge **sau khi** firmware 5.6.17 được nghiệm thu (G1–G4) | một ESP | đối soát ESP = cloud |
| M5 | Mở rộng các trạm/laptop khác; mỗi laptop một edge | dần dần | theo trạm |
| M6 | Contract v2 + snapshot ký đầy đủ (QC/quyền) thay v1 | — | P0 `07` hoàn tất |

**Rollback mọi bước:**
1. trình duyệt về URL cloud;
2. edge **giữ** outbox và tiếp tục đẩy đến khi rỗng;
3. trả lease về `CLOUD` **chỉ sau** khi outbox = 0.

## 8. Tái sử dụng code
| Nguồn | Dùng lại? | Cách dùng |
| --- | --- | --- |
| Backend `offline_sync.py` (idempotency, `local_sequence`, reconcile, generation) | **có**: làm đích upstream cho edge giai đoạn đầu (contract v1) | không sửa ở M1–M3 |
| `mesflow-agent` | một phần: mô hình service systemd + rollback release | dùng cho **DEV** để đóng gói/triển khai edge. Không đưa Agent production vào laptop |
| `mesflow-kiosk-runtime-v2` | **ý tưởng**: thiết kế journal (`docs/OFFLINE.md` ghi "Phase 3 design, not implemented"), CRC helper | không dùng code firmware; repo ghi "DO NOT DEPLOY TO PRODUCTION" |
| Stack standby trên laptop | **không** cho đường ghi; có thể giữ làm báo cáo đọc-only nếu owner muốn | phải tách tài nguyên, không chung DB |
| Web kiosk hiện tại (`kiosk.js`, camera jsQR) | **có**: UI và giải mã camera; thay lớp gọi API sang edge, thêm trạng thái provisional | cần chỉnh nhỏ, ở repo MESFlow |

## 9. Backlog bổ sung cho laptop (P0/P1, ngày-người)
| ID | Hạng mục | Phụ thuộc | Ước lượng | Tiêu chí |
| --- | --- | --- | --- | --- |
| L-P0-1 | Owner xử lý S-1..S-4; quyết định stack standby | — | 1 d (owner) | biên bản, secret/dữ liệu production không còn trên đĩa không mã hóa |
| L-P0-2 | Dịch vụ edge lõi (SQLite WAL, ACK sau COMMIT, outbox, replay v1, health, watchdog), systemd hardening | ADR duyệt | 10 d | T-01/02/03/04/05/13 PASS |
| L-P0-3 | Trang kiosk phục vụ từ edge (loopback, camera, USB HID, nhập tay, provisional) | L-P0-2 | 6 d | T-01/02/07 PASS trên trình duyệt kiosk thật |
| L-P0-4 | Lease/fencing per station (cloud cấp, edge tuân thủ, cloud từ chối đường thẳng) | L-P0-2, backend | 6 d | T-10 PASS |
| L-P0-5 | Snapshot ký (NV/op/QC hold/thu hồi) + quy tắc fail-closed | L-P0-2 | 8 d | T-08/09/11 PASS |
| L-P0-6 | Nguồn/ngủ/cập nhật: mask sleep, pin cạn thì tắt sạch, cửa sổ cập nhật, đo pin | — | 2 d | T-16/17 PASS |
| L-P0-7 | Sao chép 5 phút sang máy thứ hai + khôi phục; mã hóa thư mục dữ liệu | L-P0-2 | 4 d | T-14 PASS, RPO đo được |
| L-P0-8 | ufw/ACL + auth cục bộ (token thiết bị, tài khoản giám sát) | L-P0-2 | 4 d | T-18 PASS |
| L-P0-9 | Shadow mode M2 + đối soát theo ca | L-P0-2..3 | 3 d + 7 ngày chạy | tổng khớp 7 ngày |
| L-P1-1 | ESP qua hotspot trỏ edge (sau nghiệm thu 5.6.17) | G1–G4 ESP | 2 d | T-15 PASS |
| L-P1-2 | HTTPS LAN với CA nội bộ (máy khác + ESP nạp CA) | L-P0-8 | 5 d | camera máy khác chạy; ESP pin CA |
| L-P1-3 | Đóng gói Windows Service (nếu có laptop Windows) | L-P0-2 | 4 d | tương đương T-03/16/17 trên Windows |
| L-P1-4 | UPS nhỏ cho router/switch | — | mua sắm | LAN sống ≥ thời gian pin laptop |
| L-P1-5 | Mã hóa toàn đĩa (LUKS) khi cài lại máy | cửa sổ bảo trì | 1 d | đĩa mã hóa |

- **Tổng L-P0: ≈ 44 d**, chưa kể 7 ngày shadow.
- So với lộ trình mini PC (`07`, P0 ≈ 79 d), phần trùng (snapshot ký, fencing, contract) được dùng chung. Laptop bỏ được mua sắm/lắp đặt, nhưng thêm rủi ro **single disk, pin, cập nhật desktop và tài nguyên chia sẻ với trình duyệt**.
- Khi mở rộng nhiều trạm, nên chuyển dần sang máy chuyên dụng.

## 10. Blocker / cần quyết định
1. **S-1..S-4** (§2.3): owner xử lý trước khi lưu thêm dữ liệu sản xuất trên laptop.
2. **Stack standby hiện có:** ai sở hữu, giữ hay gỡ (tài nguyên và rủi ro).
3. **Duyệt ADR-001 + phương án laptop** (thay mini PC giai đoạn đầu).
4. **Máy thứ hai nhận bản sao** (RPO khi mất laptop) và **UPS router**.
5. **Firmware ESP 5.6.17** nghiệm thu phần cứng trước khi ESP trỏ về edge.
6. **Chính sách QC hold** (danh sách op, hạn 12 h).
