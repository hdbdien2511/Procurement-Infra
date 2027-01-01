# Procurement-Infra - Đóng gói và triển khai bằng Docker (Ubuntu 26.04)

Bộ này chạy toàn bộ hệ thống eProcurement HSC trên một máy chủ ảo (VM) Ubuntu 26.04 do ITD cấp, bằng Docker Engine + Compose plugin. Không dùng Docker Desktop.

> **Trạng thái:** Backend (Node.js) và Frontend (ReactJS) đã có mã cho đăng nhập, ngân sách, nhà cung cấp, rà soát hồ sơ và hợp đồng. Công cụ migration là runner SQL tự viết (`node src/migrate.js`).
> **Chưa xác nhận trên VM:** chưa có ghi nhận bộ Docker này đã build và chạy trên VM Dev. Lần build đầu có thể cần sửa nhỏ, hãy gửi lại log nếu lỗi.

## 1. Kiến trúc

```
Người dùng -> Nginx (80/443)
               |- /api/    -> api (Node.js, cổng 8080 nội bộ)
               |- /admin/  -> web-admin (React, Cổng D)
               |- /        -> web-user  (React, Cổng A)
api -> postgres (5432), redis (6379), rustfs (9000)   [mạng nội bộ, không mở ra ngoài]
```

Chỉ Nginx mở cổng ra ngoài. PostgreSQL, Redis, RustFS không publish port.

## 2. Cấu trúc thư mục trên VM

Ba repo phải nằm cạnh nhau (Dockerfile dùng đường dẫn `../Procurement-Infra/...`):

```
/opt/procurement/
  Procurement-Backend/      mã Backend (đúng tag)
  Procurement-Frontend/     mã Frontend (đúng tag)
  Procurement-Infra/        thư mục này
  releases/                 nơi để file .tar.gz mang lên
  data/                     dữ liệu Prod (postgres, redis, rustfs)
```

**Cấu trúc mã khớp với Dockerfile:**
- Backend: chạy trực tiếp `node src/server.js` (không có bước build), cổng 8080, `GET /health`. Có `package-lock.json` thì Dockerfile cài bằng `npm ci --omit=dev`, build lặp lại được.
- Frontend: workspace npm ở gốc, `apps/user` và `apps/admin` (Vite). `package-lock.json` ở gốc, Dockerfile cài bằng `npm ci`. Base path đọc từ `VITE_BASE_PATH` (admin chạy dưới `/admin/`, hiện chỉ là trang giữ chỗ).

## 3. Việc cần làm với ITD trước (xem thêm `.claude/skills/deploy-workflow.md`)

Hỏi ITD và ghi lại: tài khoản deploy (có trong nhóm `docker` không), ai cài Docker Engine + Compose, VM có ra được Docker Hub và GitHub không, hostname, chứng chỉ TLS (CA nội bộ), cổng firewall, VM này chỉ cho Dev hay dùng chung Prod. Không tự đặt hostname, tài khoản, cổng. Không tự sửa firewall, sshd, chứng chỉ khi ITD chưa đồng ý.

## 4. Chuẩn bị VM

### 4.1 Docker Engine + Compose plugin
Kiểm tra trước, nếu ITD đã cài thì bỏ qua 4.2:
```bash
docker --version
docker compose version     # cần Compose v2.24 trở lên (file prod dùng !override)
```

### 4.2 Cài Docker (chỉ khi ITD cho phép)
Làm theo hướng dẫn chính thức "Install Docker Engine on Ubuntu" tại docs.docker.com, mục dùng apt repository. Sau đó:
```bash
sudo usermod -aG docker "$USER"    # đăng xuất, đăng nhập lại
docker run --rm hello-world
```
Nếu VM không ra được Docker Hub, nhờ ITD cấp registry nội bộ hoặc dùng mục 8.

## 5. Đưa mã lên VM (repo chưa push GitHub - Q-10)

