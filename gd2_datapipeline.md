# GIAI ĐOẠN 2: XÂY DỰNG DATA PIPELINE & ETL (THU THẬP DỮ LIỆU)

Mục tiêu là tự động hóa việc lấy dữ liệu từ `vnstock` và lưu vào Database thông qua các lớp Repository, không để Backend phải gọi API bên thứ 3 liên tục.

## 1. Công nghệ sử dụng
- **Thư viện Data:** `vnstock` (hoặc `vnstock3`), `pandas`.
- **Lập lịch (Cronjob):** `APScheduler`.

## 2. Các công việc cần làm

**Bước 2.1. Cài đặt Repositories & Services**
- Tạo `StockRepository` (`repositories/stock_repo.py`): Chứa hàm `bulk_insert_prices`, `upsert_financials`.
- Tạo `DataSyncService` (`services/sync_service.py`): Chứa logic gọi thư viện `vnstock`, dùng pandas làm sạch dữ liệu (Transform) rồi gọi Repository để lưu (Load).

**Bước 2.2. Viết các luồng ETL (Extract - Transform - Load)**
1. **Sync Danh sách mã:** Lấy danh sách toàn bộ các mã CP trên HOSE/HNX lưu vào bảng `stocks`.
2. **Sync Giá (OHLCV):** Kéo lịch sử giá từ 2 năm trước đến hiện tại của rổ VN30. 
3. **Sync Chỉ số (FA):** Kéo P/E, P/B, ROE, nợ/vốn chủ sở hữu các quý gần nhất.

**Bước 2.3. Tích hợp APScheduler vào FastAPI**
- Trong thư mục `core/`, tạo `scheduler.py`.
- Lập lịch chạy nền (Background process) ngay khi FastAPI khởi động:
  - 15:30 chiều mỗi ngày: Chạy hàm sync giá đóng cửa.
  - Sáng thứ 7 hàng tuần: Chạy hàm sync BCTC và chỉ số tài chính.

## 3. Mục tiêu hoàn thành
- Database không còn trống.
- Bảng `stock_prices` có đủ dữ liệu giá nến hàng ngày.
- Bảng `financial_ratios` có đủ các chỉ số định giá.
- Hệ thống lập lịch in log chạy tự động đúng giờ.