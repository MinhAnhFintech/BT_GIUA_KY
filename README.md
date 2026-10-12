# Hệ thống phân tích cơ hội đầu tư cổ phiếu

Phân tích cổ phiếu niêm yết Việt Nam (giá, BCTC, chỉ số tài chính, tin tức) và xuất báo cáo PDF tự động theo nhu cầu người dùng.

| Thành phần | Công nghệ |
|---|---|
| Database | PostgreSQL 16 (Docker) |
| Backend | FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Frontend | Next.js (App Router), Tailwind CSS, shadcn/ui, TanStack Query |

## Chạy dự án (môi trường dev)

Yêu cầu: Python ≥ 3.10, Node.js ≥ 20, Docker Desktop.

```powershell
# 1. Database
docker compose up -d db

# 2. Backend  ->  http://localhost:8000/docs
cd backend
py -m venv venv
.\venv\Scripts\pip install -r requirements.txt
copy .env.example .env
.\venv\Scripts\alembic upgrade head
.\venv\Scripts\uvicorn app.main:app --reload --port 8000

# 3. Frontend  ->  http://localhost:3000
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

## Cấu trúc backend (Repository Pattern)

```text
backend/app/
├── api/           # Router (endpoint)          -> gọi services
├── core/          # config, kết nối DB
├── models/        # SQLAlchemy models (6 bảng)
├── schemas/       # Pydantic request/response
├── repositories/  # CRUD trực tiếp với DB
├── services/      # Logic nghiệp vụ             -> gọi repositories
└── main.py
```

## Lược đồ dữ liệu

| Bảng | Nội dung | Khoá duy nhất |
|---|---|---|
| `stocks` | Danh mục mã, sàn, ngành, cờ VN30 | `ticker` |
| `stock_prices` | OHLCV theo ngày | `(stock_id, trade_date)` |
| `financial_ratios` | Chỉ số định giá/hiệu quả + số liệu BCTC gốc cho Piotroski; `quarter = 0` là số liệu năm | `(stock_id, year, quarter)` |
| `stock_news` | Tin tức + nhãn/điểm sentiment | `(stock_id, url)` |
| `annual_reports` | Báo cáo thường niên, kết quả bóc tách (JSONB) | `(stock_id, year)` |
| `report_tasks` | Tác vụ xuất PDF bất đồng bộ (UUID, trạng thái, tuỳ chọn người dùng) | `id` |

Thay đổi model → tạo migration: `alembic revision --autogenerate -m "mô tả"` rồi `alembic upgrade head`.