Trên máy local, đã gắn tag (Backend và Frontend cùng phiên bản):
```bash
git tag v0.1.0-rc.1
git archive --format=tar.gz --prefix=Procurement-Backend-v0.1.0-rc.1/ -o Procurement-Backend-v0.1.0-rc.1.tar.gz v0.1.0-rc.1
sha256sum Procurement-Backend-v0.1.0-rc.1.tar.gz
scp Procurement-Backend-v0.1.0-rc.1.tar.gz <user>@<host>:/opt/procurement/releases/
```
Làm tương tự cho Frontend và Infra. Trên VM:
```bash
cd /opt/procurement
sha256sum releases/Procurement-Backend-v0.1.0-rc.1.tar.gz     # so với giá trị local
bash Procurement-Infra/scripts/unpack-release.sh releases/Procurement-Backend-v0.1.0-rc.1.tar.gz Procurement-Backend
bash Procurement-Infra/scripts/unpack-release.sh releases/Procurement-Frontend-v0.1.0-rc.1.tar.gz Procurement-Frontend
```
(Lần đầu, giải nén Infra bằng `tar -xzf` rồi đổi tên thư mục thành `Procurement-Infra`.)

## 6. Cấu hình và chạy (Dev)

```bash
cd /opt/procurement/Procurement-Infra
cp .env.example .env
chmod 600 .env
nano .env        # thay mọi giá trị CHANGE_ME, đặt PUBLIC_URL theo hostname ITD cấp
```
Sinh mật khẩu: `openssl rand -base64 32`.

```bash
docker compose build --no-cache api web-user web-admin
docker compose up -d
docker compose ps
```

### 6.1 Migration và dữ liệu giả
```bash
. scripts/load-env.sh
docker compose exec api sh -c "$MIGRATE_CMD"
```
Mỗi file migration mới phải được chạy thủ công trên từng môi trường (xem bảng theo dõi trong `deploy-workflow.md`). Runner ghi lịch sử vào bảng `schema_migrations`, chạy lại không áp dụng trùng.

**Trước `006_rbac.sql`: sao lưu DB.** File này đổi `SYSTEM_ADMIN` thành `SUPER_ADMIN`. Tài khoản đó sau khi nâng cấp không còn cấu hình nghiệp vụ; `SUPER_ADMIN` phải tạo hoặc chỉ định một tài khoản `ADMIN`.

**`007_budget_type_supplier_eval.sql`:** sao lưu DB trước. Mã chi phí và dòng ngân sách đang có được gán `BAU`, FAD cần rà lại ở trang Danh mục. Bước luồng cũ chưa có loại: bước cuối (và bước không ngưỡng sau cùng) là Phê duyệt, còn lại là Kiểm soát; vào trang Luồng phê duyệt để kiểm tra. Đánh giá NCC cần đặt tiêu chí mở rộng theo nhóm và năm trước khi mở đợt.

**`008_cancel_records.sql`:** thêm trạng thái Đã hủy để `ADMIN` hủy hồ sơ lỗi chưa duyệt xong (bắt buộc ghi lý do, không xóa dữ liệu).

**`009_org_cost_codes.sql`:** thêm Khối (nhãn nhóm) cho Phòng ban, Phòng ban và mã nhân viên cho người dùng, danh sách mã chi phí theo Phòng ban. Phòng ban chưa khai mã thì dùng được mọi mã; khai ở trang Danh mục, Phòng ban.

**`010_budget_apply_versions.sql`:** sao lưu DB trước. Phiếu duyệt xong không còn tự vào Budget Control: FAD bấm Áp dụng chính thức. Phiếu đã hiệu lực trước đó giữ nguyên.

**`011_supplier_divisions.sql`:** sao lưu DB trước. Thêm danh mục NCC theo Phòng ban. Tổng điểm đánh giá NCC đổi thành 90% người dùng chấm + 10% FAD: đợt đang mở phải có điểm FAD mới chốt được, đợt đã duyệt giữ nguyên điểm.

**`012_budget_template.sql`:** thêm nhóm ngân sách cho mã chi phí, số tiền 12 tháng và cột bổ sung cho dòng ngân sách, phục vụ nạp file Excel theo mẫu. Mã chi phí và Cost Center mới chỉ được tạo khi người nạp có quyền `catalog.manage`. Phòng ban phải khai trước trong Danh mục.

