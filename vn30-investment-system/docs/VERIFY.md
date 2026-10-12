# Tự kiểm chứng độc lập

Chạy từ thư mục `vn30-investment-system` trên Windows. Không cần khóa API để chạy
test/fixture. Test dùng DB tạm; CLI SYNTHETIC không đọc/ghi DB dữ liệu thật.

```powershell
& "$env:USERPROFILE\.venv\Scripts\Activate.ps1"
$env:PYTHONUTF8 = '1'
python -m pytest -q
python -m ruff check backend scripts
python -m ruff format --check backend scripts
python -m scripts.export_openapi
Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
Pop-Location
python -m scripts.mutation_pit
python -m scripts.backtest --synthetic --pdf --output data/reviews/backtest-known.json
python -m scripts.backtest --synthetic --relation random --output data/reviews/backtest-random.json
```

Đọc JSON: nhãn SYNTHETIC, ba ablation × hai chế độ, split/fold train đã kết thúc,
IC dương trong fixture biết trước, gần 0 trong fixture ngẫu nhiên; benchmark fallback
ghi rõ không phải chỉ số VN30. Test phí so cùng dữ liệu không phí; lợi suất sau phí
phải thấp hơn. Các số này không phải hiệu suất cổ phiếu thật.

Mutation chạy trong thư mục tạm, không thay chốt chặn của server đang hoạt động.
Phải có test đỏ khi phá và xanh sau phục hồi; mã thoát khác 0 nếu mutation sống sót.
Toàn bộ 48 test bảo vệ chạy trước/sau; mỗi đột biến chạy các test trực tiếp kiểm
chốt bị phá để tránh lặp các phép mô phỏng không liên quan. Không đổi assertion.
17 mutation gồm chốt available_at/publication/phiên đóng cửa/train-label, PARTIAL,
VCI-only, thanh khoản, chi phí và rổ theo ngày. Không cần nâng giới hạn test để xanh.

## Playwright trên dữ liệu thật và demo

Sao lưu SQLite bằng `python -m scripts.snapshot_db --help` và làm theo tham số của
script; chỉ chạy E2E thật lúc `/api/health` không có writer hoặc active_jobs. Chỉ một
server ghi cùng DB. Dữ liệu/ảnh thật dùng nội bộ và đã ignore.

Mở `CHAY_UNG_DUNG.cmd`, rồi ở terminal khác:

```powershell
Push-Location frontend
npm.cmd run e2e
Pop-Location
```

Cổng thật mặc định 8000; dùng `VN30_E2E_REAL_URL` nếu là server ở cổng khác. Demo
8001 được Playwright tự khởi tạo với DB tạm. E2E kiểm desktop/360px, axe, XSS,
offline không CDN, reload/cancel job, tài liệu và engine/PDF SYNTHETIC.

Kiểm riêng engine/PDF sau thay đổi backend:

```powershell
Push-Location frontend
npm.cmd run e2e -- --project=demo --grep walk-forward
Pop-Location
```

## Từ chối dữ liệu thật thiếu căn cứ

Trên UI chọn dữ liệu thật và khoảng 3 năm. Khi chưa có rổ/vintage/điều chỉnh/lịch
chính thức đã xác minh, phải nhận UNAVAILABLE + reasons, metrics=null, đường vốn
rỗng; không tự chuyển SYNTHETIC, không suy rổ từ danh sách hiện tại.

## Bảo mật trước commit

```powershell
python -m scripts.secret_scan
git check-ignore .env data/reviews/backtest-known.json frontend/e2e-artifacts/real/doi-chieu-VCB.png
```

Hook gitleaks kiểm staged changes nếu có gitleaks; fallback secret_scan không in
giá trị khóa. Các lệnh trên không làm sạch lịch sử đã lộ; việc đó do chủ repo làm.

## Kiểm chứng cài đặt từ thư mục mới (đã chạy 12/10/2026, mã cuối)

Cách làm (tái lập được):
1. Chép đúng các file git sẽ commit (`git ls-files -co --exclude-standard`, 193 file) sang
   một thư mục mới: không `.env`, `data/`, `frontend/dist`, `node_modules`.
2. Đặt `USERPROFILE` sang thư mục rỗng (không có `~/.venv`), `npm_config_cache` rỗng,
   `PIP_NO_CACHE_DIR=1`.
3. Chạy `CAI_DAT.cmd`, sau đó `CHAY_UNG_DUNG.cmd` (cổng 8011, `VN30_NO_BROWSER=1`,
   `VN30_NO_PAUSE=1`).

Kết quả:
- `CAI_DAT.cmd` thoát mã 0 sau 348 giây; venv mới được tạo; `frontend/dist` được dựng.
- Kiểm thử chạy trong môi trường mới: pytest 328 passed, ruff, OpenAPI, build, mutation 17/17.
- `CHAY_UNG_DUNG.cmd`: `/api/health` trả OK sau 2 giây; trang chủ HTTP 200.

Giới hạn: chạy **trên cùng máy**, Python 3.12 và Node đã cài sẵn (điều kiện tiên quyết theo
README). Chưa thử trên máy/VM Windows khác, chưa thử trường hợp chưa cài Python/Node, chưa
thử Mac/Linux (chỉ có Docker cho các hệ đó).
