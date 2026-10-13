# arminer (vendored)

Một phần mã nguồn của [vn-annual-report-miner](https://github.com/Tumiqa/vn-annual-report-miner)
(© Trương Minh Quân, giấy phép MIT, xem `LICENSE`), lấy tại commit `b52b4d272abf2d98268b631af6c3d57e6fea762f`
(13/10/2026). Thư viện không phát hành trên PyPI nên chỉ chép các module cần dùng.

| File | Nguồn | Dùng để |
|---|---|---|
| `ocr/engine.py` | `src/arminer/ocr/engine.py` | Đọc chữ PDF; tự nhận trang scan / font hỏng và OCR (EasyOCR hoặc Tesseract) kèm sửa lỗi dấu tiếng Việt |
| `mining/matcher.py` | `src/arminer/mining/matcher.py` | Khớp từ khoá theo từ điển (chính xác + fuzzy Levenshtein cho chữ OCR) |
| `mining/snippet_extractor.py` | `src/arminer/mining/snippet_extractor.py` | Cắt câu ngữ cảnh quanh từ khoá |
| `core/dictionary.py` | `src/arminer/core/dictionary.py` | Nạp từ điển YAML |
| `dictionaries/ai.yaml` | `data/dictionaries/ai_dictionary.yaml` | Trí tuệ nhân tạo |
| `dictionaries/digital_transformation.yaml` | `data/dictionaries/dti_bank.yaml` | Chuyển đổi số |
| `dictionaries/esg.yaml` | `src/arminer/templates/esg_dictionary.yaml` | ESG |
| `dictionaries/fintech.yaml` | `src/arminer/templates/fintech_dictionary.yaml` | Fintech |

## Thay đổi so với bản gốc

- `loguru` → `logging` của Python (bớt một phụ thuộc).
- Import tuyệt đối `arminer.*` → import tương đối.
- **Sửa lỗi chuẩn hoá dấu** (`mining/matcher.py` `harmonize_tone_marks`, dùng chung cho `ocr/engine.py`): bản gốc
  thay "oà→òa", "uỷ→ủy"... ở mọi vị trí nên làm hỏng chữ giữa từ ("toàn"→"tòan", "hoạt"→"họat", "soát"→"sóat",
  "quý"→"qúy"). Nay chỉ thay khi cụm nguyên âm đứng cuối âm tiết và không đứng sau "q".
- `ocr/engine.py`: thêm `extract_pages()` trả text **theo từng trang** (bản gốc nối cả file, mất số trang);
  `extract_text()` giữ nguyên hành vi bằng cách nối kết quả của `extract_pages()`.
- **Không chép `src/arminer/utils/env.py`**: file này nhúng sẵn một Hugging Face token và
  `configure_hf_token()` gán token đó vào `HF_TOKEN` của cả tiến trình khi máy chưa có token riêng; ngoài ra nó tự
  sao chép `.env.example` → `.env` và nạp `.env` vào biến môi trường. `engine.py` chỉ cần phần tìm file thực thi
  Tesseract, nên được thay bằng `_detect_tesseract_path()` / `_setup_tesseract()` viết lại tối giản.
