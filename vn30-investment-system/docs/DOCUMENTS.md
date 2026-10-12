# Tài liệu doanh nghiệp (Giai đoạn 5)

## 1. Kiểm tra trước khi làm: giấy phép và độ phủ

Kiểm tra ngày 12/10/2026 qua API Zenodo (`https://zenodo.org/api/records/20949551`), là bộ
dữ liệu được repo tham khảo `Tumiqa/vn-annual-report-miner` dẫn tới:

| Hạng mục | Kết quả |
|---|---|
| Bộ dữ liệu | *Vietnam Listed Companies Annual Reports PDF Dataset, 2000–2025*, Ngo Phu Thanh (UEL) |
| DOI / phiên bản | 10.5281/zenodo.20949551, v1.0.0, công bố 27/06/2026 |
| Giấy phép | **CC BY 4.0** (`license.id = cc-by-4.0`), truy cập mở |
| Nội dung | 13.982 PDF **báo cáo thường niên** (BCTN), trạng thái `ok`; 5 tệp ZIP 0,1–56,6 GB + chỉ mục CSV có SHA-256 từng tệp |
| Loại tài liệu khác | **Không có** BCTC quý/năm, kết quả kinh doanh, tin doanh nghiệp → chỉ có khi người dùng tải lên |
| Độ phủ VN30 | **30/30 mã** có ít nhất 1 BCTN; 30/30 có năm 2025; 29/30 có năm 2024 (TCX chỉ có 2025) |

Lưu ý giấy phép:
- CC BY 4.0 cho phép chia sẻ/khai thác kèm **ghi nguồn**; trang Tài liệu và mỗi tài liệu hiển
  thị dòng ghi nguồn và DOI.
- Nội dung từng BCTN do doanh nghiệp phát hành. Đây là công bố thông tin công khai, nhưng hệ
  thống **không phân phối lại** PDF: tệp chỉ lưu trên máy người dùng (`data/documents/`,
  gitignore).
- Tóm tắt chỉ trích câu ngắn kèm số trang.
- Mã nguồn repo tham khảo là MIT; repo đó không nêu giấy phép riêng cho bộ PDF, nên căn cứ là
  metadata trên Zenodo.

Độ phủ theo mã (từ chỉ mục đã nhập; tái tạo: `python -m scripts.documents import-index` rồi
`python -m scripts.documents coverage`):

| Mã | Số BCTN | Năm cũ nhất–mới nhất | Có 2024 | Có 2025 | Ghi chú |
|---|---|---|---|---|---|
| ACB | 18 | 2006–2025 | có | có |  |
| BID | 18 | 2004–2025 | có | có |  |
| BSR | 8 | 2018–2025 | có | có |  |
| CTG | 16 | 2009–2025 | có | có |  |
| FPT | 18 | 2007–2025 | có | có |  |
| GAS | 10 | 2011–2025 | có | có |  |
| GVR | 7 | 2018–2025 | có | có |  |
| HDB | 15 | 2007–2025 | có | có |  |
| HPG | 17 | 2008–2025 | có | có |  |
| LPB | 15 | 2009–2025 | có | có |  |
| MBB | 21 | 2004–2025 | có | có |  |
| MCH | 11 | 2012–2025 | có | có |  |
| MSN | 15 | 2009–2025 | có | có |  |
| MWG | 12 | 2014–2025 | có | có |  |
| SAB | 4 | 2016–2025 | có | có |  |
| SHB | 12 | 2010–2025 | có | có |  |
| SSB | 16 | 2005–2025 | có | có |  |
| SSI | 19 | 2006–2025 | có | có |  |
| STB | 15 | 2006–2025 | có | có |  |
| TCB | 24 | 2002–2025 | có | có |  |
| TCX | 1 | 2025–2025 | không | có |  |
| VCB | 16 | 2004–2025 | có | có |  |
| VHM | 4 | 2018–2025 | có | có |  |
| VIB | 19 | 2007–2025 | có | có |  |
| VIC | 17 | 2008–2025 | có | có |  |
| VJC | 8 | 2016–2025 | có | có |  |
| VNM | 16 | 2007–2025 | có | có |  |
| VPB | 22 | 2004–2025 | có | có |  |
| VPL | 5 | 2007–2025 | có | có | 3 năm thuộc pháp nhân cũ (mã dùng lại) |
| VRE | 8 | 2018–2025 | có | có |  |

## 2. Thiết kế

- **Chỉ mục Zenodo** (`POST /api/documents/catalog/refresh` hoặc `scripts.documents
  import-index`):
  - đọc metadata bản ghi;
  - **từ chối nếu giấy phép không nằm trong `allowed_licenses`** (trước khi lưu bất kỳ dòng nào);
  - chỉ lưu dòng của 30 mã cấu hình (mã, năm, tệp, kích thước, SHA-256, tệp ZIP chứa nó).