**`013_module_views.sql`:** tạo view công khai `public_users`, `public_divisions`, `public_cost_codes` cho kiến trúc Modular Monolith. Phải chạy trước khi dùng bản Backend mới, thiếu view thì nhiều trang báo lỗi.

Tạo `SUPER_ADMIN` đầu tiên trên môi trường chưa có tài khoản (mật khẩu 8-72 ký tự, có chữ và số):
```bash
docker compose exec -e ADMIN_USERNAME='<ten>' -e ADMIN_PASSWORD='<mat-khau>' api node src/create-super-admin.js
```

Tạo nhiều tài khoản nghiệp vụ từ file JSON để ngoài repo (`{"divisions":[{code,name,group}],"users":[{username,fullName,roles,divisions}]}`). Tài khoản đã có thì bỏ qua:
```bash
read -rs USERS_PASSWORD; export USERS_PASSWORD
docker compose exec -T -e USERS_PASSWORD api sh -c 'node src/create-users.js < data/users.dev.json'
```

Nạp dữ liệu giả (chỉ Dev, tài khoản mẫu, danh mục mock thay SUN). Mật khẩu tự đặt, tối thiểu 8 ký tự:
```bash
docker compose exec -e ALLOW_SEED=true -e SEED_PASSWORD='<mat-khau-dev>' api node src/seed.js
```
Tài khoản giả: `bms_officer`, `bms_manager`, `fad_budget2`, `approver`, `exec`, `auditor`, `sysadmin` (SUPER_ADMIN), `admin` (ADMIN), `fad_checker1`, `fad_accountant`, `legal`, `review_lead`. Phòng ban, người đề nghị và trưởng đơn vị khai trên giao diện. **Không chạy seed trên Prod.**

**Dữ liệu nghiệp vụ mẫu để xem giao diện (chỉ Dev):** 8 Phòng ban, 23 phiếu dự toán 2025-2027, sổ biến động, 12 nhà cung cấp. Không tạo hay đổi tài khoản đăng nhập được. Sổ biến động chỉ ghi thêm nên **không xóa được dữ liệu mẫu**, muốn bỏ phải phục hồi bản sao lưu.

```bash
docker compose exec -e ALLOW_SEED=true api node src/seed.js --demo
```

Luồng thử nhanh: tạo một người đề nghị và một trưởng đơn vị của cùng Phòng ban, lập phiếu, duyệt qua Trưởng đơn vị rồi FAD, sau đó FAD Áp dụng chính thức.

### 6.2 Kho tệp RustFS (tương thích S3, thay MinIO)
- Backend lưu tệp rà soát hồ sơ và bản ký ngân sách vào RustFS (`src/shared/storage.js`, tự ký AWS Signature V4, không dùng SDK). Bucket `${S3_BUCKET}` được tạo ở lần ghi tệp đầu tiên, không phải lúc khởi động. Không đặt `S3_ENDPOINT` thì tệp ghi vào thư mục `FILE_DIR` (mặc định `./var/files`); trong compose biến này đã trỏ tới RustFS.
- Compose đang cấp cho Backend khóa gốc của RustFS. Nên cấp khóa riêng quyền hẹp.
- Sao lưu tệp: `bash scripts/backup-files.sh`.
- Console web đang tắt (`RUSTFS_CONSOLE_ENABLE=false`). Chỉ bật tạm khi cần, không publish cổng 9001 ra ngoài.
- Service `rustfs-init` đổi chủ sở hữu volume sang UID 10001 trước khi RustFS khởi động.
- Theo dõi cảnh báo bảo mật tại github.com/rustfs/rustfs/security/advisories. Bản ghim 1.1.0; khi nâng cấp, đọc release note, sao lưu dữ liệu và thử trên Dev trước.

## 7. Kiểm tra (smoke test)

```bash
curl -s http://localhost:${HTTP_PORT}/healthz            # ok
curl -s http://localhost:${HTTP_PORT}/api/health         # {"status":"ok"}
docker compose logs api --tail 30
```
Danh sách: container `healthy`, không restart liên tục, migration xong, đăng nhập/đăng xuất được, chỉ dùng dữ liệu giả trên Dev.

## 8. Khi VM không ra được Docker Hub

