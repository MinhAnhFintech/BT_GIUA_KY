# VN30 Investment Opportunity Analyzer

> **Công cụ hỗ trợ phân tích, không phải khuyến nghị đầu tư.** Điểm không đại diện cho xác
> suất tăng giá hoặc tỷ suất lợi nhuận dự kiến. Xem mục 10.

Mục lục:
1. [Giới thiệu, mục tiêu, phạm vi](#1-giới-thiệu-mục-tiêu-phạm-vi)
2. [Kiến trúc và luồng dữ liệu](#2-kiến-trúc-và-luồng-dữ-liệu)
3. [Công thức điểm và bộ chỉ tiêu](#3-công-thức-điểm-thang-0100-dữ-liệu-thiếu-bộ-chỉ-tiêu-theo-ngành)
4. [Hướng dẫn cho người không biết code](#4-hướng-dẫn-cho-người-không-biết-code-windows)
5. [Hướng dẫn cho lập trình viên](#5-hướng-dẫn-cho-lập-trình-viên)
6. [Chế độ demo / offline](#6-chế-độ-demo--offline)
7. [Nguồn dữ liệu, giới hạn, điều khoản](#7-nguồn-dữ-liệu-giới-hạn-điều-khoản-sử-dụng)
8. [Giới hạn đã biết của hệ thống và backtest](#8-giới-hạn-đã-biết-của-hệ-thống-và-backtest)
9. [Xử lý sự cố (FAQ)](#9-xử-lý-sự-cố-faq)
10. [Tuyên bố miễn trừ trách nhiệm](#10-tuyên-bố-miễn-trừ-trách-nhiệm)

---

## 1. Giới thiệu, mục tiêu, phạm vi

Ứng dụng chạy trên máy cá nhân (Windows), phục vụ một người dùng:

- **Phạm vi:** cổ phiếu trong rổ VN30. Bạn chọn 1–30 mã, mặc định cả 30 mã.
- **Dữ liệu thật:** giá ngày, báo cáo tài chính quý/năm, tin doanh nghiệp, lấy qua thư viện
  `vnstock` (nguồn VCI). Rổ VN30 được quan sát theo đúng ngày.
- **Chấm điểm:** `S = 0,45·FA + 0,35·TA + 0,20·NEWS` trên thang 0–100. Mỗi điểm có giải thích
  đến từng chỉ tiêu, kèm nguồn, kỳ báo cáo và độ mới của dữ liệu.
- **Xếp hạng:** bảng chính (đủ dữ liệu) và bảng phụ (thiếu dữ liệu, kèm lý do). Kết quả
  diễn đạt theo phân vị.
- **Báo cáo PDF tiếng Việt:** PDF tổng hợp, PDF từng mã, PDF backtest.
- **Tài liệu doanh nghiệp:** báo cáo thường niên từ chỉ mục Zenodo (CC BY 4.0) và tệp bạn tự
  tải lên. Có tìm kiếm toàn văn và tóm tắt trích câu kèm số trang.
- **Backtest walk-forward point-in-time** có chi phí giao dịch, IC, phân vị, so sánh
  benchmark và chạy cả hai chế độ chặn biên.

**Hệ thống KHÔNG làm:**
- không đưa khuyến nghị Mua/Bán, không dự báo giá, không quản lý tiền thật hay đặt lệnh;
- không bịa số: thiếu dữ liệu thì ghi trạng thái, không điền 0 và không chia lại trọng số;
- không dùng dữ liệu tương lai (look-ahead), không suy rổ VN30 quá khứ từ rổ hiện tại;
- không backtest thành phần NEWS (chưa có kho tin lịch sử có thời điểm tin cậy);
- không phân phối lại dữ liệu VCI hay PDF tài liệu (chỉ lưu trên máy bạn);
- không sinh văn bản tóm tắt bằng mô hình ngôn ngữ, chỉ trích nguyên văn.

## 2. Kiến trúc và luồng dữ liệu

```
              vnstock/VCI (giá, BCTC, tỷ số, tin, rổ VN30)      Zenodo (chỉ mục BCTN, CC BY 4.0)
                          │ giới hạn 50 request/phút, timeout 90 s           │ HTTP Range, SHA-256
                          ▼                                                   ▼
 data/updater.py ── kiểm tra kỳ BCTC mới (hash) ── chỉ tải phần đổi    documents/ (FTS5, OCR tùy chọn)
                          │  validator + quality (data_quality_issues)        │
                          ▼                                                   ▼
             SQLite WAL  data/vn30.sqlite3  (mọi bản ghi: source, fetched_at, available_at, hash)
                          │  đọc point-in-time: chỉ bản ghi đã biết tại mốc cắt
                          ▼
 analysis/ ── TA (ta.py) · FA theo ngành (fa.py) · NEWS (news.py) ── scoring.py ── service.py
                          │  config/*.yaml có version + config_hash, lưu theo từng lần chạy
                          ▼
 api/ FastAPI (127.0.0.1) ── job nền có tiến độ/hủy ── reports/ (PDF ReportLab + matplotlib)
                          │                          └─ backtest/ (walk-forward, simulate)
                          ▼
 frontend/ React + TypeScript + Vite (7 trang tiếng Việt, thư viện đóng gói cục bộ)
```

```
config/        universe, scoring, sector_metrics, data_requirements, sources, backtest,
               documents (.yaml, có version)
backend/app/   data/ analysis/ api/ reports/ backtest/ documents/ jobs/ db/ core/
backend/tests/ pytest (dữ liệu SYNTHETIC/TEST_ONLY, không gọi mạng)
frontend/      src/ (trang, component), e2e/ (Playwright), tools/ (kiểm tra hợp đồng API, văn bản)
scripts/       CLI: vn30, refresh, rank, backtest, documents, mutation_pit, …
data/          DB, snapshot, tài liệu PDF, kết quả rà soát (gitignore)
reports_out/   PDF đã xuất (gitignore)
docs/          METHODOLOGY (ở thư mục gốc), DOCUMENTS, VERIFY, ISSUES_LOG, CHANGELOG_SCORING…
```

## 3. Công thức điểm, thang 0–100, dữ liệu thiếu, bộ chỉ tiêu theo ngành

**Công thức:**
- `S = 0,45 × FA + 0,35 × TA + 0,20 × NEWS`. Trọng số nằm trong `config/scoring.yaml` và bị
  khóa: đổi trọng số thì cấu hình bị từ chối.
- Mỗi chỉ tiêu quy đổi tuyến tính có chặn: `100·clip((x − dưới)/(trên − dưới), 0, 1)`, đảo
  chiều nếu "càng thấp càng tốt".

**Ý nghĩa thang 0–100:**
- Điểm cao nghĩa là đáp ứng tốt các tiêu chí cấu hình. Đây **không** phải xác suất tăng giá
  hay lợi suất kỳ vọng.
- Mức đánh giá là phân vị của S thực tế trong bảng chính, ví dụ "Nhóm 20% điểm cao nhất".

**Dữ liệu thiếu:**
- Chỉ tiêu hoặc thành phần thiếu ghi N/A kèm lý do. Mã chuyển xuống bảng phụ với trạng thái
  `PARTIAL_ANALYSIS` hoặc `INSUFFICIENT_DATA`.
- **Không** coi thiếu là 0, **không** chia lại trọng số.
- Phân biệt `NO_NEWS` (đã kiểm tra, không có tin → 50 điểm) với lỗi nguồn tin (thiếu dữ liệu).
- Điều kiện vào bảng chính: ≥ 250 phiên giá, ≥ 4 quý BCTC đã công bố, BCTC không quá cũ, đủ
  chỉ tiêu FA của ngành, NEWS hợp lệ hoặc `NO_NEWS`.

**Các thành phần:**
- **TA:** giá/MA200, MA20/MA50, histogram MACD/giá, RSI14 (đọc theo **động lượng**), khối lượng
  20/60 phiên, ATR14/giá.
- **NEWS:**
  - phân loại sự kiện theo từ khóa, sau khi chuẩn hóa viết tắt (TGĐ, HĐQT, BKS…);
  - độ mới bán rã 14 ngày, khử trùng tiêu đề.

**FA theo ngành (`config/sector_metrics.yaml`):**

| Bộ chỉ tiêu | Mã | Chỉ tiêu |
|---|---|---|
| Ngân hàng | ACB, BID, CTG, HDB, LPB, MBB, SHB, SSB, STB, TCB, VCB, VIB, VPB | ROE, ROA, NIM, nợ xấu, bao phủ nợ xấu, CASA, CIR (tự tính TTM), tăng trưởng tín dụng, P/B; phân vị trong ngành |
| Chứng khoán | SSI, TCX | doanh thu môi giới, lãi FVTPL, dư nợ margin/vốn chủ, ROE, P/B |
| Công nghệ / tiêu dùng | FPT, MCH, MSN, SAB, VNM | tăng trưởng EPS, biên ròng, ROE, P/E so lịch sử 3–5 năm |
| Bán lẻ | MWG | tăng trưởng DT/LN, biên gộp, vòng quay tồn kho, chu kỳ tiền, P/E |
| Thép | HPG | biên gộp, nợ ròng/EBITDA, tồn kho, EV/EBITDA, P/B |
| Bất động sản, dầu khí, chung | VHM, VIC, VPL, VRE, BSR, GAS, GVR, VJC | bộ chung (DT, LN, ROE, biên…), gắn cờ độ tin cậy thấp |

- Nhóm dưới 5 mã: điểm FA = 50% ngưỡng tuyệt đối + 50% so với lịch sử 12–20 quý của chính mã.
- Biên lợi nhuận biến động (≥ 2/3 thước đo CV/Std/MAD) đang ở đỉnh thì một số chỉ tiêu bị chặn
  ở 50. Quy tắc này **chưa kiểm chứng bằng backtest thật**; UI và PDF luôn hiện điểm trước và
  sau khi chặn.

Chi tiết công thức, ngưỡng, lý do: [METHODOLOGY.md](METHODOLOGY.md). Lịch sử phiên bản:
[docs/CHANGELOG_SCORING.md](docs/CHANGELOG_SCORING.md).

## 4. Hướng dẫn cho người KHÔNG biết code (Windows)

### 4.1 Cài đặt (làm một lần)

1. **Cài Python 3.11 trở lên** tại <https://www.python.org/downloads/windows/>.
   - Ở màn hình đầu tiên, **tích ô "Add python.exe to PATH"** rồi bấm *Install Now*.
   - Lỗi hay gặp: quên tích ô này. Khi đó `CAI_DAT.cmd` báo "Can cai Python…". Hãy chạy lại
     bộ cài Python → *Modify* → tích *Add to environment variables*.
2. **Cài Node.js bản LTS (20 trở lên)** tại <https://nodejs.org>, để mặc định. Node chỉ cần để
   dựng giao diện ở lần đầu.
3. **Tải dự án:**
   - trên GitHub bấm *Code → Download ZIP*;
   - nhấp phải → *Extract All*;
   - mở thư mục `vn30-investment-system`.
4. **Nhấp đúp `CAI_DAT.cmd`.** Cửa sổ đen tự làm các bước sau:
   - tạo môi trường `%USERPROFILE%\.venv`;
   - cài thư viện, dựng giao diện;
   - chạy kiểm thử offline.

   Lần đầu mất khoảng 6 phút (đo 348 giây với cache pip/npm rỗng, 12/10/2026). Chờ đến khi thấy dòng
   *"Hoan tat kiem thu offline"*, rồi nhấn phím bất kỳ.
5. **(Không bắt buộc) Khóa API vnstock:**
   - lấy khóa tại <https://vnstocks.com/account#api-key>;
   - mở file `.env` trong thư mục dự án bằng Notepad, sửa thành `VNSTOCK_API_KEY=khoa_cua_ban`,
     rồi lưu.
   - **Không gửi khóa qua chat/email/Git.** Không có khóa vẫn chạy được ở hạn mức Community.

### 4.2 Mở ứng dụng

1. **Nhấp đúp `CHAY_UNG_DUNG.cmd`.**
   - Trình duyệt tự mở <http://127.0.0.1:8000>.
   - **Giữ cửa sổ đen mở** trong suốt lúc dùng; đóng cửa sổ là tắt ứng dụng.
   - Dữ liệu, kết quả và PDF vẫn được giữ lại.
2. Thanh trên cùng có 7 trang: **Tổng quan · Xếp hạng · Chi tiết mã · Tài liệu · Backtest ·
   Xuất PDF · Cài đặt & nhật ký**.

### 4.3 Chọn mã, cập nhật dữ liệu, phân tích

1. **Tổng quan** → **Cập nhật dữ liệu & rổ**.
   - Thanh tiến độ đọc từ máy chủ (tải lại trang vẫn còn), có thời gian còn lại ước tính và
     nút **Hủy**.
   - 30 mã mất khoảng 4 phút; BCTC chỉ tải khi có kỳ mới.
   - Xong bước này, rổ VN30 hôm nay được cập nhật.
2. Cùng trang: chọn ngày phân tích và các mã (mặc định cả rổ) → **Chạy phân tích** → **Xem
   xếp hạng**.
   - Ngày không có căn cứ rổ VN30 sẽ bị từ chối kèm lý do. Đây là cố ý.
   - Phân tích trong giờ giao dịch dùng phiên trước đó, vì phiên hôm nay chưa đóng cửa.

### 4.4 Đọc kết quả

- **Xếp hạng:**
  - cột S, FA, TA, NEWS, độ đủ dữ liệu, trạng thái, điểm trước/sau chặn biên;
  - bảng phụ ghi lý do thiếu;
  - khung "Độ mới dữ liệu" cho biết phiên giá mới nhất so với ngày phân tích.
- **Chi tiết mã:**
  - biểu đồ nến + MA + khối lượng + RSI/MACD;
  - bảng FA theo ngành: bấm ⓘ để xem nguồn, công thức, kỳ báo cáo;
  - tin kèm điểm, cờ cảnh báo kèm chú giải.
- Điểm 60 **không** có nghĩa "60% khả năng tăng".

### 4.5 Xuất PDF

- **PDF tổng hợp:** trang **Xuất PDF** → **Tạo báo cáo tổng hợp (lần chạy mới nhất)**.
- **PDF từng mã:** mở mã ở **Xếp hạng** hoặc **Chi tiết mã** → **Tạo báo cáo PDF cho …**.
- Tải file ở bảng **Đã tạo** của trang Xuất PDF (cột *Tải về*).
- PDF có:
  - disclaimer, phiên bản cấu hình và hash;
  - độ mới dữ liệu, cờ cảnh báo kèm chú giải;
  - điểm trước/sau chặn.

### 4.6 Tra cứu tài liệu doanh nghiệp

1. Trang **Tài liệu** → **Cập nhật chỉ mục Zenodo** (một lần).
2. Trong bảng độ phủ, chọn năm → **Tải** (khoảng 1–2 phút mỗi báo cáo).
3. Gõ nội dung cần tìm (không cần dấu thanh) → kết quả có **số trang**, bấm để mở PDF đúng
   trang.
4. **Trích câu kèm trang** cho mỗi chủ đề: kết quả kinh doanh, cổ tức, kế hoạch, rủi ro, quản
   trị. Không có nội dung khớp thì hệ thống ghi "Không tìm thấy".
5. Có thể **tải lên** PDF của bạn (BCTC quý/năm…), kèm link nguồn.

### 4.7 Chạy backtest

1. Trang **Backtest** → *Dữ liệu kiểm tra*:
   - **Dữ liệu thật:** khi chưa có lịch sử rổ VN30 đã xác minh, kết quả là `UNAVAILABLE` kèm
     lý do. Đây là đúng, không phải lỗi.
   - **SYNTHETIC:** chọn quan hệ biết trước hoặc ngẫu nhiên → **Chạy backtest**. Đây chỉ là
     kiểm tra cơ chế.
2. Kết quả gồm:
   - IC Spearman, lợi suất theo nhóm phân vị;
   - CAGR, Sharpe, drawdown, turnover;
   - ablation FA / TA / FA+TA, hai chế độ chặn biên;
   - benchmark.
3. **Xuất PDF backtest** để lưu.

## 5. Hướng dẫn cho lập trình viên

```powershell
& "$env:USERPROFILE\.venv\Scripts\Activate.ps1"
python -m pip install -e '.[dev]' --extra-index-url https://vnstocks.com/api/simple
cd frontend; npm.cmd ci; npm.cmd run build; cd ..
python -m backend.app.api --port 8000      # chỉ nghe 127.0.0.1; OpenAPI ở /docs
cd frontend; npm.cmd run dev               # hot reload ở http://127.0.0.1:5173 (proxy /api)
docker compose up --build                  # Docker: http://127.0.0.1:8000
```

**Biến môi trường:**

| Biến | Ý nghĩa |
|---|---|
| `VNSTOCK_API_KEY` | khóa vnstock (trong `.env`, không commit) |
| `VN30_DB_PATH`, `VN30_DEMO_DB_PATH` | đường dẫn DB nghiên cứu / DB demo |
| `VN30_DATA_MODE` | `demo` để khởi động ở chế độ SYNTHETIC |
| `VN30_ALLOWED_HOSTS` | thêm tên Host được phép (Docker, tên máy), phân tách bằng dấu phẩy |
| `VN30_BIND_ALL` | nghe `0.0.0.0` (chỉ dùng trong container) |
| `VN30_PORT`, `VN30_NO_BROWSER`, `VN30_NO_PAUSE` | tùy chọn của `CHAY_UNG_DUNG.cmd` |
| `VN30_E2E_REAL_URL`, `VN30_PYTHON` | Playwright |

**Kiểm thử (mọi giai đoạn phải xanh):**

```powershell
python -m pytest -q                                   # offline, dữ liệu TEST_ONLY/SYNTHETIC
python -m ruff check backend scripts; python -m ruff format --check backend scripts
python -m scripts.export_openapi                      # hợp đồng API không trôi
cd frontend; npm.cmd run build; npm.cmd run e2e; cd .. # tsc + vite; Playwright (cần server 8000)
python -m scripts.mutation_pit                        # phá chốt chặn → test phải đỏ
```

`scripts/run_checks.ps1` (hoặc `KIEM_TRA.cmd`) chạy toàn bộ. Lệnh kiểm chứng độc lập:
[docs/VERIFY.md](docs/VERIFY.md).

**Mở rộng hệ thống:**
- **Thêm nguồn dữ liệu:**
  - viết class theo `PriceProvider` / `FundamentalsProvider` / `NewsProvider` /
    `UniverseProvider` trong `backend/app/data/contracts.py` (mẫu: `providers.py`, `demo.py`);
  - đặt tên nguồn trong `config/sources.yaml`, tăng `version`;
  - mọi bản ghi phải có `source`, `fetched_at`, `available_at`, hash.
- **Thêm ngành / chỉ tiêu:**
  - thêm bộ trong `sector_metrics.yaml` → `sets` (trọng số cộng bằng 1, `lower/upper/direction`,
    `formula`, `basis`);
  - gán ngành trong `sector_sets` và `universe.yaml`;
  - tăng `version`, thêm test, ghi `docs/CHANGELOG_SCORING.md`;
  - thêm nhãn tiếng Việt vào `frontend/src/lib/labels.ts`. Test sẽ đỏ nếu PDF và dashboard lệch
    nhãn.
- **Cập nhật rổ VN30:**
  - `python -m scripts.vn30 observe` ghi rổ hôm nay (OBSERVED_SNAPSHOT);
  - lịch sử: tạo `data/vn30_changes.csv` với các cột
    `period,effective_date,symbol_in,symbol_out,hose_notice_url,verified`;
  - chạy `python -m scripts.vn30 import`, xem bằng `python -m scripts.vn30 status`;
  - chỉ khoảng được xác minh liên tục mới thành VERIFIED_HISTORY.

**Tái tạo tài liệu số liệu suy ra từ VCI:** các file này nằm trong `.gitignore`, không commit;
mỗi máy tự sinh lại. `METHODOLOGY.md` chỉ giữ công thức, ngưỡng và lý do.

```powershell
python -m scripts.margin_review --snapshot data/snapshots/vn30-2026-10-09.zip --as-of 2026-10-10  # docs/MARGIN_REVIEW.md
python -m scripts.news_stats --snapshot data/snapshots/vn30-2026-10-09.zip --as-of 2026-10-10     # docs/NEWS_STATS.md
python -m scripts.golden_fa --as-of 2026-10-10                 # docs/GOLDEN_FA.md (mã thoát 1 nếu lệch)
python -m scripts.golden_ta --symbol FPT --as-of 2026-10-10    # docs/GOLDEN_TA.md
python scripts/ta_crosscheck.py --as-of 2026-10-10             # docs/TA_CROSSCHECK.md (cần TA-Lib)
python -m scripts.data_availability --as-of 2026-10-10         # DATA_AVAILABILITY(_VALUES).md
python -m scripts.rank --snapshot data/snapshots/vn30-2026-10-09.zip --as-of 2026-10-10
python -m scripts.refresh_profile [--full-check-hours 12]      # thời gian làm mới theo loại request
python -m scripts.documents coverage                           # bao nhiêu trong 30 mã có tài liệu
```

## 6. Chế độ demo / offline

- **Bật demo:** bấm **Bật chế độ demo (SYNTHETIC)** ở góc trên, hoặc đặt
  `VN30_DATA_MODE=demo`.
- **Dữ liệu demo:**
  - 30 mã giả (DMA, DMB…), giá/BCTC/tin giả lập;
  - DB riêng `data/demo.sqlite3`, hoàn toàn offline;
  - mọi trang hiện nhãn **DEMO SYNTHETIC**.
- Dùng để học thao tác và trình diễn; số liệu demo không phải thị trường. Bấm **Thoát demo**
  để quay về dữ liệu thật; DB thật không bị đụng tới.
- Demo **không tải Zenodo** (`DEMO_MODE_OFFLINE`); tải tài liệu lên vẫn dùng được.
- **Offline với dữ liệu thật:** giao diện, font và thư viện đều đóng gói cục bộ, không gọi CDN
  (đã kiểm bằng E2E). Xếp hạng, PDF, tài liệu đã lưu dùng được khi mất mạng; chỉ việc cập nhật
  dữ liệu cần mạng.

## 7. Nguồn dữ liệu, giới hạn, điều khoản sử dụng

| Dữ liệu | Nguồn | Ghi chú |
|---|---|---|
| Giá OHLCV ngày (giá điều chỉnh của nguồn) | vnstock → VCI | tải tăng dần; phiên chưa đóng cửa không được chấm |
| BCTC quý/năm, tỷ số | vnstock → VCI | kiểm tra 8 bảng bằng hash trước khi tải |
| Tin doanh nghiệp | vnstock → VCI | chỉ tiêu đề + thời điểm; nguồn không có link bài |
| Rổ VN30 | vnstock (theo ngày quan sát) + `vn30_changes.csv` do người dùng xác minh | không suy quá khứ |
| Báo cáo thường niên | Zenodo 10.5281/zenodo.20949551, **CC BY 4.0** | ghi nguồn; 30/30 mã có tài liệu |

**Giới hạn tốc độ:**
- tối đa 50 request/phút, dưới hạn mức Community 60/phút;
- làm mới 30 mã khoảng 224 giây; tùy chọn "lính canh" khoảng 122 giây (xem METHODOLOGY).

**Điều khoản:**
- chưa tìm thấy quyền phân phối lại dữ liệu VCI, nên dữ liệu, ảnh chụp và số liệu suy ra từ VCI
  **chỉ dùng nội bộ** và đã nằm trong `.gitignore`;
- tài liệu Zenodo được dùng theo CC BY 4.0, có ghi nguồn; PDF chỉ lưu trên máy;
- tài liệu bạn tải lên do bạn chịu trách nhiệm về quyền sử dụng.

## 8. Giới hạn đã biết của hệ thống và backtest

**Backtest trên dữ liệu thật hiện trả `UNAVAILABLE`.** Lý do:
- chưa có lịch sử rổ VN30 đã xác minh (`vn30_changes.csv`); hiện chỉ có vài ngày quan sát;
- chưa xác minh vintage và ngày công bố BCTC;
- chưa xác minh điều chỉnh giá theo corporate actions.

Kết luận: **chưa có bằng chứng điểm S có sức dự báo.**

**Kiểm tra trên SYNTHETIC:** chỉ chứng minh engine đúng. IC dương khi cài quan hệ, gần 0 khi
ngẫu nhiên, chi phí làm giảm lợi suất. Đây không phải bằng chứng hiệu quả.

**Các quy tắc chưa kiểm chứng bằng dữ liệu thật:**
- chặn biên lợi nhuận và ngưỡng của nó;
- cách đọc RSI theo động lượng.

**NEWS:**
- không được backtest;
- gần như không phân biệt được các mã, vì tin chủ yếu là công bố thông tin, rất ít từ khóa
  giọng điệu;
- giao dịch với bên liên quan chỉ nhận ra khi tiêu đề ghi rõ.

**BCTC:**
- ngày công bố là suy luận (quý +45 ngày, năm +90 ngày);
- revision không có vintage gốc;
- CIR chỉ đối chiếu tay 2/13 ngân hàng.

**Mô phỏng giao dịch:**
- lô 100, T+2 theo phiên, phí 0,15% mỗi chiều, thuế bán 0,1%, trượt giá 0,1%, tham gia 1%
  khối lượng phiên trước;
- đây là đơn giản hóa, không có sổ lệnh.

**Benchmark:** không có chuỗi chỉ số VN30 đã xác minh, nên dùng **danh mục đều trọng số tự
dựng** từ các mã đủ điều kiện (ghi rõ trong kết quả).

**Hệ thống:**
- SQLite và job nền trong một tiến trình, một máy, một người dùng;
- OCR cần cài Tesseract (`vie`), nếu thiếu thì trang scan ghi "chưa trích xuất".

## 9. Xử lý sự cố (FAQ)

| Hiện tượng | Cách xử lý |
|---|---|
| `CAI_DAT.cmd` báo "Can cai Python…" | Cài Python 3.11+ và tích *Add to PATH* (mục 4.1) |
| "Can Node.js/npm de build giao dien" | Cài Node.js LTS rồi chạy lại `CHAY_UNG_DUNG.cmd` |
| Trình duyệt "không kết nối được" | Cửa sổ `CHAY_UNG_DUNG.cmd` phải đang mở; mở lại <http://127.0.0.1:8000> |
| Trang trắng / giao diện cũ | `CHAY_UNG_DUNG.cmd build` để dựng lại giao diện |
| `400 INVALID_HOST` | Chỉ truy cập bằng `127.0.0.1`/`localhost`, hoặc khai báo `VN30_ALLOWED_HOSTS` |
| `WRITER_BUSY` khi cập nhật | Đang có tác vụ ghi khác: chờ xong hoặc bấm **Hủy** |
| Cập nhật báo một bước lỗi/timeout | Bấm lại; mỗi request tối đa 90 giây, mã khác không bị ảnh hưởng |
| `MEMBERSHIP_UNVERIFIED` khi phân tích ngày cũ | Bình thường: không có căn cứ rổ ngày đó. Cập nhật rổ hôm nay hoặc nhập `vn30_changes.csv` |
| Mã nằm ở bảng phụ | Đọc cột lý do (thiếu chỉ tiêu ngành, BCTC cũ, thiếu phiên giá…) |
| Giá mới nhất là phiên hôm trước | Phân tích trước 16:00 dùng phiên đã đóng cửa gần nhất (ghi trong "Độ mới dữ liệu") |
| Backtest `UNAVAILABLE` | Đúng với dữ liệu hiện có (mục 8); dùng SYNTHETIC để xem cơ chế |
| Tìm tài liệu không thấy | Thử gõ không dấu; trang scan cần OCR; tài liệu phải đã **Tải** về |
| `PDF_UNAVAILABLE` | Chạy lại `CAI_DAT.cmd` để cài đủ thư viện (matplotlib/reportlab) |

Khi báo lỗi, gửi kèm mã lỗi, job id, phiên bản cấu hình (trang Cài đặt) và các bước tái hiện.
**Không** gửi khóa API hay dữ liệu VCI.

## 10. Tuyên bố miễn trừ trách nhiệm

- **Mục đích:** hệ thống được xây cho mục đích học tập và nghiên cứu. Đây **là công cụ hỗ trợ
  phân tích, không phải khuyến nghị đầu tư**, không phải lời mời mua hay bán chứng khoán.
- **Ý nghĩa điểm:**
  - điểm và mức phân vị thể hiện mức đáp ứng các tiêu chí cấu hình;
  - **không đại diện cho xác suất tăng giá hoặc tỷ suất lợi nhuận dự kiến**;
  - kết quả quá khứ, kể cả backtest, không bảo đảm kết quả tương lai.
- **Dữ liệu:** dữ liệu lấy từ nguồn bên thứ ba có thể sai, trễ hoặc bị điều chỉnh. Hệ thống ghi
  nguồn và thời điểm của mọi số liệu để bạn tự kiểm tra.
- **Trách nhiệm:** người dùng tự chịu trách nhiệm về mọi quyết định đầu tư.
