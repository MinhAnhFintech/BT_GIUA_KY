# GIAI ĐOẠN 6: XUẤT PDF TỰ ĐỘNG & TRIỂN KHAI (HOÀN THIỆN)

Phần khó nhất về mặt luồng xử lý (Luồng bất đồng bộ - Async). Hoàn thiện tính năng xuất báo cáo và đóng gói dự án bằng Docker.

## 1. Công nghệ sử dụng
- **Template & Render:** `Jinja2` (HTML Templating), `WeasyPrint` (Convert HTML to PDF).
- **Async Logic:** `FastAPI BackgroundTasks`.
- **Deployment:** `Docker`, `Docker Compose`.

## 2. Các công việc cần làm

**Bước 2.1. Động cơ tạo PDF (Report Generator)**
- Tạo file HTML template (`templates/report_template.html`) định dạng trang in A4, nhúng CSS có sẵn.
- Viết `services/report_service.py`: Gom toàn bộ Data (Giá, Biểu đồ, TA, FA, AI text) -> Đổ vào Jinja2 -> Render ra chuỗi HTML.
- Dùng `WeasyPrint` biến HTML này thành file PDF, lưu vào thư mục `/static/reports/`.

**Bước 2.2. Xử lý Bất đồng bộ (Async API)**
- Code API `POST /api/v1/reports/generate`: Lưu `task_id` vào DB với status `PENDING`, gọi `BackgroundTasks.add_task(generate_report, task_id)`. Trả về 202 Accepted.
- Code API `GET /api/v1/reports/tasks/{task_id}`: Lấy status. Nếu `COMPLETED`, trả về URL file PDF.

**Bước 2.3. Cập nhật Frontend**
- Thêm nút "Xuất báo cáo PDF" trên Dashboard.
- Viết logic TanStack Query polling (gọi API check status liên tục mỗi 2 giây). Khi nhận kết quả thì mở tab mới tải PDF.

**Bước 2.4. Đóng gói Docker (Dockerization)**
- Viết `Dockerfile` cho thư mục Frontend.
- Viết `Dockerfile` cho thư mục Backend.
- Viết `docker-compose.yml` định nghĩa 3 services: `db` (Postgres), `backend`, `frontend`.

## 3. Mục tiêu hoàn thành
- Tự động sinh file PDF đẹp, chuyên nghiệp có chứa dữ liệu thực.
- Gõ lệnh `docker-compose up -d`, toàn bộ hệ thống (Web + API + Database) khởi chạy đồng bộ. Dự án sẵn sàng nộp bài.