Trên máy có mạng, kéo image rồi đóng gói:
```bash
for i in postgres:16-alpine redis:7-alpine nginx:1.27-alpine node:22-slim rustfs/rustfs:1.1.0; do docker pull "$i"; done
docker save -o base-images.tar postgres:16-alpine redis:7-alpine nginx:1.27-alpine node:22-slim rustfs/rustfs:1.1.0
scp base-images.tar <user>@<host>:/opt/procurement/releases/
```
Trên VM: `docker load -i /opt/procurement/releases/base-images.tar`. Phiên bản RustFS lấy từ biến `RUSTFS_IMAGE`, phải trùng với image đã đóng gói.

## 9. Prod (chỉ khi được phép)

Chỉ chạy khi chủ dự án gõ đúng **"I agree to deploy to production"** và đã xác nhận thêm một lần. Chỉ dùng mã từ tag stable `vX.Y.Z` (không dùng `main`). Cần VM Prod do ITD cấp hoặc tách riêng khi dùng chung VM.

```bash
mkdir -p /opt/procurement/data/{postgres,redis,rustfs}
# .env Prod: COMPOSE_PROJECT_NAME=procurement-prod, HTTP_PORT/HTTPS_PORT, DATA_DIR, mật khẩu riêng
docker compose -f docker-compose.yml -f docker-compose.prod.yml build --no-cache api web-user web-admin
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-deps api web-user web-admin nginx
```
Quy tắc: luôn có `-f docker-compose.prod.yml`; không dùng `--force-recreate`; không recreate postgres/redis; sao lưu DB trước mỗi migration.

Dev và Prod chung một VM: bắt buộc khác `COMPOSE_PROJECT_NAME`, `HTTP_PORT`, `HTTPS_PORT`, `DATA_DIR`, mật khẩu. Nên tách VM.

## 10. Vận hành

```bash
docker compose ps
docker compose logs -f api
bash scripts/backup-db.sh                 # tạo backups/*.sql.gz (chmod 600)
docker compose restart api
docker compose down                       # dừng, giữ dữ liệu (không dùng -v)
```
Khôi phục: `gunzip -c backups/<file>.sql.gz | docker compose exec -T postgres psql -U $POSTGRES_USER $POSTGRES_DB` (trên DB trống).

Cập nhật phiên bản: giải nén tag mới (mục 5), đổi `APP_VERSION` trong `.env`, build lại `api web-user web-admin`, chạy migration, `up -d --no-deps`. Rollback: checkout tag stable trước đó và build lại; nếu bản lỗi có migration, cần script down hoặc khôi phục DB (quyết định trước khi deploy).

Giới hạn đăng nhập:
- Nginx: 10 lần/phút mỗi IP (dồn tối đa 6 lần) cho `/api/auth/login`, `sso-mock`, `password`; quá mức trả 429. Nhiều người ra chung một IP (NAT) dùng chung mức này.
- Backend: trong `LOCK_MINUTES` (15) phút, sai 10 lần cùng IP và tên đăng nhập, hoặc 100 lần cùng IP, thì trả 429. Khóa tài khoản theo `MAX_LOGIN_ATTEMPTS` vẫn áp dụng. Bộ đếm mất khi khởi động lại `api`.
- Backend lấy IP từ `X-Real-IP` do Nginx ghi. Nếu đặt thêm proxy hoặc cân bằng tải trước Nginx, cần cấu hình `real_ip` của Nginx, nếu không mọi người bị tính chung một IP.

## 11. HTTPS
Nginx hiện nghe cổng 80. Khi ITD cấp chứng chỉ CA nội bộ: đặt `fullchain.pem`, `privkey.pem` vào `certs/`, mount `./certs:/etc/nginx/certs:ro` cho nginx, bỏ comment khối `server 443` trong `nginx/conf.d/default.conf` và thêm cổng 443 vào compose. Cổng `/admin/` nên giới hạn theo dải IP quản trị (dòng `allow`/`deny` đã chừa sẵn).

## 12. Xử lý sự cố nhanh

