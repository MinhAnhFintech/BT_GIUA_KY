# GIAI ĐOẠN 4: FRONTEND UI & TRỰC QUAN HÓA (GIAO DIỆN)

Ghép nối dữ liệu từ Backend lên giao diện người dùng. Áp dụng TanStack Query để quản lý state bất đồng bộ, giúp tự động cache và tránh gọi API thừa.

## 1. Công nghệ sử dụng
- **Framework:** Next.js (App Router).
- **UI Components:** shadcn/ui (Cards, Input, Buttons, Skeleton loading).
- **Data Fetching:** `@tanstack/react-query`, `axios`.
- **Charting:** `lightweight-charts` (TradingView), `recharts`.

## 2. Các công việc cần làm

**Bước 4.1. Setup Layout & Components**
- Cấu hình Next.js Layout với Sidebar (Watchlist) và Topbar (Thanh tìm kiếm).
- Tạo component `SearchBar.tsx`: Có chức năng *Debounce* (gõ xong 500ms mới gọi API `/search`) và Auto-complete dropdown.

**Bước 4.2. Quản lý Data với TanStack Query**
- Viết file `hooks/useStockData.ts` gom các logic gọi API lại.
- Dùng `useQuery` để fetch thông tin Dashboard, cấu hình `staleTime: 60000` (cache trong 1 phút).

**Bước 4.3. Vẽ biểu đồ (Data Visualization)**
- Xây dựng component `CandlestickChart.tsx`: Nhúng thư viện `lightweight-charts`, truyền dữ liệu từ API `/history` vào.
- Thiết kế component `DashboardCards.tsx`: Hiển thị lưới các thông số (Giá hiện tại, P/E, ROE, Điểm Piotroski). Dùng shadcn/ui Card.
- Thêm hiệu ứng Skeleton Loading (bằng shadcn/ui) trong lúc chờ TanStack Query fetch data.

## 3. Mục tiêu hoàn thành
- Giao diện web hoàn chỉnh, hiện đại (có thể chuyển đổi Dark/Light mode nhờ Tailwind).
- Gõ tên cổ phiếu (VD: FPT) -> Biểu đồ nến và điểm số load mượt mà không giật lag.