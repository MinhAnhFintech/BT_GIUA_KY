# GIAI ĐOẠN 5: TÍCH HỢP AI & DOCUMENT MINING (NÂNG CAO)

Đưa yếu tố "thông minh" vào hệ thống: Phân tích cảm xúc tin tức thị trường và ứng dụng AI để "đọc" báo cáo thường niên thay con người.

## 1. Công nghệ sử dụng
- **NLP / AI:** `transformers` (Hugging Face), `PhoBERT` (dành cho tiếng Việt).
- **PDF Mining:** Thư viện `vn-annual-report-miner` (OCR, PyMuPDF).
- **Database:** PostgreSQL (Cột JSONB).

## 2. Các công việc cần làm

**Bước 5.1. Module Phân tích cảm xúc tin tức (Sentiment)**
- Bổ sung luồng ETL: Cào tin tức (tiêu đề, tóm tắt) từ CafeF/TCBS định kỳ.
- Trong `services/ai_service.py`, khởi tạo pipeline Hugging Face (text-classification).
- Chạy các tin tức vừa cào qua model để đánh giá `POSITIVE`, `NEGATIVE`, `NEUTRAL`. Lưu điểm (Score) vào bảng `stock_news`.

**Bước 5.2. Module Bóc tách PDF Báo cáo thường niên**
- Viết 1 script độc lập tích hợp mã nguồn của `vn-annual-report-miner`.
- Setup để tải 1-2 báo cáo PDF mẫu (VD: FPT 2023).
- Chạy script trích xuất: Tầm nhìn, Rủi ro, Kế hoạch doanh thu.
- Lưu cấu trúc JSON kết quả vào cột `extracted_data` của bảng `annual_reports`.

**Bước 5.3. API & Giao diện**
- Tạo API `GET /api/v1/stocks/{ticker}/insights` trả về tin tức nổi bật và text từ PDF.
- Bổ sung 1 Tab "AI Insights" trên giao diện Frontend (Next.js) để hiển thị thông tin này (Dùng Word Cloud hoặc List hiển thị).

## 3. Mục tiêu hoàn thành
- Hệ thống có khả năng đánh giá tin tức xấu/tốt tự động.
- Trích xuất và hiển thị được chữ từ file PDF tĩnh lên màn hình web mà không cần người dùng tự đọc.