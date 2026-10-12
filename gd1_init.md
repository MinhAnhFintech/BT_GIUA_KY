# GIAI ĐOẠN 1: KHỞI TẠO DỰ ÁN & KIẾN TRÚC DATABASE (NỀN TẢNG)

Giai đoạn này tập trung vào việc thiết lập môi trường, tạo cấu trúc thư mục chuẩn cho cả Frontend và Backend, đồng thời thiết kế Database theo mô hình Repository Pattern.

## 1. Công nghệ sử dụng (Tech Stack)
- **Database:** PostgreSQL.
- **Backend:** FastAPI, SQLAlchemy (ORM), Pydantic (Schema validation), Alembic (Migration).
- **Frontend:** Next.js (App Router), Tailwind CSS, shadcn/ui.

## 2. Cấu trúc thư mục Backend (Repository Pattern)
Đây là cấu trúc bắt buộc để tách biệt logic truy cập dữ liệu (Repository) và logic nghiệp vụ (Service):

```text
backend/
├── app/
│   ├── api/             # Nơi chứa các Router (Endpoints)
│   ├── core/            # Config, Security, Database connection
│   ├── models/          # SQLAlchemy Models (Định nghĩa bảng DB)
│   ├── schemas/         # Pydantic Models (Validate Request/Response)
│   ├── repositories/    # Các class giao tiếp trực tiếp với DB (CRUD)
│   ├── services/        # Xử lý logic nghiệp vụ (gọi qua repository)
│   └── main.py          # Entry point của FastAPI
├── requirements.txt
└── alembic/             # Thư mục quản lý migration
```

## 3. Các công việc cần làm
1. **Cài đặt PostgreSQL:** Tạo database tên `stock_analysis_db`.
2. **Khởi tạo Backend:**
   - Tạo môi trường ảo (`python -m venv venv`) và cài đặt: `fastapi uvicorn sqlalchemy psycopg2-binary pydantic`.
   - Cấu hình file `core/database.py` để kết nối Postgres.
3. **Định nghĩa Database Models (SQLAlchemy):**
   - Viết các class trong thư mục `models/` cho 6 bảng: `Stock`, `StockPrice`, `FinancialRatio`, `StockNews`, `AnnualReport`, `ReportTask`.
4. **Khởi tạo Frontend:**
   - Chạy lệnh: `npx create-next-app@latest frontend` (Chọn App Router, Tailwind, TypeScript).
   - Khởi tạo shadcn/ui: `npx shadcn-ui@latest init`.
   - Cài đặt TanStack Query: `npm i @tanstack/react-query`.

## 4. Mục tiêu hoàn thành
- Chạy được server Backend FastAPI (`http://localhost:8000/docs`).
- Chạy được server Frontend Next.js (`http://localhost:3000`).
- Các bảng được tạo thành công trong PostgreSQL (qua Alembic hoặc `Base.metadata.create_all`).