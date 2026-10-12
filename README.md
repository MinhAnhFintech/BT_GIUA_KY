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

## API phân tích

| Endpoint | Mô tả |
|---|---|
| `GET /api/v1/stocks/search?q=` | Tìm theo mã hoặc tên, không phân biệt dấu, khớp từng từ ("ngan hang ngoai thuong" → VCB) |
| `GET /api/v1/stocks/{ticker}/history?limit=250&indicators=true` | Nến OHLCV kèm MA20/50/200, RSI14, MACD để vẽ biểu đồ |
| `GET /api/v1/stocks/{ticker}/dashboard` | Phân tích kỹ thuật + cơ bản + khuyến nghị **MUA / NẮM GIỮ / BÁN** |
| `GET /api/v1/stocks/{ticker}/financials?period=year\|quarter` | Chuỗi chỉ số tài chính theo kỳ |

Thời gian phản hồi `/dashboard` (30 mã VN30): trung vị 27 ms, p95 37 ms. Trên Windows nên gọi `127.0.0.1` thay vì `localhost`: "localhost" thử IPv6 trước và mất thêm ~2 giây cho mỗi kết nối mới.

### Mô hình chấm điểm

**Kỹ thuật (0–100)**, chỉ báo tính bằng `pandas-ta` (đã đối chiếu khớp công thức Wilder/EMA chuẩn):
- Xu hướng (40đ): UPTREND khi giá > MA50 > MA200, DOWNTREND khi ngược lại. Mã có dưới 200 phiên thì dùng MA20/MA50.
- MACD (30đ): histogram dương (20đ) và đang mở rộng (10đ).
- RSI14 (20đ): 50–70 được 20đ, 30–50 hoặc dưới 30 (quá bán) được 10đ, trên 70 (quá mua) được 0đ.
- Giá trên MA20 (10đ).

**Cơ bản (0–100)** = Piotroski 35% + ROE 25% + tăng trưởng LNST 20% + định giá 20%. Thành phần nào thiếu dữ liệu thì phân bổ lại trọng số cho các thành phần còn lại.
- **Piotroski F-Score**: 9 tiêu chí theo năm tài chính gần nhất.
  - Tiêu chí "không pha loãng" dùng *tiền thu từ phát hành cổ phiếu > 1% VCSH*, vì ở VN cổ phiếu thưởng rất phổ biến và không phải pha loãng.
  - Ngân hàng, chứng khoán, bảo hiểm dùng **F-Score điều chỉnh 5 tiêu chí**: ROA > 0, ROA tăng, biên ròng tăng, Nợ/VCSH không tăng, không pha loãng.
- **Định giá theo lịch sử của chính cổ phiếu**:
  - Dựng chuỗi P/E và P/B **theo ngày** = giá × số CP hiện tại / (LNST 4 quý | VCSH) *đã công bố tại ngày đó*. BCTC quý được coi là công bố sau 30 ngày, BCTC năm sau 90 ngày, nên không dùng số liệu chưa công bố.
  - Ngân hàng dùng P/B, doanh nghiệp khác dùng P/E.
  - Điểm được tính theo bách phân vị của bội số hiện tại trong lịch sử.
  - Vùng giá tham chiếu = giá khi bội số quay về P25 (kịch bản thận trọng) hoặc trung vị lịch sử.

## Giao diện web (frontend)

Mở http://127.0.0.1:3000 (hoặc http://localhost:3000).

| Trang | Nội dung |
|---|---|
| `/` | **Cơ hội đầu tư VN30**: số mã MUA / NẮM GIỮ / BÁN và bảng xếp hạng theo điểm tổng hợp (lấy từ `GET /stocks/screener`, cache đến khi có dữ liệu mới) |
| `/stocks/{mã}` | Dashboard: giá, 8 ô chỉ số, biểu đồ nến (MA20/50/200, khối lượng, RSI, MACD), khuyến nghị, tín hiệu, dải định giá P/E–P/B, Piotroski, kết quả kinh doanh, rủi ro và chất lượng dữ liệu |

- **Thanh tìm kiếm** (phím tắt `/`): chờ 500 ms sau khi ngừng gõ mới gọi API (gõ "vinamilk" chỉ sinh 1 request), dropdown gợi ý điều hướng được bằng ↑ ↓ Enter Esc. Gõ đúng mã thì nhấn Enter là mở ngay.
- **Watchlist** ở sidebar: bấm ★ trên dashboard để thêm hoặc bỏ mã. Danh sách lưu trong trình duyệt; giá lấy bằng một request `GET /stocks/quotes`.
- **Mã chưa có dữ liệu** (ngoài VN30): trang hiện nút "Đồng bộ dữ liệu ngay". Hệ thống gọi `POST /sync/stocks/{mã}` rồi tự hỏi lại mỗi 3 giây, thường khoảng 10 giây là có dashboard.
- **Dữ liệu**: TanStack Query, `staleTime` 1 phút. Khi làm mới, trang giữ khung cũ và làm mờ nhẹ thay vì nháy skeleton.
- **Biểu đồ**: nến dùng `lightweight-charts` (TradingView) với các khung riêng, không có trục kép. Dải định giá và kết quả kinh doanh dùng `recharts`. Mỗi biểu đồ có chú giải và bảng số liệu đi kèm.
- **Màu sắc**:
  - Tăng/giảm dùng màu trạng thái và luôn kèm mũi tên/dấu ±.
  - MA20/50/200 dùng 3 màu đã kiểm định phân biệt được với người mù màu ở cả chế độ sáng và tối.
  - Dark mode là bộ màu riêng (`next-themes`), không đảo màu tự động.
- **Kiểu dữ liệu TypeScript** sinh từ OpenAPI của backend: `npm run gen:api` (cần backend đang chạy).

**Khuyến nghị** = 60% cơ bản + 40% kỹ thuật: từ 65 điểm là MUA, từ 40 điểm trở xuống là BÁN, còn lại NẮM GIỮ. Độ tin cậy CAO khi cơ bản và kỹ thuật cùng chiều. Dashboard kèm cờ rủi ro (thanh khoản < 1 tỷ/phiên, biến động > 50%/năm, đang lỗ, Nợ/VCSH > 2,5…) và cảnh báo chất lượng dữ liệu.