| Hiện tượng | Kiểm tra |
| :--- | :--- |
| `api` restart liên tục | `docker compose logs api`, thường do `.env` sai hoặc DB chưa migrate |
| 502 từ Nginx | `docker compose ps`, api/web chưa healthy |
| Build lỗi `npm ci` | `package-lock.json` lệch `package.json` hoặc VM không ra npm registry (hỏi ITD mirror) |
| `permission denied` docker | tài khoản chưa thuộc nhóm `docker` |
| Prod lỗi bind-mount | thư mục `DATA_DIR/...` chưa tạo |

## 13. File trong repo này

| File | Vai trò |
| :--- | :--- |
| `docker-compose.yml` | Dev: postgres, redis, rustfs, api, web-user, web-admin, nginx (volume đặt tên) |
| `docker-compose.prod.yml` | Prod: volume bind vào `DATA_DIR`, mở cổng 443 |
| `.env.example` | Mẫu biến môi trường (không commit `.env`) |
| `docker/api.Dockerfile`, `docker/web.Dockerfile` | Build image Backend và Frontend |
| `nginx/` | Cấu hình reverse proxy, giới hạn tốc độ đăng nhập và đổi mật khẩu |
| `scripts/` | Sao lưu DB, giải nén bản phát hành |

## 14. Giám sát (MON-01..MON-08)

Prometheus + Alertmanager + Loki + Alloy, chạy chồng lên compose chính. **Chưa chạy lần nào**; ngưỡng là đề xuất. Hỏi ITD trước: nếu đã có hệ thống giám sát dùng chung thì nối VM vào đó thay vì bật bộ này.

Cách nhanh trên Dev (làm bước 1, 2 và phần chạy bên dưới; chạy lại được). Script ghi `COMPOSE_FILE` vào `.env` để các lệnh `docker compose` và trình deploy (mục 15) sau này không làm mất bộ giám sát; làm tay thì tự thêm dòng `COMPOSE_FILE=docker-compose.yml:docker-compose.monitoring.yml`:
```bash
bash scripts/enable-monitoring.sh
```

Làm tay, chuẩn bị một lần:
```bash
# 1. Điền các biến "Giám sát" trong .env (xem .env.example)
# 2. Tạo tài khoản DB chỉ đọc số liệu và bật ghi truy vấn chậm hơn 1 giây (không cần khởi động lại DB)
. scripts/load-env.sh
docker compose exec postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -c "CREATE ROLE monitor LOGIN PASSWORD '<PG_MONITOR_PASSWORD>'" \
  -c "GRANT pg_monitor TO monitor" \
  -c "ALTER SYSTEM SET log_min_duration_statement = 1000" \
  -c "SELECT pg_reload_conf()"
# 3. Lịch trạng thái container và sao lưu
crontab -e     # dán nội dung monitoring/cron.example
```

Chạy:
```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```
Prod: `-f docker-compose.yml -f docker-compose.prod.yml -f docker-compose.monitoring.yml`, rồi `up -d --no-deps prometheus alertmanager node-exporter cadvisor blackbox postgres-exporter redis-exporter loki alloy api` để không đụng postgres/redis.

Xem số liệu ngay trong app: đăng nhập tài khoản `SUPER_ADMIN`, vào **Quản trị > Giám sát hạ tầng**. Api đọc Prometheus, Alertmanager, Loki qua mạng nội bộ; không mở thêm cổng nào. Cần build lại `api` và `web-user` đúng bản có trang này.

Không dùng Grafana. Máy chủ còn container Grafana từ bản trước thì gỡ (lệnh đầu xóa container, lệnh sau xóa dữ liệu của nó):
```bash
docker ps -aq --filter label=com.docker.compose.service=grafana | xargs -r docker rm -f
docker volume ls -q --filter label=com.docker.compose.volume=grafanadata | xargs -r docker volume rm
```

| Mã | Cách đo | Cấu hình |
| :--- | :--- | :--- |
| MON-01 | node-exporter | `monitoring/prometheus/rules/alerts.yml` |
| MON-02 | `scripts/container-status.sh` (cron), cAdvisor cho tài nguyên | cron |
| MON-03 | blackbox gọi `/healthz`, `/api/health`; 5xx đếm từ log Nginx | rules của Prometheus và Loki |
| MON-04 | postgres-exporter | role `monitor` |
| MON-05 | redis-exporter, blackbox gọi RustFS | - |
| MON-06 | `backup-db.sh`, `backup-files.sh` ghi số đo | cron |
| MON-07 | Alloy gom log container vào Loki (giữ 30 ngày) | `monitoring/loki/` |
| MON-08 | blackbox đọc hạn chứng chỉ | `monitoring/prometheus/targets/tls.yml` |

