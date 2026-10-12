# Giao diện nghiên cứu VN30 (giai đoạn 4)

React 18 + TypeScript + Vite. Không framework CSS, không CDN: font (Be Vietnam Pro) và
thư viện được đóng gói cục bộ, chạy offline. Bản build (`dist/`) do chính tiến trình
FastAPI phục vụ ở <http://127.0.0.1:8000> (một lệnh: `CHAY_UNG_DUNG.cmd`).

## 7 trang

| Đường dẫn | Trang | Nội dung chính |
|---|---|---|
| `/` | Tổng quan | Chọn 1–30 mã, cập nhật dữ liệu/rổ đúng ngày, phân tích, tiến độ/ước lượng/hủy |
| `/rankings` | Xếp hạng theo điểm tiêu chí | Bảng chính/phụ, trước/sau chặn, nguồn từng điểm, lọc/sắp xếp, độ mới dữ liệu |
| `/stocks` và `/stocks/{mã}` | Chi tiết mã | Chọn từ lần chạy thật, nến/MA/khối lượng/RSI/MACD, FA theo ngành, tin có điểm, cờ và nguồn |
| `/documents` | Tài liệu doanh nghiệp | Form tra cứu; hiển thị đúng `501 NOT_IMPLEMENTED` đến Giai đoạn 5 |
| `/backtest` | Backtest | Khung thao tác theo cấu hình; chưa có kết quả đã kiểm chứng ở Giai đoạn 7 |
| `/reports` | Xuất PDF | Tác vụ tạo PDF bất đồng bộ, liệt kê và tải báo cáo nội bộ |
| `/settings` | Cài đặt & nhật ký | Cấu hình chỉ đọc, phiên bản/hash, nhật ký và quality |

Giữ `/vn30`, `/runs`, `/data` và URL cũ `/?run=...` để liên kết đã lưu vẫn mở được.
Lịch sử/độ nhạy nằm ở `/runs`, mở từ Cài đặt & nhật ký. Liên kết từ bảng xếp hạng
luôn mang `run` để chi tiết không vô tình chuyển sang lần chạy mới hơn.

## Nguyên tắc

- **Không số liệu hard-code hay giả lập**: mọi số đến từ API; trọng số và quy tắc lấy từ
  `/api/config`. Thiếu dữ liệu hiện "—", không bao giờ là 0.
- **Kiểu dữ liệu sinh từ OpenAPI**: `openapi.json` (pytest ghim với API thật) →
  `npm run gen:api` → `src/api/schema.d.ts`; `npm run check:api` báo lệch.
- **Trạng thái**: đang tải, lỗi (luôn kèm mã và thông điệp envelope của máy chủ), rỗng,
  tác vụ bị gián đoạn, đã hủy, định dạng cũ.
- **Tác vụ dài** đọc trạng thái từ máy chủ theo job id (`/api/health`, `/api/jobs/{id}`),
  danh sách job đang theo dõi lưu ở localStorage nên sống qua tải lại trang. Ước lượng
  thời gian còn lại theo tốc độ quan sát. Nút ghi bị khóa khi có WRITER_BUSY.
- **Văn bản ngoài** (tiêu đề tin…) luôn hiển thị dạng văn bản thuần; không có
  `dangerouslySetInnerHTML`; link bài chỉ khi là http(s); trang HTML có CSP
  `script-src 'self'`.
- **Ngôn ngữ**: phân vị, không Mua/Bán; "điểm không phải xác suất tăng giá" ở mọi trang.
- **Định dạng vi-VN**: số `1.234,56`, ngày `dd/mm/yyyy`, giờ GMT+7.
- **Khả năng truy cập**: điều hướng bàn phím, skip link, bảng có tiêu đề cột/hàng, vùng
  cuộn có nhãn, tooltip mở bằng focus, `aria-live` cho tiến độ; axe WCAG 2.1 AA trong E2E.
- **Co giãn** từ 360 px: bảng rộng cuộn trong khung riêng, trang không cuộn ngang.

## Lệnh

```powershell
npm ci
npm run build      # check:api + check:text (từ ngữ khuyến nghị, chèn HTML, dữ liệu giả) + NOTICE + tsc + vite
npm run dev        # http://127.0.0.1:5173, proxy /api → 8000
npx playwright install chromium   # một lần
npx playwright test               # real (cần máy chủ 8000 trên DB thật) + demo (tự chạy máy chủ 8001 SYNTHETIC)
```

Ảnh chụp E2E nằm ở `e2e-artifacts/` (đã gitignore: ảnh dự án thật chứa dữ liệu VCI).
`NOTICE` và `public/NOTICE.txt` sinh từ 8 gói thực sự đóng gói, gồm font OFL và toàn văn giấy phép. Gói fancy-canvas thiếu LICENSE trong npm dùng bản upstream đã pin URL/hash ở `licenses/`; build sẽ lỗi nếu thiếu hoặc lệch hash. Không đóng gói Arial của Windows; PDF dùng font đã cài trên máy.

## Từ `prototype_user_added.html`: giữ / bỏ

**Giữ (ý tưởng bố cục):**
- Thanh trang ngang ở đầu, trang chi tiết mở từ bảng xếp hạng.
- Disclaimer luôn hiển thị (nay lấy nguyên văn từ cấu hình máy chủ, ở chân mọi trang).
- Huy hiệu ba trạng thái dữ liệu (nay bằng tiếng Việt: Đủ dữ liệu / Phân tích một phần /
  Không đủ dữ liệu).
- Bảng xếp hạng chính + bảng phụ có cột lý do.
- Chi tiết mã gồm biểu đồ giá, breakdown FA/TA, danh sách tin.
- Danh sách báo cáo có link tải; trang hệ thống có phiên bản cấu hình.

**Bỏ hoặc thay:**
- Tailwind CDN, React UMD, babel-standalone, Recharts từ unpkg/jsDelivr → đóng gói cục bộ,
  chạy offline, có CSP.
- Endpoint không tồn tại (`/ranking`, `/analysis/run`, `/universe`, `/backtest/run`…) và
  `API = 'http://localhost:8000'` cứng → endpoint thật, đường dẫn tương đối, kiểu từ OpenAPI.
- `fa_score || 0` trong biểu đồ cột/radar → bỏ: biến điểm thiếu thành 0 vi phạm nguyên
  tắc 2; nay hiển thị "—" kèm lý do.
- `alert()` và `catch(e) {}` nuốt lỗi → trạng thái lỗi hiển thị mã + thông điệp envelope.
- Poll bằng `setInterval` trong component (mất khi tải lại trang) → theo dõi job từ máy chủ.
- `window.open` tự mở PDF, `target=_blank` không `rel` → link tải bình thường.
- Mã trạng thái tiếng Anh, emoji trong nhãn, cắt lý do `substring(0, 100)` → nhãn tiếng
  Việt, lý do đầy đủ.
- Biểu đồ đường 60 phiên → nến + MA + khối lượng + RSI/MACD từ chuỗi chỉ báo của backend.
- Backtest gửi cứng `S_ex_news`/`top_n: 3` và luôn vẽ đường vốn → form theo cấu hình,
  hiển thị đúng điều máy chủ trả (kể cả từ chối).
- Bảng xếp hạng không có điểm trước/sau chặn, độ mới dữ liệu, cờ → đã bổ sung.
