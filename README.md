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
copy .env.example .env          # rồi điền VNSTOCK_API_KEY
.\venv\Scripts\alembic upgrade head
.\venv\Scripts\python -m app.cli all     # nạp dữ liệu lần đầu (~8 phút với gói Community)
.\venv\Scripts\uvicorn app.main:app --port 8000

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

## Data pipeline (ETL)

```text
vnstock (VCI) ──Extract──> services/vnstock_client.py   giãn nhịp ≥1.1s/lượt, thử lại khi lỗi / bị giới hạn
              ──Transform─> services/transformers.py    làm sạch OHLCV, chuẩn hoá BCTC, tự tính chỉ số, kiểm tra chất lượng
              ──Load──────> repositories/stock_repo.py  upsert theo khoá duy nhất (chạy lại không tạo trùng)
```

| Job | Lịch (giờ VN) | Phạm vi |
|---|---|---|
| `daily_prices` | 15:30 thứ 2–6 | Giá OHLCV từ 1/1 của 2 năm trước, tăng dần theo ngày |
| `weekly_symbols` | 07:30 thứ 7 | Toàn bộ mã HOSE/HNX/UPCOM, ngành ICB, cờ VN30 |
| `weekly_financials` | 08:00 thứ 7 | BCTC năm + quý (8 kỳ), số CP lưu hành, chỉ số tài chính |

Rổ theo dõi = VN30 + mọi mã từng được đồng bộ qua `POST /api/v1/sync/stocks/{ticker}`.
API: `GET /api/v1/sync/status`, `POST /api/v1/sync/jobs/{job_id}/run`. Log: `backend/logs/app.log`.
Chạy uvicorn **1 worker** (nhiều worker = nhiều scheduler chạy trùng job).

### Quyết định về độ chính xác dữ liệu

- **Chỉ dùng BCTC của VCI.** Khi đối chiếu, BCTC của KBS bị gán nhãn năm ngược (cột "2025" chứa số liệu 2022), còn endpoint `ratio` của VCI chỉ trả dữ liệu 2018.
- **Tự tính chỉ số từ BCTC gốc**, không dùng tỷ số dựng sẵn. Số liệu quý tính theo 4 quý gần nhất (TTM). ROE/ROA dùng bình quân đầu kỳ và cuối kỳ.
- **Giá vnstock là giá đã điều chỉnh.** Vì vậy vốn hoá tại kỳ quá khứ = giá điều chỉnh × số CP lưu hành *hiện tại*, lấy từ `market_cap / current_price` của VCI. Cách này đúng cả khi công ty vừa phát hành thêm cổ phiếu sau kỳ BCTC. Với kỳ cũ, sai số còn lại chỉ đến từ phần điều chỉnh cổ tức tiền mặt (~2%).
- **EPS = LNST cổ đông mẹ / số CP cuối kỳ**, chưa trừ quỹ khen thưởng phúc lợi nên có thể cao hơn EPS công bố. EPS công bố vẫn được lưu trong `raw_data.statements.income_statement.eps_basic_vnd`.
- **Kiểm tra tự động, lưu ở `raw_data.quality_warnings`:** bảng CĐKT phải cân (sai số tối đa 0,5%), tổng 4 quý phải khớp số liệu năm (sai số tối đa 1%), OHLC phải nhất quán. Khi giá quá khứ bị nguồn điều chỉnh, hệ thống tự tải lại toàn bộ lịch sử giá.
- Ngân hàng (`company_type = NH`): doanh thu = tổng thu nhập hoạt động; không tính biên gộp và hệ số thanh toán.

Kiểm thử: `.\venv\Scripts\python -m pytest tests`
