# 🚀 HƯỚNG DẪN TRIỂN KHAI HỆ THỐNG CHATBOT GOCLAW (PRODUCTION)

Tài liệu này hướng dẫn chi tiết từng bước cách triển khai (deploy) toàn bộ hệ thống chatbot thông minh đa kênh **GoClaw Presales Agent** trên môi trường của bạn bằng Docker Compose.

---

## 🏗️ Tổng Quan Kiến Trúc Triển Khai

Hệ thống được thiết kế dưới dạng các microservices chạy độc lập và giao tiếp qua mạng nội bộ Docker (`goclaw-net`):

```
                       ┌───────────────────────────────┐
                       │  Khách hàng (Messenger/Telegram)│
                       └───────────────┬───────────────┘
                                       │ HTTPS / Webhook
                                       ▼
                       ┌───────────────────────────────┐
                       │  Ngrok / Cloudflare Tunnel    │
                       └───────────────┬───────────────┘
                                       │ Port 18790
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Docker Network: goclaw-net                                                  │
│                                                                             │
│  ┌──────────────────────┐   gRPC / MCP    ┌──────────────────────────────┐  │
│  │   GoClaw Gateway     ├────────────────►│      MCP CRM Server          │  │
│  │   (Golang Core)      │                 │  (Python Lead Automation)    │  │
│  └──────────┬───────────┘                 └──────────────────────────────┘  │
│             │                                                               │
│             │ PostgreSQL                  ┌──────────────────────────────┐  │
│             ├────────────────────────────►│     MCP Calendar Server      │  │
│             │ (Port 5432)                 │ (Python Google Calendar App) │  │
│             │                             └──────────────────────────────┘  │
│  ┌──────────▼───────────┐                                                   │
│  │      PostgreSQL      │                 ┌──────────────────────────────┐  │
│  │    (pgvector DB)     │                 │   MCP Notification Server    │  │
│  └──────────────────────┘                 │ (Python Telegram/Email SMTP) │  │
│                                           └──────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
```

---

## 📋 Yêu Cầu Hệ Thống & Chuẩn Bị

Trước khi bắt đầu, hãy đảm bảo máy chủ hoặc môi trường deploy của bạn đã cài đặt:
1. **Docker & Docker Compose** (Phiên bản mới nhất).
2. **Domain hoặc Tunneling Tool** (Ngrok / Cloudflare Tunnel) để nhận Webhook từ Facebook Messenger.
3. Các khóa API cần thiết:
   * **Anthropic API Key** (Sử dụng model Claude 3.5 Sonnet hoặc Qwen3.6-plus qua nhà cung cấp).
   * **OpenAI API Key** (Dùng cho Embeddings & Semantic Memory).
   * **Telegram Bot Token & Chat ID** (Nếu dùng kênh Telegram).
   * **Facebook App Credentials** (Page Access Token, App Secret, Page ID).

---

## 🛠️ Các Bước Triển Khai Chi Tiết

### Bước 1: Cấu Hình Biến Môi Trường (`.env`)

Sao chép file `.env.example` thành `.env`:
```bash
cp .env.example .env
```

Mở tệp `.env` và điền đầy đủ các thông tin bí mật của bạn:
```ini
# Cơ sở dữ liệu PostgreSQL
DB_PASSWORD=your_secure_db_password_2026
DB_NAME=goclaw
DB_USER=goclaw_admin
DB_PORT=5432

# Cấu hình AI Engine (Anthropic & OpenAI)
ANTHROPIC_API_KEY=sk-ant-xxx...
OPENAI_API_KEY=sk-proj-xxx...

# Cấu hình Telegram Channel
TELEGRAM_BOT_TOKEN=123456789:ABCdefGhIJKlmNoPQRsTUVwxyZ
TELEGRAM_CHAT_ID=-100xxxxxxxxxx

# Cấu hình MCP Services
CRM_API_KEY=mock_crm_key_12345
GOOGLE_CLIENT_ID=your_google_client_id
GOOGLE_CLIENT_SECRET=your_google_client_secret
GOOGLE_REFRESH_TOKEN=your_google_refresh_token
GOOGLE_USER_EMAIL=your_email@gmail.com

# SMTP Cấu hình gửi mail thông báo
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your_email@gmail.com
SMTP_PASSWORD=your_app_password
SMTP_FROM=noreply@domain.com
```

> [!WARNING]
> Tuyệt đối không commit tệp `.env` hoặc `.env.local` lên GitHub/GitLab. Hãy đảm bảo chúng đã được thêm vào `.gitignore`.

---

### Bước 2: Khởi Chạy Toàn Bộ Stack Bằng Docker Compose

Chạy lệnh sau để tải các image cần thiết, build và chạy hệ thống dưới dạng background:

```bash
docker compose up -d --build
```

Kiểm tra trạng thái hoạt động của các container:
```bash
docker compose ps
```

