<div align="center">

<a href="https://minhanhfintech.github.io/BT_GIUA_KY/"><img src="docs/assets/banner.svg" alt="StockLens VN - Phân tích cơ hội đầu tư cổ phiếu VN30" width="100%"></a>

**Hệ thống phân tích cổ phiếu niêm yết Việt Nam:** giá, báo cáo tài chính, định giá, tin tức,<br>chấm điểm **MUA / NẮM GIỮ / BÁN** và xuất báo cáo PDF tự động.

![Next.js](https://img.shields.io/badge/Next.js_16-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL_16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)

### [🚀 BẤM VÀO ĐÂY ĐỂ XEM WEB](https://minhanhfintech.github.io/BT_GIUA_KY/)

<a href="https://minhanhfintech.github.io/BT_GIUA_KY/"><img src="docs/assets/demo.gif" alt="Giao diện StockLens VN: bảng xếp hạng VN30, trang FPT, AI Insights" width="92%"></a>

<sub>Bản demo online dùng số liệu chụp sẵn (giá tới 25/12/2026), chỉ để xem. Xuất PDF và đồng bộ dữ liệu cần chạy trên máy.</sub>

</div>

## ✨ Tính năng

| | |
|---|---|
| 🏆 **Xếp hạng VN30** | Điểm tổng hợp = 60% cơ bản + 40% kỹ thuật cho 30 mã |
| 📈 **Kỹ thuật** | Nến, MA20/50/200, RSI, MACD, xu hướng |
| 💰 **Cơ bản & định giá** | Piotroski F-Score, ROE, dải P/E – P/B lịch sử, vùng giá tham chiếu |
| 🤖 **AI Insights** | Cảm xúc tin tức (PhoBERT + từ điển tài chính), từ khoá nổi bật |
| 📑 **Tài liệu & BCTC** | Kho PDF của doanh nghiệp, OCR và đối chiếu số liệu |
| 📄 **Báo cáo PDF** | Chọn mục cần xuất, tạo báo cáo A4 tự động |

## 🧭 Kiến trúc

```mermaid
flowchart LR
    V[vnstock<br/>giá, BCTC] --> E[ETL + Scheduler]
    C[CafeF<br/>tin tức, PDF] --> E
    E --> D[(PostgreSQL)]
    D --> A[FastAPI<br/>chấm điểm, AI, OCR]
    A --> W[Next.js<br/>StockLens VN]
    A --> P[Báo cáo PDF]
```

## 🐳 Chạy trên máy bằng Docker

Yêu cầu: Docker Desktop.

```powershell
git clone https://github.com/MinhAnhFintech/BT_GIUA_KY.git
cd BT_GIUA_KY
docker compose up -d      # lần đầu build khoảng 10-15 phút
```

Xong thì mở trình duyệt vào `localhost`, cổng **3000**. **Có số liệu ngay**: khi database còn trống, backend tự tạo bảng và nạp dữ liệu mẫu (`backend/seed/demo_data.zip`, giá tới 25/12/2026).

> [!NOTE]
> Từ 10/11/2026, kho cài đặt của `vnstock` 4.x đã ngừng phục vụ, nên máy mới không cài được thư viện này. Web vẫn chạy đầy đủ bằng dữ liệu mẫu, chỉ **không đồng bộ được giá và BCTC mới**. Muốn cập nhật tiếp cần chuyển sang [Vnstock thế hệ 6](https://vnstocks.com/onboard-member/migration).

<details>
<summary><b>🛠️ Chạy môi trường dev (không dùng Docker cho backend / frontend)</b></summary>
<br>

Yêu cầu: Python ≥ 3.10, Node.js ≥ 20, Docker Desktop.

```powershell
# 1. Database
docker compose up -d db

# 2. Backend (cổng 8000, tài liệu API ở /docs)
cd backend
py -m venv venv
.\venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # rồi điền VNSTOCK_API_KEY
.\venv\Scripts\alembic upgrade head
.\venv\Scripts\python -m app.seed        # nạp dữ liệu mẫu khi DB còn trống
.\venv\Scripts\uvicorn app.main:app --port 8000

# 3. Frontend (cổng 3000)
cd frontend
npm install
npm run dev                     # API mặc định http://127.0.0.1:8000/api/v1; đổi bằng NEXT_PUBLIC_API_URL trong .env.local
```

</details>

<details>
<summary><b>🩺 Xử lý sự cố</b></summary>
<br>

| Hiện tượng | Nguyên nhân | Cách xử lý |
|---|---|---|
| Web hiện 0 mã, báo "Không kết nối được máy chủ phân tích" | Backend chưa chạy hoặc không kết nối được database | Xem `docker compose ps` và `docker compose logs backend`. Nếu có khai báo `SHARED_DATABASE_URL`, kiểm tra database đó còn hoạt động |
| Giá ở bảng xếp hạng khác giá ở danh sách theo dõi | Trang được mở đúng lúc đang sync giá nên backend cache kết quả dở dang | `docker compose restart backend` |
| Một vài mã thiếu giá mới, log báo `Rate limit exceeded` | Không có API key: chỉ 20 lượt gọi/phút | Điền `VNSTOCK_API_KEY` (60 lượt/phút), hoặc chạy lại riêng mã bị thiếu: `docker compose exec backend python -m app.cli prices --tickers SHB` |

</details>

## 📚 Tài liệu kỹ thuật

Bấm vào từng mục để mở.

<details>
<summary><b>🗂️ Cấu trúc backend (Repository Pattern)</b></summary>
<br>

```text
backend/app/
├── api/           # Router (endpoint)          -> gọi services
├── core/          # config, kết nối DB
├── models/        # SQLAlchemy models (7 bảng)
├── schemas/       # Pydantic request/response
├── repositories/  # CRUD trực tiếp với DB
├── services/      # Logic nghiệp vụ             -> gọi repositories
└── main.py
```

</details>

<details>
<summary><b>🧱 Lược đồ dữ liệu</b></summary>
<br>

| Bảng | Nội dung | Khoá duy nhất |
|---|---|---|
| `stocks` | Danh mục mã, sàn, ngành, cờ VN30 | `ticker` |
| `stock_prices` | OHLCV theo ngày | `(stock_id, trade_date)` |
| `financial_ratios` | Chỉ số định giá/hiệu quả + số liệu BCTC gốc cho Piotroski; `quarter = 0` là số liệu năm | `(stock_id, year, quarter)` |
| `stock_news` | Tin tức + nhãn/điểm sentiment | `(stock_id, url)` |
| `annual_reports` | Báo cáo thường niên, kết quả bóc tách (JSONB) | `(stock_id, year)` |
| `company_documents` | Danh mục tài liệu PDF (BCTC, BCTN, nghị quyết...) và kết quả bóc tách | `(stock_id, url)` |
| `report_tasks` | Tác vụ xuất PDF bất đồng bộ (UUID, trạng thái, tuỳ chọn người dùng) | `id` |

Thay đổi model → tạo migration: `alembic revision --autogenerate -m "mô tả"` rồi `alembic upgrade head`.

</details>

<details>
<summary><b>🔄 Data pipeline (ETL)</b></summary>
<br>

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
| `news` | 08:00, 12:00, 17:00, 21:00 hằng ngày | Tin CafeF mới + chấm sentiment (xem mục AI Insights) |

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

</details>

<details>
<summary><b>📐 API phân tích & mô hình chấm điểm</b></summary>
<br>

| Endpoint | Mô tả |
|---|---|
| `GET /api/v1/stocks/search?q=` | Tìm theo mã hoặc tên, không phân biệt dấu, khớp từng từ ("ngan hang ngoai thuong" → VCB) |
| `GET /api/v1/stocks/{ticker}/history?limit=250&indicators=true` | Nến OHLCV kèm MA20/50/200, RSI14, MACD để vẽ biểu đồ |
| `GET /api/v1/stocks/{ticker}/dashboard` | Phân tích kỹ thuật + cơ bản + khuyến nghị **MUA / NẮM GIỮ / BÁN** |
| `GET /api/v1/stocks/{ticker}/financials?period=year\|quarter` | Chuỗi chỉ số tài chính theo kỳ |
| `GET /api/v1/stocks/{ticker}/insights?days=90` | Sentiment tin tức, tin nổi bật, từ khoá (word cloud), Tầm nhìn / Rủi ro / Kế hoạch doanh thu từ BCTN |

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

</details>

<details>
<summary><b>🖥️ Giao diện web</b></summary>
<br>

Xem ngay tại [bản demo online](https://minhanhfintech.github.io/BT_GIUA_KY/).

| Trang | Nội dung |
|---|---|
| `/` | **Cơ hội đầu tư VN30**: số mã MUA / NẮM GIỮ / BÁN và bảng xếp hạng theo điểm tổng hợp (lấy từ `GET /stocks/screener`, cache theo phiên giá / BCTC mới nhất, xem mục Xử lý sự cố) |
| `/stocks/{mã}` | Tab **Tổng quan** — Dashboard: giá, 8 ô chỉ số, biểu đồ nến (MA20/50/200, khối lượng, RSI, MACD), khuyến nghị, tín hiệu, dải định giá P/E–P/B, Piotroski, kết quả kinh doanh, rủi ro và chất lượng dữ liệu. Tab **AI Insights** — sentiment tin tức, word cloud, báo cáo thường niên |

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

</details>

<details>
<summary><b>🤖 AI Insights: tin tức, báo cáo thường niên, BCTC PDF</b></summary>
<br>

Tab **AI Insights** trên trang `/stocks/{mã}`: chỉ số cảm xúc tin tức theo tuần, word cloud từ khoá, tin nổi bật, toàn bộ tin (lọc theo nhãn) và thẻ Báo cáo thường niên.

### Sentiment tin tức

```text
CafeF (AJAX tin doanh nghiệp, 30 tin/trang) ──> services/news_client.py   tiêu đề, thời gian, link; sapo (meta description) cho bài mới
                                             ──> services/ai_service.py    gán nhãn POSITIVE / NEGATIVE / NEUTRAL + điểm [-1, 1]
                                             ──> stock_news                upsert theo (stock_id, url), chỉ chấm tin chưa có
```

- **Tin công bố thông tin** (`FPT: Nghị quyết HĐQT...`): dùng luật. Mặc định trung lập; người nội bộ mua là tích cực; bán, bị xử phạt hoặc cảnh báo là tiêu cực.
- **Tin báo chí**: xác suất của PhoBERT (`wonrax/phobert-base-vietnamese-sentiment`, văn bản tách từ bằng PyVi) trộn 50/50 với từ điển thuật ngữ tài chính (lãi/lỗ, mua/bán ròng, chống bán phá giá...). Nếu nhãn tích cực hoặc tiêu cực có xác suất < 0,55 thì xếp trung lập.
- **Lý do không dùng model trần**: model công khai được huấn luyện trên review thương mại điện tử, không phải tin tài chính. Đánh giá trên **112 tin của 8 mã**, gán nhãn tay *trước* khi chạy, không trùng tập dùng để thiết kế:

  | Cách | Độ chính xác | Macro-F1 |
  |---|---|---|
  | Đoán toàn bộ là trung lập | 73% | 0,28 |
  | PhoBERT trần | 71% | 0,56 |
  | **Hybrid (đang dùng)** | **84%** | **0,62** |

- Lỗi còn lại chủ yếu là thận trọng: tin tốt bị xếp trung lập. Lớp tiêu cực chỉ có 5 tin trong tập kiểm thử nên còn ít căn cứ đánh giá.
- `sentiment_score = P(tích cực) − P(tiêu cực)`. Điểm trung bình ≥ +0,15 là "TÍCH CỰC", ≤ −0,15 là "TIÊU CỰC".
- **Từ khoá**: từ ghép (PyVi) xuất hiện ở ≥ 2 tin, bỏ từ dừng và tên công ty. Cỡ chữ theo số tin; màu và ▲▼ theo cảm xúc trung bình.
- Lần chạy đầu lùi tối đa 3 trang (~90 tin/mã); các lần sau chỉ tải trang 1. Model được tải từ Hugging Face ở lần chạy đầu (~540 MB, lưu cache tại `~/.cache/huggingface`).

### Bóc tách Báo cáo thường niên (PDF)

```powershell
.\venv\Scripts\python scripts\mine_annual_report.py --samples          # BCTN FPT 2023 + 2025 từ fpt.com
.\venv\Scripts\python scripts\mine_annual_report.py --ticker VNM --year 2025 --url <link PDF>   # hoặc --file <đường dẫn>
.\venv\Scripts\python scripts\mine_annual_report.py --samples --dry-run   # chỉ in kết quả, không ghi DB
```

`services/annual_report_miner.py` chạy offline, kết hợp bộ đọc theo bố cục (PyMuPDF) với mã nguồn **vn-annual-report-miner** (`app/vendor/arminer`, MIT; xem mục dưới). Kết quả ghi vào `annual_reports.extracted_data` (JSONB), kèm số trang để đối chiếu:

- **Rủi ro**: bảng 3 cột *Tên rủi ro | Nội dung | Biện pháp*.
  - Thứ tự chữ trong bảng PDF bị xáo, nên ghép theo toạ độ: cột lấy từ dòng tiêu đề, hàng lấy từ đường kẻ ngang.
  - Xử lý được tên rủi ro xuống dòng, 2 bảng cạnh nhau hoặc chồng nhau trên một trang, và bảng kéo sang trang sau.
- **Kế hoạch doanh thu / LNTT năm sau**:
  - Với bảng có dòng "Tổng": số liệu được tự kiểm tra chéo, tức % tăng trưởng tự tính phải khớp % in trong báo cáo.
  - Với infographic: lấy số lớn cạnh nhãn, kèm % doanh nghiệp tự công bố.
- **Tầm nhìn / sứ mệnh**: chấm điểm đoạn văn chứa "mong muốn trở thành / tầm nhìn / sứ mệnh", ưu tiên trang có tiêu đề tương ứng, loại đoạn tiểu sử lãnh đạo.
- **Chuẩn hoá**: Unicode NFC, vì một số trang lưu tiếng Việt dạng tổ hợp. Bỏ menu điều hướng lặp trên >15% số trang.
- **Kết quả với FPT**:

  | Báo cáo | Rủi ro | Kế hoạch năm sau | Kiểm tra chéo |
  |---|---|---|---|
  | BCTN 2023 | 9/9 | DT 61.850 tỷ (+17,5%), LNTT 10.875 tỷ (+18,2%) | Khớp |
  | BCTN 2025 | 10/10 | DT 58.580 tỷ, LNTT 11.629 tỷ | Infographic, không kiểm tra chéo được |

- **Chủ đề (arminer)**: đếm số lần đề cập **AI, Chuyển đổi số, ESG (tách Môi trường / Xã hội / Quản trị), Fintech** trên 10.000 từ bằng từ điển và bộ khớp từ khoá của arminer, kèm từ khoá nổi bật và câu ví dụ có số trang. Chỉ số này so sánh được giữa các năm (FPT, AI: 14,6 năm 2023 → 37,9 năm 2025) và giữa các công ty.
  - Từ điển AI của arminer có nhóm `context_outcomes` gồm các cụm chung chung ("khách hàng", "tiết kiệm chi phí", "độ chính xác"). Chính tác giả ghi chú "không được kết luận AI chỉ từ hit", nên nhóm này không được tính (nếu tính, FPT 2023 bị cộng thêm 136 lần "AI").
- **Bản scan / OCR (arminer)**: `OCREngine` phân loại từng trang (chữ gốc, scan, hay font hỏng) và OCR riêng các trang scan bằng **EasyOCR** (hoặc Tesseract nếu máy có cài), có sửa lỗi dấu tiếng Việt.
  - Chữ OCR được đưa vào bước tìm tầm nhìn và kế hoạch (có cách đọc riêng "Doanh thu … Tổng 52.618 61.850").
  - Bảng rủi ro trên trang scan chưa ghép được, vì chữ OCR không có toạ độ cột.
  - Kế hoạch đọc từ OCR luôn được đánh dấu cần đối chiếu: OCR hay đọc "17,5%" thành "17,59" nên không dùng để kiểm tra chéo.
  - Kiểm chứng: trang 47 BCTN FPT 2023 chuyển thành ảnh → OCR vẫn lấy đúng DT 61.850 tỷ. Test chậm (~1 phút) chạy bằng `RUN_OCR_TESTS=1`.
  - Lần OCR đầu tải model EasyOCR (~100 MB) về `~/.EasyOCR`.

#### Mã nguồn vn-annual-report-miner (`backend/app/vendor/arminer`)

Thư viện không có trên PyPI, nên chỉ chép 4 module cần dùng từ commit `b52b4d2` cùng 4 từ điển và giữ nguyên `LICENSE` (MIT). Chi tiết ở `app/vendor/arminer/README.md`. Các điểm khác bản gốc:

- **Không chép `utils/env.py`.**
  - File này nhúng sẵn một Hugging Face token và gán vào `HF_TOKEN` của cả tiến trình khi máy chưa có token riêng.
  - Nó cũng tự tạo và nạp `.env`.
  - Phần tìm Tesseract được viết lại tối giản.
- **Sửa lỗi chuẩn hoá dấu của bản gốc.** Quy tắc "hoà → hòa" bị áp cả giữa từ nên làm hỏng chữ ("toàn" → "tòan", "hoạt" → "họat", "kiểm soát" → "kiểm sóat", "quý" → "qúy"). Nay quy tắc chỉ áp ở cuối âm tiết.
- **Thay đổi kỹ thuật**: thêm `extract_pages()` để giữ số trang, dùng `logging` thay `loguru`, và đổi sang import tương đối.

### Kho tài liệu PDF & đào Báo cáo tài chính

Tab **Tài liệu & BCTC** trên trang `/stocks/{mã}`.

**Kho tài liệu.** Danh mục mọi file PDF của doanh nghiệp, lấy từ trang "Tài liệu" của CafeF qua endpoint JSON `FileBCTC.ashx`. Với 32 mã đang theo dõi, kho có **9.975 tài liệu**:

| Loại | Số file | Từ năm |
|---|---|---|
| Báo cáo tài chính (quý / bán niên / năm, hợp nhất / công ty mẹ, kiểm toán / soát xét) | 4.955 | 2002 |
| Nghị quyết HĐQT / ĐHĐCĐ | 3.778 | 2010 |
| Báo cáo quản trị công ty | 601 | 2013 |
| Báo cáo thường niên | 448 | 2002 |
| Điều lệ, bản cáo bạch | 193 | 2009 |

- Lưu ở bảng `company_documents`, kèm kỳ, loại và trạng thái kiểm toán.
- Một số link CafeF trỏ sai máy chủ CDN, nên khi tải sẽ thử lần lượt `cafef1` / `cafefnew` / `cafef`.

**Đào BCTC PDF.** Code ở `services/financial_report_miner.py` và `financial_templates.py`.

Phần lớn BCTC là **bản scan** có chữ ký số và dấu đỏ (FPT 2025: 72/73 trang không có lớp chữ), nên dùng OCR của arminer/EasyOCR. Các bước:

1. **Tìm trang.** OCR riêng phần đầu từng trang (~3 giây/trang) và so khớp sau khi bỏ dấu. Bước này xử lý được:
   - mục lục bị OCR thành "myc lyc";
   - tiêu đề kiểm toán nằm dưới letterhead của hãng kiểm toán;
   - mẫu ngân hàng B03/TCTD;
   - trang KQKD in khổ ngang nhưng scan dọc: tự thử xoay 90° / 270° / 180° và chọn hướng đọc được nhiều từ tiếng Việt nhất.
2. **Ý kiến kiểm toán** (VSA 700/705/706): phân loại chấp nhận toàn phần / ngoại trừ / trái ngược / từ chối; lấy tên hãng kiểm toán, câu kết luận và đoạn "vấn đề cần nhấn mạnh".
3. **Bảng KQKD.** OCR có toạ độ rồi ghép lại thành bảng:
   - Nhận chỉ tiêu theo **tên dòng**, không theo mã số, vì mã in không thống nhất (BCTC quý FPT đánh doanh thu tài chính là mã 22).
   - Hỗ trợ 3 mẫu: doanh nghiệp B02-DN, ngân hàng B02/TCTD, chứng khoán B02-CTCK.
   - Cột số chia theo mép phải. Nhận được cột số thứ tự đầu dòng, các cột số bị OCR gộp ("55.158.902.298.90135.910.519.111.209"), tên dòng xuống hàng, bảng kéo dài 2–3 trang, đơn vị đồng / triệu đồng.
4. **Kiểm tra.**
   - Các đẳng thức kế toán, ví dụ LN gộp = DT thuần − giá vốn, LNST = LNTT − thuế. Chấp nhận cả quy ước ngân hàng ghi chi phí trong ngoặc.
   - **Đối chiếu từng chỉ tiêu với dữ liệu VCI cùng kỳ.** Báo cáo bán niên so với Q1 + Q2; BCTC công ty mẹ không đối chiếu vì VCI là số hợp nhất.
   - Chênh lệch khi PDF tự cân đối được ghi là "chênh lệch giữa hai nguồn"; khi đẳng thức sai thì ghi "có thể do OCR".

Kết quả kiểm chứng:

| BCTC | Kiểm toán | Đọc được | Kiểm tra số học | Khớp VCI |
|---|---|---|---|---|
| FPT 2025 hợp nhất (scan) | PwC, chấp nhận toàn phần, có đoạn nhấn mạnh về hợp nhất FPT Telecom | 23/23 chỉ tiêu | 6/6 | 23/23 |
| FPT Q2/2026 (mã số in khác chuẩn) | Không kiểm toán | 23/23 | 6/6 | 21/23, lệch 1,1 tỷ giữa giá vốn và chi phí tài chính so với VCI (PDF tự cân đối) |
| VCB 2025 (ngân hàng, triệu đồng, 2 trang) | EY, chấp nhận toàn phần | 24 chỉ tiêu | 4/4 | tất cả khớp |

Mỗi tài liệu mất 1–4 phút. Kết quả OCR lưu ở `data/documents/_ocr_cache`, nên bóc tách lại không phải OCR lại.

```powershell
.\venv\Scripts\python -m app.cli documents                # cập nhật danh mục (~3 phút / 32 mã)
.\venv\Scripts\python -m app.cli mine-docs --tickers FPT  # BCTC năm + BCTC quý + BCTN mới nhất
```

API:
- `GET /api/v1/stocks/{mã}/documents`
- `POST /api/v1/stocks/{mã}/documents/{id}/mine` (chạy nền, mỗi lúc một tài liệu)

Lịch chạy: danh mục 09:00 thứ 7. Bóc tách tài liệu mới (10:00 thứ 7) mặc định tắt, bật bằng `DOCUMENT_MINING_SCHEDULED=true` trong `.env`.

> Số liệu BCTC dạng bảng (doanh thu, LNST, biên lợi nhuận theo năm/quý) có sẵn ở tab **Tổng quan → Kết quả kinh doanh**, lấy từ VCI. Tab Tài liệu đọc thẳng file PDF gốc để kiểm chứng số đó và lấy thông tin VCI không có, như ý kiến kiểm toán.

</details>

<details>
<summary><b>📄 Xuất báo cáo PDF</b></summary>
<br>

Nút **Xuất báo cáo PDF** trên trang `/stocks/{mã}`. Người dùng chọn:

- **Mục cần đưa vào**: tóm tắt & khuyến nghị, kỹ thuật, cơ bản & định giá, AI Insights, kiểm chứng BCTC.
- **Khung biểu đồ giá**: 6 tháng / 1 năm / 2 năm.

Luồng bất đồng bộ:

```text
POST /api/v1/reports/generate {ticker, sections, price_period}
  -> report_tasks: PENDING, trả 202 + task_id ngay
  -> BackgroundTasks.generate_report(task_id):
       PROCESSING -> gom dữ liệu -> vẽ biểu đồ SVG (matplotlib) -> Jinja2 templates/report_template.html
       -> WeasyPrint -> static/reports/<MÃ>_<ngày>_<id>.pdf -> COMPLETED (hoặc FAILED kèm lỗi)
GET  /api/v1/reports/tasks/{task_id}   -> trạng thái; COMPLETED thì kèm download_url (/static/reports/...)
```

- **Frontend** dùng TanStack Query hỏi trạng thái **mỗi 2 giây**. Xong thì mở PDF ở tab mới.
  - Tab được mở ngay khi bấm nút, nên trình duyệt không chặn popup.
  - Nếu tab bị chặn vẫn có link "Mở PDF".
- **Nội dung báo cáo** (A4, khoảng 5 trang, số trang và header ở mỗi trang):
  - **Khuyến nghị**: MUA / NẮM GIỮ / BÁN kèm điểm, vùng giá tham chiếu và 8 chỉ số chính.
  - **Kỹ thuật**: biểu đồ giá + MA + khối lượng, các chỉ báo.
  - **Cơ bản**: bảng tài chính theo năm và 4 quý, Piotroski, dải định giá.
  - **AI**: cảm xúc tin tức, tin nổi bật, báo cáo thường niên.
  - **Kiểm chứng BCTC**: ý kiến kiểm toán, đối chiếu với VCI.
  - Phần cuối là miễn trừ trách nhiệm.
- **Biểu đồ vẽ sẵn dạng SVG** vì PDF không chạy được JavaScript của biểu đồ web.
  - Dùng cùng bảng màu đã kiểm định.
  - Chú giải đặt ngoài vùng dữ liệu.
  - Biểu đồ P/E ngắt nét ở khoảng thiếu dữ liệu thay vì nối thẳng.
- **WeasyPrint cần thư viện Pango**.
  - Image Docker đã cài sẵn, kèm font Noto Sans đủ dấu tiếng Việt.
  - Chạy backend trực tiếp trên Windows thì task báo FAILED với hướng dẫn cài GTK runtime.

**Khuyến nghị** = 60% cơ bản + 40% kỹ thuật: từ 65 điểm là MUA, từ 40 điểm trở xuống là BÁN, còn lại NẮM GIỮ. Độ tin cậy CAO khi cơ bản và kỹ thuật cùng chiều. Dashboard kèm cờ rủi ro (thanh khoản < 1 tỷ/phiên, biến động > 50%/năm, đang lỗ, Nợ/VCSH > 2,5…) và cảnh báo chất lượng dữ liệu.

</details>

<details>
<summary><b>🌐 Cập nhật bản demo online</b></summary>
<br>

Khi backend đang chạy: `python demo/build_demo.py --work <thư mục tạm>`, rồi đẩy nội dung `<thư mục tạm>/out` lên nhánh `gh-pages`.

</details>

---

<div align="center"><sub>Khuyến nghị được tạo tự động từ mô hình định lượng, chỉ mang tính tham khảo, không phải lời khuyên đầu tư.</sub></div>
