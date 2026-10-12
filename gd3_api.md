# GIAI ĐOẠN 3: CORE API & ĐỘNG CƠ PHÂN TÍCH (LOGIC NGHIỆP VỤ)

Ở giai đoạn này, dữ liệu thô từ Database sẽ được tính toán thành các chỉ báo kỹ thuật (TA) và điểm số (FA), sau đó mở API qua giao thức chuẩn RESTful.

## 1. Công nghệ sử dụng
- **Thư viện tính toán:** `pandas`, `pandas-ta` (hoặc `ta-lib`), `numpy`.
- **Kiến trúc:** Controller/Router -> Service -> Repository.

## 2. Các công việc cần làm

**Bước 3.1. Xây dựng Analysis Engine (Trong thư mục `services/`)**
- `TechnicalService`: Viết hàm nhận vào Pandas DataFrame giá, dùng `pandas-ta` tính ra RSI (14 ngày), MACD, MA(20, 50, 200) và trả về trạng thái Uptrend/Downtrend.
- `FundamentalService`: Viết hàm tính điểm Piotroski F-Score (0-9 điểm) dựa trên các fields trong DB. Tổng hợp ra khuyến nghị cơ bản.

**Bước 3.2. Viết Repositories**
- `StockRepository`: Thêm hàm `search_by_ticker(keyword)`.
- `PriceRepository`: Thêm hàm `get_historical_prices(ticker, limit)`.

**Bước 3.3. Định nghĩa Schemas (Pydantic)**
- Tạo các Response Models chuẩn: `StandardResponse`, `DashboardResponse`, `ChartDataResponse` (để FE có kiểu dữ liệu - TypeScript).

**Bước 3.4. Xây dựng các Router Endpoints (Thư mục `api/`)**
1. `GET /api/v1/stocks/search?q={keyword}`: API gọi `search_by_ticker`.
2. `GET /api/v1/stocks/{ticker}/history`: Trả JSON array mảng giá phục vụ vẽ biểu đồ.
3. `GET /api/v1/stocks/{ticker}/dashboard`: Gộp kết quả của `TechnicalService` và `FundamentalService`.

## 3. Mục tiêu hoàn thành
- Dùng Postman hoặc Swagger UI (`/docs`) test các API. 
- API `/dashboard` trả về kết quả dưới 200ms với đầy đủ khuyến nghị "MUA", "BÁN".