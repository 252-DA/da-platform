# Triển khai lên Cloud VM (Azure for Students / VPS Ubuntu)

Bộ cấu hình trong thư mục này giúp dựng **toàn bộ hệ thống trên một VM Linux duy nhất** từ đúng mã nguồn nhánh hiện tại (`context: ../..`), không phụ thuộc CI/GHCR của team và giữ nguyên file [docker-compose.prod.yml](../docker-compose.prod.yml).

## Các thành phần đi kèm
- [docker-compose.cloud.yml](./docker-compose.cloud.yml): Chạy `web` (Next.js standalone), `core-api` (NestJS prod), `postgres` (18), `redis`, `qdrant`, `minio`, `embedding-service`, `mcp-service`, `video-mcp` và các worker Python (`document-worker`, `content-generation-worker`, `micro-content-video-worker`, `outbox-worker`). Dùng thêm `--profile full` nếu muốn bật cả `neo4j`, `ai-tutor`, `enrichment-worker`, `answer-grading-worker`.
- [Caddyfile](./Caddyfile): Reverse proxy duy nhất mở port `80`/`443` ra Internet, tự cấp HTTPS (Let's Encrypt) khi đặt `SITE_ADDRESS` là tên miền thật.
- [.env.cloud.example](./.env.cloud.example): Mẫu biến môi trường.
- [bootstrap-vm.sh](./bootstrap-vm.sh): Script tự động tạo swap 4 GB, cài Docker, sinh cặp khóa Ed25519/RSA, chạy migration và seed phiên demo.

---

## Bước 1 — Tạo VM trên Azure (hoặc GCP/VPS)
1. **Image:** Ubuntu Server `24.04 LTS` (kiến trúc **x86_64**, không chọn ARM để tránh lỗi build bánh xe Python/Manim).
2. **Region:** `Southeast Asia` (Singapore) cho độ trễ thấp từ Việt Nam.
3. **Kích thước VM (tùy chọn theo RAM):**
   - **Tiết kiệm credit (`Standard_B2ms`, 2 vCPU / 8 GB RAM):** Chọn `EMBEDDING_BACKEND=openai` trong `.env.cloud` (gọi API embedding ngoài, tiết kiệm ~3 GB RAM) và chạy profile mặc định (chưa bật `--profile full`).
   - **Chạy full stack nguyên bản (`Standard_B4ms`, 4 vCPU / 16 GB RAM):** Để mặc định `EMBEDDING_BACKEND=bge` (nạp `BAAI/bge-m3` cục bộ) và có thể thêm `--profile full`.
4. **Ổ cứng:** Tối thiểu **64 GB Standard SSD** (vì ảnh Docker + Manim + mô hình embedding + cache chiếm ~25–35 GB).
5. **Networking (Inbound port rules):** Chỉ cần mở 3 port TCP:
   - `22` (SSH — nên giới hạn IP của bạn nếu có thể)
   - `80` (HTTP — bắt buộc để Let's Encrypt xác thực domain)
   - `443` (HTTPS)
6. **Tiết kiệm \$100 credit Azure:** Bật **Auto-shutdown** hằng ngày vào ban đêm trên Azure Portal; khi nào không thuyết trình hoặc không khảo sát, bấm **Stop (Deallocate)** để Azure ngừng tính phí RAM/CPU.

---

## Bước 2 — Trỏ tên miền miễn phí (từ GitHub Student Pack)
1. Lấy miễn phí 1 tên miền (`.me` trên Namecheap hoặc `.live`/`.dev` trên Name.com) và copy **Public IPv4** của Azure VM.
2. Tạo bản ghi **DNS A Record** (vd. `lms.tenban.me` $\rightarrow$ `<Public-IP-VM>`), tắt proxy màu cam nếu muốn Caddy tự cấp SSL trực tiếp tại VM.
3. Nếu **chưa có domain**, cứ để mặc định `SITE_ADDRESS=:80` để truy cập tạm qua `http://<Public-IP-VM>`.

---

## Bước 3 — Clone code & chạy script cài đặt trên VM

SSH vào VM và chạy:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone -b feat/micro-content-feature --recurse-submodules https://github.com/252-DA/da-platform.git /opt/da-platform
cd /opt/da-platform
chmod +x deploy/cloud/bootstrap-vm.sh

# Lần chạy 1: cài Docker, sinh swap 4 GB, sinh khóa JWT/LTI và tạo .env.cloud
./deploy/cloud/bootstrap-vm.sh
```

Mở `.env.cloud` bằng `nano .env.cloud` và điền:
- `GEMINI_API_KEY=...` (bắt buộc)
- `SITE_ADDRESS=lms.tenban.me` (hoặc giữ `:80` nếu dùng IP)
- Nếu dùng domain HTTPS: đặt `LTI_COOKIE_SECURE=true` và `LTI_REDIRECT_URI=https://lms.tenban.me/lti/launch`
- Nếu VM chỉ có **8 GB RAM**: đặt `EMBEDDING_BACKEND=openai` và điền `EMBEDDING_API_BASE_URL` / `EMBEDDING_API_KEY` (hoặc nâng VM lên 16 GB để giữ `bge`)

Sau đó chạy tiếp để build & khởi động toàn bộ dịch vụ:

```bash
# VM 8 GB RAM (cụm Phase 2 Micro-Content + Video + Quiz + RAG + YouTube MCP) + tạo sẵn link demo:
./deploy/cloud/bootstrap-vm.sh --seed-demo

# Hoặc VM 16 GB RAM (bật thêm Neo4j, AI Tutor, Enrichment, Answer Grading):
./deploy/cloud/bootstrap-vm.sh --full --seed-demo
```

> Lưu ý: Lần đầu tiên `docker compose build` và tải ảnh nền sẽ mất khoảng **10–15 phút**; các lần sau rất nhanh nhờ Docker layer cache.

---

## Bước 4 — Vận hành & kiểm tra

- **Mở giao diện quản trị Micro-Content:** Dùng link in ra ở cuối script (`https://lms.tenban.me/manage/micro-content?sid=cloud-demo` hoặc `http://<IP>/manage/micro-content?sid=cloud-demo`).
- **Xem trạng thái container:**
  ```bash
  docker compose -f deploy/cloud/docker-compose.cloud.yml --env-file .env.cloud ps
  ```
- **Xem log worker render video Manim:**
  ```bash
  docker compose -f deploy/cloud/docker-compose.cloud.yml --env-file .env.cloud logs -f micro-content-video-worker
  ```
- **Tạm dừng toàn bộ stack trước khi Deallocate VM:**
  ```bash
  docker compose -f deploy/cloud/docker-compose.cloud.yml --env-file .env.cloud down
  ```
  *(Dữ liệu PostgreSQL, Redis, MinIO, Qdrant nằm trong Docker volumes nên không bị mất khi `down` hoặc restart VM.)*