- **Tải từng PDF khi cần** (`POST /api/documents/fetch`, job nền có tiến độ và nút Hủy giữa
  các tệp):
  - Zenodo hỗ trợ HTTP Range (206), nên đọc thư mục ZIP từ xa rồi chỉ tải đúng một tệp, không
    tải ZIP 60 GB;
  - SHA-256 phải khớp chỉ mục, nếu không thì từ chối;
  - tệp trùng SHA-256 chỉ lưu một lần.
  - Đo thật: FPT 2025 (233 trang) + VCB 2025 (113 trang) mất 229 giây, do tốc độ Zenodo.
- **Tải lên thủ công** (`POST /api/documents/upload`, multipart):
  - chỉ PDF (kiểm tra `%PDF-`), tối đa 150 MB, mã phải thuộc VN30 cấu hình;
  - 6 loại tài liệu; link nguồn phải là http(s); ngày công bố không ở tương lai;
  - nhãn "Người dùng tải lên".
- **Trích xuất chữ** (pypdf, BSD):
  - chuẩn hóa NFC;
  - giải mã tên glyph `/uniXXXX` mà pypdf trả với font thiếu ToUnicode. Lỗi này gặp trên BCTN
    thật; sau khi giải mã, chữ trùng 98%/93% số từ mỗi trang so với PyMuPDF;
  - trang có dưới 40 ký tự → `none`.
- **OCR tùy chọn**:
  - cần Tesseract có gói `vie` và PyMuPDF để dựng ảnh trang;
  - máy hiện tại **không có Tesseract**, nên trang scan hiện "chưa trích xuất (cần OCR)", không
    coi là trang trống.
- **Tìm toàn văn** (SQLite FTS5, `unicode61 remove_diacritics 2`):
  - gõ không dấu tìm được chữ có dấu;
  - gõ có dấu thì chỉ giữ trang khớp đúng dấu ("cổ tức" không khớp "cơ … tục");
  - từ khóa người dùng luôn được đặt trong ngoặc kép, không thành cú pháp FTS;
  - đoạn trích trả về dạng mảng `{text, match}`, UI hiển thị văn bản thuần với `<mark>`.
- **Tóm tắt** (`GET /api/documents/{id}/summary?topic=…`):
  - chỉ trích **câu nguyên văn** chứa từ khóa chủ đề (kết quả kinh doanh, cổ tức, kế hoạch, rủi
    ro, quản trị), mỗi câu kèm **số trang** và link mở PDF đúng trang;
  - không có câu khớp → `found=false`, "Không tìm thấy…";
  - không sinh văn bản, không diễn giải.
- **Point-in-time**:
  - chỉ mục không có ngày công bố, nên `available_at` = 31/12 năm tài chính + 110 ngày, cờ
    `PUBLICATION_INFERRED`;
  - tài liệu **không dùng để chấm điểm**, nên `config/documents.yaml` có phiên bản riêng, không
    nằm trong `config_hash` của điểm.
- **Mã dùng lại**: VPL 2007–2011 là pháp nhân Vinpearl cũ, được gắn cờ `TICKER_REUSED`, không
  gộp im lặng.
- **Demo**: chế độ demo offline nên không tải Zenodo (`409 DEMO_MODE_OFFLINE`); tải lên vẫn dùng
  được.

## 3. Kiểm thử

- `backend/tests/test_documents.py` (17 test):
  - trích xuất/trang không chữ, chặn tệp không phải PDF và tệp quá lớn;
  - tìm không dấu, tìm có dấu, chặn cú pháp FTS độc hại, bộ lọc;
  - tóm tắt kèm trang và "không tìm thấy";
  - từ chối giấy phép không cho phép, nhập chỉ mục idempotent, mã dùng lại;
  - SHA-256 sai thì từ chối, tải một lần;
  - OCR thiếu thì báo lý do;
  - giải mã glyph, trích xuất lại đồng bộ FTS;
  - API tải lên/tìm/trang/tóm tắt/tệp, lỗi envelope, độ phủ "chưa có".
- E2E demo: độ phủ "chưa có", `DEMO_MODE_OFFLINE`, tải lên PDF SYNTHETIC chứa markup (hiển thị
  dạng chữ), tìm có số trang, tóm tắt "không tìm thấy", axe.
- E2E thật: 30/30, tìm "cổ tức" có số trang và link `#page=N`, tóm tắt kèm "(trang N)".

## 4. Giới hạn

- Chỉ có BCTN từ Zenodo. Bảng "kết quả kinh doanh nhiều năm" lấy từ BCTC năm của VCI ở trang
  chi tiết mã, không trích từ PDF.
- Không trích bảng số từ PDF (pdfplumber không được cài).
- Tóm tắt không đối chiếu số liệu; con số trong câu trích là của tài liệu gốc.
- Khoảng trắng lạ do PDF ("T rong", "CHƯƠ NG") được giữ nguyên vì là nguyên văn trích xuất.
- Tìm kiếm bỏ dấu thanh nhưng không gộp "đ" với "d" (giới hạn của tokenizer FTS5).