Giới hạn cần biết:
- Mặc định cảnh báo **không gửi đi đâu**, chỉ hiện trên trang giám sát. Cấu hình mail theo `monitoring/alertmanager/alertmanager.email.example.yml`.
- Bộ giám sát nằm cùng VM: VM sập thì không ai báo. Cần một nơi bên ngoài (hệ thống của ITD) gọi `/healthz`.
- Sao lưu vẫn nằm trên VM. Chép ra nơi khác theo chuẩn của ITD. Chưa có việc xóa bản cũ.
- cAdvisor chạy `privileged`, Alloy đọc `docker.sock`: cần ITD/ATTT đồng ý.
- Một VM chỉ chạy một bộ giám sát. Nếu Dev và Prod chung VM thì cần chỉnh thêm.
- VM không ra Internet: thêm các image trong `docker-compose.monitoring.yml` vào gói `docker save` (mục 8).

## 15. Triển khai từ giao diện (chỉ SUPER_ADMIN)

Trang **Hệ thống > Phiên bản và triển khai** ghi yêu cầu vào `deploy-state/request.json`. `scripts/deploy-agent.py` chạy trên VM (ngoài container) đọc yêu cầu, rồi: sao lưu DB, lấy mã theo tag, build, chạy migration, khởi động, kiểm tra `/health`, lỗi thì quay lại bản trước. Migration đã chạy **không** tự hoàn tác, nên migration phải tương thích ngược.

Điều kiện: VM ra được GitHub; `Procurement-Backend`, `Procurement-Frontend` là `git clone` đặt cạnh thư mục Infra; phiên bản là tag `vX.Y.Z-rc.N` hoặc `vX.Y.Z` đã **push** ở cả hai repo. Thư mục Infra không tự cập nhật.

Cài một lần (cần ITD đồng ý):
```bash
cd /opt/procurement/Procurement-Infra
mkdir -p deploy-state
sudo chown 1000:"$(id -gn)" deploy-state && sudo chmod 2775 deploy-state   # 1000 = user node trong container api
# .env: DEPLOY_ENV, DEPLOY_DIR
sudo cp systemd/procurement-deploy.* /etc/systemd/system/   # sửa User= trong file .service
sudo systemctl daemon-reload
sudo systemctl enable --now procurement-deploy.path procurement-deploy.timer
docker compose up -d api
```
Xem log trình chạy: `journalctl -u procurement-deploy`. Kiểm thử: `python3 -m unittest discover test`.

Lưu ý an toàn: ai đẩy được tag lên hai repo thì đưa được mã vào VM. Giữ tài khoản GitHub bật xác thực 2 lớp; chỉ bật tự động cập nhật trên Dev.

## 16. Tab Roadmap (chỉ SUPER_ADMIN)

Màn `Hệ thống > Roadmap` đọc bảng việc (mục 6) trong `roadmap.md`. Tệp là tài liệu nội bộ, không nằm trong kho mã. Cách thường dùng: bấm `Tải tệp roadmap.md` trên màn đó (cần migration 043). Cách khác: chép tay lên VM như dưới; bản nào mới hơn thì màn hình dùng.

```bash
# Máy trạm
scp docs/03-san-pham/roadmap.md <user>@<vm>:/opt/<app>/<infra>/roadmap/roadmap.md
```

- Thư mục mặc định `./roadmap` cạnh `docker-compose.yml`; đổi bằng `ROADMAP_DIR` trong `.env`. Tạo thư mục trước khi `up` để Docker không tạo bằng quyền root.
- Gắn chỉ đọc. Chép đè tệp là màn hình nhận bản mới, không cần khởi động lại.
- Tệp phải đọc được bởi người dùng `node` trong container (`chmod 644`).
- Cần migration `042_roadmap_marks.sql`.