Nếu thành công, bạn sẽ thấy 5 container đều ở trạng thái `healthy` hoặc `running`:
- `goclaw-postgres` (Port 5432)
- `goclaw-gateway` (Port 18790)
- `goclaw-mcp-crm` (Port 8100)
- `goclaw-mcp-calendar` (Port 8200)
- `goclaw-mcp-notification` (Port 8300)

---

### Bước 3: Đăng Ký Kênh Facebook Fanpage (Webhook & DB)

Để kết nối Fanpage của bạn, hệ thống cần nhận được sự kiện từ Meta gọi về.

#### 1. Thiết lập HTTPS Tunnel (Nếu deploy localhost / test):
Chạy ngrok để expose cổng `18790` ra internet:
```bash
ngrok http 18790
```
Bạn sẽ nhận được một đường dẫn HTTPS công khai, ví dụ: `https://abcd-1234.ngrok-free.app`

#### 2. Cấu hình Webhook trên Meta Developer Portal:
1. Vào ứng dụng Facebook App của bạn tại [Meta for Developers](https://developers.facebook.com/apps/).
2. Chọn sản phẩm **Webhooks**, chọn đối tượng là **Page**.
3. Điền **Callback URL**: `https://abcd-1234.ngrok-free.app/channels/facebook/webhook`
4. Điền **Verify Token**: Tự đặt một chuỗi an toàn (ví dụ: `my_facebook_verify_token_2026`).
5. **Subscribe** (đăng ký) các trường: `messages`, `messaging_postbacks`, `feed`.

#### 3. Chèn Cấu Hình Xác Thực Vào Database:
Kết nối vào PostgreSQL của GoClaw và chạy truy vấn sau để tích hợp Fanpage:

```sql
INSERT INTO channel_instances (
    id, name, display_name, channel_type, agent_id, credentials, config, enabled, tenant_id
) VALUES (
    gen_random_uuid(), 
    'facebook-page', 
    'Facebook Client Support', 
    'facebook', 
    '019e2fe1-3d96-77af-a76e-5911826e62cf', -- ID của Presales Agent
    '{"page_access_token": "YOUR_PAGE_ACCESS_TOKEN", "app_secret": "YOUR_APP_SECRET", "verify_token": "YOUR_VERIFY_TOKEN"}'::bytea, 
    '{
        "page_id": "YOUR_PAGE_ID", 
        "features": {
            "comment_reply": true, 
            "first_inbox": true, 
            "messenger_auto_reply": true
        }, 
        "comment_reply_options": {
            "include_post_context": true, 
            "max_thread_depth": 3
        }, 
        "messenger_options": {
            "session_timeout": "24h"
        }, 
        "first_inbox_message": "Cảm ơn bạn đã bình luận! Mình đã gửi inbox hỗ trợ riêng cho bạn rồi nhé."
    }'::jsonb, 
    true, 
    '0193a5b0-7000-7000-8000-000000000001'
);
```

#### 4. Khởi động lại GoClaw Gateway để nạp cấu hình mới:
```bash
docker compose restart goclaw
```

---

### Bước 4: Giám Sát và Debug Hệ Thống

Để đảm bảo bot hoạt động trơn tru và xem log xử lý thời gian thực, bạn có thể sử dụng các lệnh sau:

* **Xem log của GoClaw Gateway (Bot xử lý, LLM, Webhook):**
  ```bash
  docker compose logs -f goclaw
  ```

* **Xem log của MCP CRM (Tạo lead, log file leads.jsonl):**
  ```bash
  docker compose logs -f mcp-crm
  ```

* **Xem danh sách lead được tạo ra:**
  ```bash
  tail -f logs/leads.jsonl
  ```

* **Truy xuất trực tiếp dữ liệu Agent Evaluations (Đánh giá & Kiểm thử HITL):**
  ```bash
  docker exec -it goclaw-postgres psql -U goclaw -d goclaw -c "SELECT * FROM agent_evaluations ORDER BY created_at DESC LIMIT 5;"
  ```

---

## 📈 Giám Sát Metrics & Tracing

Hệ thống có tích hợp sẵn khả năng đo lường hiệu năng:
* **Prometheus Metrics:** Truy cập cổng `http://localhost:9100/metrics` để thu thập dữ liệu về RAM, CPU và tần suất gọi API.
* **Admin Dashboard:** Địa chỉ `http://localhost:9090` giúp quản lý trạng thái các Agent đang hoạt động.
* **OTLP Tracing:** Tích hợp với Jaeger hoặc OpenTelemetry Collector thông qua endpoint `http://localhost:4317` để trace chi tiết từng chu kỳ LLM `think -> act -> observe`.

---

## 🛑 Dừng Hệ Thống

Khi cần bảo trì hoặc dừng hệ thống:
```bash
# Tắt tạm thời các dịch vụ nhưng giữ lại dữ liệu DB
docker compose down

# Xoá toàn bộ hệ thống và xoá sạch dữ liệu Database
docker compose down -v
```

---

*Hệ thống được thiết kế và bảo mật hóa bởi đội ngũ kiến trúc sư GoClaw AI.*
