# Phương pháp, giả định và giới hạn

Tài liệu mô tả công thức, giả định và giới hạn của hệ thống. Các ngưỡng cấu hình
là giả định nghiên cứu, không phải dữ liệu thị trường. Backtest nghiêm ngặt vẫn trả
`UNAVAILABLE` trên dữ liệu thật vì chưa có giá điều chỉnh/vintage đã xác minh.

## Chấm điểm chuẩn

`S = 0.45 × FA + 0.35 × TA + 0.20 × NEWS`, mỗi thành phần và S thuộc [0,100].
Điểm không đại diện cho xác suất tăng giá hoặc tỷ suất lợi nhuận dự kiến.
Công cụ hỗ trợ phân tích, không phải khuyến nghị đầu tư.

Chuẩn hóa tuyến tính có chặn: `x = clip((value - lower) / (upper - lower), 0, 1)`;
điểm chỉ tiêu là `100*x` nếu càng cao càng tốt, `100*(1-x)` nếu càng thấp càng tốt.
Không thay thế đầu vào thiếu bằng 0. Chỉ khi mọi chỉ tiêu chấm điểm bắt buộc của
thành phần có giá trị hợp lệ mới tính trung bình theo trọng số đã cấu hình.
Các chỉ tiêu bổ sung ngoài bộ chấm điểm có thể N/A nhưng phải giải thích.

Điều kiện số lượng 250 phiên/4 quý/1 tin trong 30 ngày là **điều kiện cần**.
Tính tăng trưởng YoY quý còn cần quý cùng kỳ năm trước; tăng trưởng TTM cần lịch sử
dài hơn 4 quý. Một nguồn trả đủ 4 quý không tự động đủ tính mọi chỉ tiêu. Mẫu số
không dương khiến YoY, P/E, nợ/EBITDA hoặc CFO/lợi nhuận không có ý nghĩa theo công
thức thông thường: ghi N/A, không tự diễn giải thành mức tăng trưởng cao.

Giá trị tiền tệ chuẩn VND; tỷ lệ chuẩn dạng phần (0.15 = 15%), định giá/vòng quay là
số lần. Không tự đoán đơn vị từ độ lớn. Nếu nguồn chỉ ghi đơn vị hợp nhất/riêng lẻ
thì đó là phạm vi báo cáo, không phải đơn vị VND. Định giá so lịch sử phải dùng các
giá trị đã được biết ở thời điểm phân tích, không dùng trung vị tính từ dữ liệu tương lai.

### Đọc tỷ số tài chính VCI (sửa lỗi 10/10/2026)

- **Lỗi đã gặp:** `vnstock 4.0.9` gọi `/statistics-financial`, nhận dữ liệu xếp từ
  cũ đến mới (2018-Q1 → 2026-Q2) rồi `head(4)` → luôn trả các kỳ 2018. Nhãn SDK
  `ROE (%)` lại bị đọc là phần trăm và chia thêm 100 (một ngân hàng có ROE hơn 25% năm 2018 bị đọc thành dưới 1%).
- **Cách xử lý:** provider lấy dữ liệu thô, tự sắp xếp mới → cũ rồi mới cắt
  (`_select_vci_periods`). Bộ đọc FA chỉ dùng **kỳ mới nhất** và từ chối kỳ cũ hơn
  `fundamental_stale_days + quarter_publication_lag_days` (225 ngày) hoặc kỳ kết
  thúc sau ngày phân tích. Updater ghi `FA_PERIOD_STALE` nếu nguồn chỉ trả kỳ cũ.
- **Đơn vị:** khai báo theo `item_id` trong `config/sources.yaml`
  (`vci_ratio_units`), không suy từ nhãn. Đã đối chiếu trên dữ liệu thật: ROE là số thập
  phân, vốn hóa = số CP × giá, BCTC tính bằng đồng (tổng tài sản = tổng nguồn vốn). Số cụ
  thể ở `docs/EVIDENCE_VCI.md` (không commit).
- **Quy ước dấu/placeholder của VCI:** `Loan Loss Reserves/NPLs` âm theo quy ước chi
  phí → dùng trị tuyệt đối; tỷ số đúng bằng `0.0` là giá trị giữ chỗ cho chỉ tiêu không
  áp dụng (ví dụ NIM của CTCK) → N/A, không phải 0 điểm.
- **CIR ngân hàng (từ `sector-metrics-2.2.0`, tự tính):**
  CIR = |Chi phí hoạt động 4 quý| / Tổng thu nhập hoạt động 4 quý.
  - Nguồn số liệu: BCTC hợp nhất của ngân hàng qua VCI, dòng "Chi phí quản lý doanh
    nghiệp" (mang dấu âm) và "Tổng thu nhập hoạt động".
  - Không dùng tỷ số `CIR` tính sẵn của VCI: đã xác minh đó là CIR **riêng quý gần
    nhất**, không phải 4 quý, nên lệch so với TTM ở một số ngân hàng.
  - Đối chiếu với số ngân hàng tự công bố (TCB công bố trực tiếp; ACB là CIR suy ra từ số
    6 tháng). **Độ phủ đối chiếu: 2/13 ngân hàng**; 11 ngân hàng còn lại chưa đối chiếu.
    Bảng số và nguồn: `docs/EVIDENCE_VCI.md` (không commit).
- Nợ vay/EBITDA: EBITDA lấy từ bảng tỷ số VCI (đã là TTM, VND) khi BCTC không có.

## TA và NEWS

TA (`config/scoring.yaml` → `ta`) gồm 6 chỉ báo:
- **MA:** MA20/50/200 giản đơn; price/MA200 − 1; MA20/MA50 − 1.
- **RSI14:** làm mượt hàm mũ α = 1/14.
- **MACD 12/26/9:** histogram/giá.
- **Khối lượng:** TB 20 phiên / TB 60 phiên.
- **ATR14/giá:** ATR làm mượt Wilder (`atr_method: wilder`, từ `scoring-2.1.0`; bản 2.0.0
  dùng trung bình giản đơn của TR, lệch TA-Lib tới ~43%).

Đối chiếu với TA-Lib 0.8.1 trên 29 mã VN30, 250 phiên cuối
(`python scripts/ta_crosscheck.py`):
- MA, tỷ lệ khối lượng và ATR: khớp tới 1e-13.
- RSI và MACD: tại phiên chấm điểm khớp tới 1e-10. Lệch tối đa 0,054 điểm RSI chỉ xảy ra
  ở mã mới niêm yết, ngay sau giai đoạn khởi động, do pandas chuẩn hóa trọng số còn TA-Lib
  khởi tạo bằng SMA.

Golden test: `backend/tests/test_ta_golden.py` (dữ liệu tổng hợp) và
`python -m scripts.golden_ta --symbol FPT` (dữ liệu thật, tính tay bằng vòng lặp).

**Cách chấm RSI: đọc theo động lượng, không theo đảo chiều.** `rsi14: lower 30, upper 60,
direction higher`: RSI ≤ 30 được 0 điểm, RSI ≥ 60 được 100, ở giữa tuyến tính.
- Nghĩa là RSI thấp ("quá bán") bị coi là động lượng yếu, **không** phải tín hiệu sắp hồi.
  Một mã RSI 24 nhận 0 điểm RSI dù cách đọc đảo chiều sẽ cho điểm cao.
- Lý do chọn:
  1. TA ở đây đo "mức đáp ứng tiêu chí xu hướng", cùng chiều với giá/MA200, MA20/50 và
     MACD. Chấm RSI theo đảo chiều sẽ ngược chiều ba chỉ báo kia trong cùng thành phần, làm
     điểm TA tự triệt tiêu và khó giải thích.
  2. Chưa có bằng chứng trên dữ liệu VN30 rằng cách đọc đảo chiều ngắn hạn tốt hơn; đổi
     cách đọc mà không kiểm chứng là thêm giả định.
  3. Ngưỡng trên 60 (không phải 70) để vùng 60–100 không được thưởng thêm: không cộng điểm
     cho trạng thái "quá mua", nhưng cũng chưa trừ điểm (chưa mô hình hóa vùng quá mua).
- Đây là quy ước thiết kế, nằm trong `config_hash`. Backtest giai đoạn 7 trên dữ liệu thật
  không chạy được (thiếu lịch sử rổ đã xác minh, xem dưới), nên **chưa kiểm chứng** cách đọc
  nào tốt hơn; ablation TA trên dữ liệu SYNTHETIC chỉ kiểm tra cơ chế.

**Phiên thiếu trong cửa sổ chỉ báo (tham số `ta.max_gap_fraction`, mặc định 0,10).**
Chỉ báo chỉ tính trên các phiên thực của mã, không điền hay nội suy giá. Với mỗi chỉ báo,
đếm số phiên thị trường (ngày có ít nhất một mã giao dịch) bị thiếu trong cửa sổ
`min_sessions` phiên gần nhất của mã:
- 0 phiên thiếu: tính bình thường.
- Từ 1 phiên đến hết `max_gap_fraction × min_sessions` (dưới 10% cửa sổ): **vẫn tính** và
  gắn cờ `TA_GAP_IN_WINDOW:<chỉ báo>:<số phiên>` trên breakdown/UI.
- Vượt ngưỡng: chỉ báo thiếu và TA thành `PARTIAL_ANALYSIS` (không phân bổ lại trọng số).

`min_sessions` theo chỉ báo: MA200 200; MA20/50 50; MACD 100; RSI, khối lượng 60; ATR 30.
Ví dụ BSR thiếu 8 phiên (chuyển sàn 01/2025) → nếu khoảng thiếu nằm trong cửa sổ MA200
thì 8 ≤ 20 nên vẫn tính, kèm cờ. Đổi tham số này làm đổi `config_hash`.

**Biên lợi nhuận biến động (`sector_metrics.yaml` → `volatile_margin`, từ
`sector-metrics-2.3.0`; quy tắc bỏ phiếu 2/3 từ `2.4.0`).** Một tiêu chí đo được cho mọi
mã, không liệt kê ngành hay mã.

> **Trạng thái: chưa kiểm chứng.** Công tắc đang bật (`enabled: true`, bỏ phiếu 2/3). UI và
> PDF ghi "chưa kiểm chứng bằng backtest" cạnh điểm đã chặn.
>
> **Kết quả giai đoạn 7:** engine chạy cả hai chế độ (bật/tắt) và chọn chế độ chỉ bằng các
> kỳ train đã kết thúc. Tuy vậy, backtest **dữ liệu thật trả `UNAVAILABLE`** (chưa có rổ VN30
> lịch sử đã xác minh, vintage BCTC, điều chỉnh giá). Kết quả SYNTHETIC chỉ kiểm tra cơ chế.
> Vì vậy **chưa đủ căn cứ để chốt mặc định**: giữ nguyên `enabled: true` như trạng thái tạm
> đã duyệt, không đổi vì kết quả fixture. Sẽ chốt khi có `vn30_changes.csv` và chạy lại
> backtest thật cho cả hai chế độ.

**Độ phân tán cao không có nghĩa là doanh nghiệp có tính chu kỳ.** Biên dao động mạnh có
thể do:
- chu kỳ giá hàng hóa (thép, dầu khí);
- **ghi nhận doanh thu theo dự án: với bất động sản (VHM, VIC, VRE) đây là nguyên nhân
  chính** — doanh thu và lợi nhuận dồn vào quý bàn giao, không phải chu kỳ giá;
- lãi bất thường hoặc thoái vốn (MSN);
- thay đổi phạm vi hợp nhất.

Vì vậy cờ được đặt tên theo hiện tượng đo được là `VOLATILE_MARGIN`. Cờ ngành
`CYCLICAL_SECTOR` chỉ gắn khi danh sách ngành chu kỳ được duyệt (`cyclical_sectors`).
- Danh sách đề xuất: dầu khí, thép, hóa chất, vật liệu.
- Trạng thái: `approved: false`, nên hiện chưa gắn cho mã nào.
- Đây là nhãn thông tin, không bao giờ làm đổi điểm.

Quy tắc:
- **Tín hiệu:** biên gộp, nếu bộ chỉ tiêu của mã không có thì dùng biên ròng. Bộ ngân hàng
  và chứng khoán không có biên nên không được đánh giá. Giới hạn đã biết: chu kỳ tín dụng
  và chu kỳ thanh khoản thị trường chưa được mô hình hóa.
- **Biên biến động** (`VOLATILE_MARGIN`): xét 12–20 quý trước quý hiện tại, đảm bảo
  point-in-time. Gắn cờ khi **ít nhất 2/3 thước đo** cùng đạt ngưỡng (`measure: vote`,
  `min_votes: 2`):

  | Thước đo | Định nghĩa | Ngưỡng | Ghi chú |
  |---|---|---|---|
  | `cv` | độ lệch chuẩn / trung bình; trung bình ≤ 0 tính là một phiếu biến động | 0,25 | Phình khi biên trung bình thấp (gần 0) |
  | `std_pp` | độ lệch chuẩn theo điểm % | 4 điểm % | Không chia cho trung bình |
  | `mad_pp` | 1,4826 × độ lệch tuyệt đối trung vị | 3 điểm % | Ít bị kéo bởi vài quý bất thường |

  Breakdown luôn ghi cả ba phiếu (`volatile_by_measure`) và số phiếu (`votes`). Config vẫn
  cho phép `measure: cv | std_pp | mad_pp` (một thước đo) để giai đoạn 7 so sánh.
- **Đỉnh biên:** biên hiện tại ≥ phân vị 80 của chính lịch sử đó.
  - Khi đó, điểm các chỉ tiêu dễ "đẹp giả" bị chặn ở 50, gắn cờ `MARGIN_PEAK_CAP`.
  - Các chỉ tiêu đó gồm: tăng trưởng doanh thu/LN/EPS, biên, ROE, EV/EBITDA, nợ
    ròng/EBITDA, P/E, P/E so lịch sử.
  - Điểm thấp không bao giờ được nâng lên.
  - Lịch sử chưa đủ → `MARGIN_CHECK_UNAVAILABLE`, không chặn.
- **Hiển thị cả hai điểm:** mỗi mã có `fa_score_before_margin_cap`,
  `total_score_before_margin_cap` và `rank_before_margin_cap`. UI/PDF luôn hiển thị điểm
  và hạng cả trước lẫn sau khi chặn.

**Các ngưỡng (CV 0,25; Std 4 điểm %; MAD 3 điểm %) và phân vị đỉnh 80 là quy ước thiết
kế**, không phải ước lượng thống kê; chúng nằm trong `config_hash`.

**Lý do chọn bỏ phiếu 2/3 thay vì một thước đo:**
- CV phình khi biên trung bình gần 0: một mã biên thấp nhưng ổn định vẫn bị coi là biến động.
- Std không chia cho trung bình, nên nhạy với mức biên tuyệt đối.
- MAD ít bị kéo bởi vài quý bất thường, nhưng có thể bỏ sót biến động thật dồn vào vài quý.

Đòi hai thước đo đồng ý làm kết luận ít phụ thuộc vào điểm yếu riêng của từng thước đo. Rà
soát độ nhạy trên dữ liệu thật (đổi từng ngưỡng, so một thước đo với 2/3) cho thấy quy tắc
2/3 đổi ít mã hơn khi ngưỡng dịch chuyển. Điều này **không** chứng minh quy tắc đúng; chỉ
backtest mới trả lời được việc chặn có cải thiện kết quả hay không (giai đoạn 7: chưa làm
được trên dữ liệu thật, xem mục Backtest).

Số liệu từng mã (CV/Std/MAD, phiếu, S và hạng trước/sau chặn, bảng độ nhạy) suy ra từ VCI nên
**không nằm trong file này**: tái tạo bằng `python -m scripts.margin_review --snapshot …`
(ghi `docs/MARGIN_REVIEW.md`), bản lưu ngày 10/10/2026 ở `docs/EVIDENCE_VCI.md`; cả hai đều
trong `.gitignore`.

NEWS dự kiến phân loại rule-based từ từ khóa cấu hình, có confidence, mức ảnh
hưởng sự kiện và độ mới `exp(-ln(2)*age_days/half_life_days)`. Ngày tuổi âm bị loại.
Các nhãn xác suất/confidence do rule-based không phải xác suất thống kê đã hiệu chuẩn.
Từ `scoring-1.1.0` (`rule_based_v2`): từ khóa so khớp theo nguyên từ ("lỗ" không
khớp "lỗi"); mỗi từ khóa cộng 0,5 confidence; tiêu đề gắn một sự kiện doanh nghiệp
(KQKD, cổ tức, pháp lý, nhân sự, M&A, giao dịch nội bộ, vốn, dự án, quản trị) mà
không có từ chỉ cảm xúc là tin hợp lệ **trung tính** (50 điểm, confidence 0,5).
Tiêu đề không thuộc sự kiện nào và không có từ khóa (ví dụ lịch nghỉ thị trường)
vẫn bị loại. Bản 1.0.0 loại gần như mọi tiêu đề thật nên không mã nào đủ NEWS.
Không bắt buộc LLM ở phiên bản đầu. Nếu thêm LLM sau này, phải cache theo hash nội
dung + version classifier, ghi confidence và có fallback.

**Đếm tin.** Đơn vị đếm là cặp (mã, tin), vì một tin có thể gắn nhiều mã. Phễu đếm: tin
lưu trong DB → đã biết tại mốc cắt → đăng trong cửa sổ → trùng tiêu đề bị gộp → được phân
tích → đủ điều kiện (trung lập / có giọng điệu) → không đủ điều kiện, cùng số tin có link.
Breakdown của mỗi mã giữ tối đa 20 tin để hiển thị, nhưng `counts` đếm trên **toàn bộ** tin,
nên không so con số trên danh sách bị cắt với con số trên toàn bộ. Số liệu cụ thể suy ra từ
VCI: `python -m scripts.news_stats --snapshot …` (ghi `docs/NEWS_STATS.md`, không commit).

**NEWS gần như không phân biệt được các mã** (kết luận định tính; số liệu trong
`docs/NEWS_STATS.md`): phần lớn mã có NEWS đúng 50, độ phân tán phần đóng góp NEWS vào S
nhỏ hơn nhiều so với FA và TA, và bỏ hẳn NEWS (60/40/0) gần như không đổi thứ hạng. Lý do:
- Rất ít tiêu đề có từ khóa giọng điệu; phần lớn tin được tính là trung lập (50 điểm).
- Nguồn VCI chủ yếu là tin công bố thông tin, **không có link bài**. Không thể mở bài để đọc
  thêm, và không có nguồn thứ hai để kiểm chứng.
- Không nên diễn giải chênh lệch S giữa hai mã là do tin tức. UI hiển thị "Nguồn không cung
  cấp link bài" (`link_note`) thay vì để trống.

**Tin không được tính.** Tiêu đề không có từ khóa giọng điệu, cũng không khớp loại sự kiện
doanh nghiệp nào → độ tin cậy 0,3, dưới ngưỡng 0,5. Các dạng thường gặp: báo cáo/tài liệu,
thông báo chung, điều lệ/quy chế, lưu ký/niêm yết, thay đổi nhân sự không nêu chức danh.

**Hai loại sự kiện (`scoring-2.2.0`, `rule_based_v3`, đã duyệt).** Điểm theo đúng quy tắc
hiện hành (không có từ giọng điệu → trung lập 50, confidence 0,5); không thêm từ khóa cho
nghiệp vụ thường kỳ (ví dụ ký thỏa thuận LC).
- `senior_personnel` (nhân sự cấp cao, impact 0,6): tiêu đề phải có **cả** một từ thay đổi
  nhân sự (bổ nhiệm, miễn nhiệm, từ nhiệm, bầu, luân chuyển nhân sự…) **và** một chức danh
  HĐQT/Tổng giám đốc (tổng giám đốc, chủ tịch, thành viên hội đồng quản trị, nhân sự cấp
  cao). "Hội đồng quản trị" đứng một mình không đủ vì thường chỉ là nơi ban hành ("kèm Nghị
  quyết HĐQT").
  - Tiêu đề chung "Thông báo thay đổi nhân sự" không nêu chức danh **vẫn bị loại**: không đoán
    là cấp cao.
  - Bổ nhiệm kế toán trưởng, thành viên ban kiểm soát vẫn là `leadership` (0,5).
  - Giới hạn: so khớp nguyên từ nên "Phó Tổng giám đốc", "Phó Chủ tịch" cũng khớp.
  - "Nghỉ hưu" không phải từ thay đổi nhân sự: tin dạng "Phó TGĐ nghỉ hưu" vẫn là "khác"
    (không thêm từ khóa, theo quyết định).
- `related_party` (giao dịch bên liên quan, impact 0,5): chỉ nhận khi tiêu đề **ghi rõ**
  "bên có liên quan", "bên liên quan" hoặc "là người có liên quan". Giao dịch cổ phiếu của
  người có liên quan đến người nội bộ vẫn là `insider` (impact 0,6 cao hơn).

**Giới hạn đã biết: bên liên quan chỉ nhận từ cụm từ, không suy từ tên doanh nghiệp.** Tiêu
đề như "giao dịch giữa ngân hàng và công ty con/công ty quản lý quỹ của mình" là giao dịch với
bên liên quan về bản chất, nhưng hệ thống **không** nhận ra: muốn vậy cần bản đồ sở hữu
(công ty mẹ/con/liên kết) có nguồn và ngày hiệu lực, không phải quy tắc dựa trên tiêu đề. Theo
quyết định duyệt Giai đoạn 4, không thêm quy tắc kiểu đó; tin này nhận nhãn khác (thường là
"dự án, hợp đồng") hoặc không được tính. Có test cố định hành vi
(`test_no_keyword_added_for_retirement_or_title_based_related_party`).

**Chuẩn hóa viết tắt trước khi so khớp (`scoring-2.3.0`, `rule_based_v4`).** Trước mọi quy
tắc từ khóa, tiêu đề được chuẩn hóa Unicode NFC, chuyển chữ thường và mở rộng viết tắt theo
`news.abbreviations` trong config, so khớp nguyên từ, cụm dài trước:
- TGĐ/TGD → tổng giám đốc; PTGĐ → phó tổng giám đốc; HĐQT/HDQT → hội đồng quản trị;
  TV HĐQT → thành viên hội đồng quản trị; CT HĐQT → chủ tịch hội đồng quản trị;
  BKS → ban kiểm soát; ĐHĐCĐ/ĐHCĐ → đại hội đồng cổ đông; HĐTV → hội đồng thành viên;
  KTT → kế toán trưởng; BCTC → báo cáo tài chính; KQKD → kết quả kinh doanh;
  LNST/LNTT → lợi nhuận sau/trước thuế.
- Không mở rộng viết tắt mơ hồ: "GĐ" (giám đốc/giai đoạn), "CP" (cổ phiếu/cổ phần), "NH".
- Từ khóa trong config chỉ viết dạng đầy đủ; test cấu hình chặn từ khóa viết tắt (sẽ không
  bao giờ khớp sau khi mở rộng).
- Tiêu đề lưu và hiển thị vẫn là nguyên văn của nguồn; breakdown thêm `normalized_title`
  (văn bản quy tắc đã đọc) khi có viết tắt được mở rộng, UI hiển thị dòng này.
- Tác động trên hai mẫu thật (snapshot 10/10 và DB 12/10): không tin nào đổi nhãn, NEWS không
  mã nào đổi (chi tiết trong `docs/NEWS_STATS.md`). Thay đổi để quy tắc không phụ thuộc cách
  viết tắt của từng tổ chức phát hành, không để làm đổi điểm.

**Nguồn tin thứ hai có link (đề xuất, chưa tích hợp).** Ưu tiên trang công bố thông tin
của HOSE (hsx.vn):
- Từ 15/8/2024, tổ chức niêm yết công bố một đầu mối trên hệ thống của HOSE.
- Mỗi bản công bố có link riêng.
- Chưa tìm thấy điều khoản tái sử dụng hay RSS công khai, nên cần kiểm tra điều khoản và
  robots trước khi tích hợp.
- Vietstock ghi "© Bản quyền thuộc về Vietstock"; chưa thấy điều khoản cho phép tái sử
  dụng.

Tin chỉ được lưu tiêu đề, URL, ngày xuất bản và tóm tắt tự viết; không tải/lưu toàn
văn để bù dữ liệu thiếu. RSS hiện tại không được coi là kho tin quá khứ. Kiểm tra
robots trước truy cập; nếu chính sách không đọc được hoặc cấm thì dừng nguồn đó.

## Tài liệu doanh nghiệp (giai đoạn 5)

- **Nguồn:** chỉ mục Zenodo 10.5281/zenodo.20949551 (CC BY 4.0, chỉ có báo cáo thường
  niên; 30/30 mã VN30 có tài liệu) cùng tài liệu do người dùng tải lên.
- **Tải tài liệu:** tải từng tệp khi cần; SHA-256 phải khớp chỉ mục.
- **Tìm kiếm:** FTS5 bỏ dấu thanh; gõ có dấu thì chỉ khớp đúng dấu.
- **Tóm tắt:** chỉ là **câu trích nguyên văn kèm số trang**. Không có câu khớp thì ghi
  "không tìm thấy". Hệ thống không sinh văn bản.
- **Không dùng để chấm điểm.** Ngày có hiệu lực của BCTN là suy luận (cuối năm tài chính +
  110 ngày, cờ `PUBLICATION_INFERRED`).
- Chi tiết, giấy phép và độ phủ theo năm: `docs/DOCUMENTS.md`.

## Thiếu dữ liệu và bảng xếp hạng

`COMPLETE`: đạt mọi điều kiện dữ liệu, thành phần chấm điểm và universe đã xác minh.
`PARTIAL_ANALYSIS`: có phân tích hữu ích nhưng thiếu một điều kiện/thành phần,
tổng điểm là NULL, đưa bảng phụ. `INSUFFICIENT_DATA`: không đủ phân tích hợp lệ,
đưa bảng phụ cùng nguyên nhân. API từ chối trả bất kỳ điểm nào không kèm trạng thái và
lý do (`RESPONSE_CONTRACT_VIOLATION`, giai đoạn 3).

## Point-in-time và revision

Mỗi bản ghi nguồn có `source`, `source_url`, `fetched_at`, `as_of_date`, hash.
BCTC thêm `period_end`, `published_at`, `available_at`, `publication_inferred`,
`revision`, `vintage_verified`. Ngày cuối quý không phải ngày đã biết báo cáo.
Không có ngày công bố: dùng độ trễ 45 ngày theo quý / 90 ngày theo năm, gắn cờ
suy luận và nêu trong kết quả. Độ trễ này **không khắc phục revision bias**: số
được sửa sau này không được gán lại ngày công bố ban đầu. Dữ liệu tải hiện tại mà
không có vintage gốc không đủ điều kiện backtest point-in-time nghiêm ngặt.

**Làm mới tăng dần (`sources-1.4.1`).** Mỗi mã, mỗi lần làm mới:
- Giá: chỉ tải lại từ phiên cuối đã lưu; backfill cũ chỉ thực hiện một lần nếu cần.
- Tin: cửa sổ 30 ngày, khử trùng và ghi trạng thái kiểm tra để phân biệt `NO_NEWS` với lỗi nguồn.
- BCTC: kiểm tra cả KQKD, cân đối, lưu chuyển tiền và tỷ số; mỗi phản hồi nguồn chứa quý/năm,
  nên bốn request kiểm tra tám chữ ký `(kỳ mới nhất, SHA-256)`.
- Chỉ ánh xạ/tạo bản ghi mới cho bảng có kỳ mới, hash đổi hoặc chưa có cache. Dùng lại chính
  phản hồi kiểm tra, không tải lần thứ hai. Sửa đổi trong ngày vẫn được phát hiện, không bị
  cache 24 giờ che khuất. Không tải lại toàn bộ chỉ vì đã qua 7 ngày.
- Chỉ ghi nhận chữ ký mới của bảng thay đổi sau khi lưu thành công. Lỗi lưu/ánh xạ sẽ được
  thử lại ở lần kế tiếp; không đánh dấu nhầm "không đổi".
- Không kiểm tra được (nguồn lỗi/timeout): áp quy tắc cache trong ngày, không ép tải lại
  8 bảng. Đã gặp khi VCI timeout: ép tải làm một mã mất vài phút mà không có dữ liệu (test
  `test_failed_probe_keeps_the_same_day_cache_instead_of_forcing_downloads`).
- **Giới hạn nguồn:** VCI chưa cung cấp metadata revision/ETag đáng tin cậy; kiểm tra hash
  vẫn cần nhận JSON thô. "Tăng dần" ở đây giảm request trùng, ánh xạ và ghi DB, không phải
  khẳng định không truyền byte BCTC nào qua mạng.
- Phiên SDK dùng lại theo mã; class SDK và danh sách loại công ty dùng lại trong tiến trình.
  Bản cũ tạo class mỗi mã, nên mô tả "ICB chỉ một lần" chưa đúng; đã sửa bằng cache class.
- Mỗi bảng có bản ghi thăm dò riêng (kỳ, hash, thời điểm). Output hai lần làm mới thật được
  lưu nội bộ tại `data/reviews/stage4-ops.json` bằng `python -m scripts.stage4_verify`.

**Thời gian làm mới tách theo loại request** (12/10/2026, 30 mã, không mã nào có kỳ mới; cộng
thời gian từng bước của 3 lần làm mới đã lưu trong bảng `jobs`; đo lại bằng
`python -m scripts.refresh_profile`):

| Bước | Request/mã | Lần 1 / 2 / 3 (giây) | Tỷ trọng |
|---|---|---|---|
| Kiểm tra kỳ báo cáo (4 phản hồi → 8 bảng) | 4 | 153,8 / 150,5 / 152,2 | ~68% |
| Tin | 1 | 33,5 / 36,6 / 32,5 | ~15% |
| Giá | 1 | 29,6 / 25,2 / 25,7 | ~12% |
| Kiểm tra chất lượng (SQLite, không gọi mạng) | 0 | 10,4 / 8,8 / 12,0 | ~5% |
| Tải BCTC (chỉ bảng đổi; lần này không bảng nào) | 0 | 0,2 / 0,2 / 0,2 | 0% |
| **Tổng** | **~6** | **229 / 223 / 227** | |

- Khoảng 180 request mỗi lần, giãn cách 1,2 giây (tối đa 50/phút, dưới hạn mức Community
  60/phút) → **sàn khoảng 216 giây** chỉ do giới hạn tốc độ. Muốn nhanh hơn phải **bớt
  request**, không phải bớt chờ.
- **Không gom được thành 1 request cho cả rổ:** VCI không có endpoint BCTC/tỷ số nhiều mã;
  endpoint GraphQL mà vnstock 4.0.9 còn khai báo (không dùng) trả thân rỗng khi thử 1 lần
  ngày 12/10/2026.
- **Chế độ "lính canh" (`sources-1.6.0`, tùy chọn, mặc định tắt):**
  `financial_full_check_hours: N`.
  - Trong N giờ sau một lần kiểm tra đủ 8 bảng, mỗi mã chỉ kiểm tra bảng tỷ số
    (1 request). Bảng này tính từ cả ba báo cáo nên đổi khi có kỳ mới.
  - Nếu bảng tỷ số đổi → kiểm tra đủ 3 bảng còn lại và chỉ tải bảng đổi.
  - Đo thật với N = 12: **121,7 giây** (kiểm tra kỳ 44,6 s; tin 35,4 s; giá 32,1 s;
    chất lượng 8,8 s), 30/30 mã ở chế độ lính canh, 0 lỗi
    (`data/reviews/refresh-profile-20261012-144900.json`).
  - Đổi lại: một sửa đổi chỉ nằm ở BCTC mà không làm đổi bảng tỷ số sẽ được phát hiện muộn
    tới N giờ, ở lần kiểm tra đủ kế tiếp (test
    `test_sentinel_trade_off_is_bounded_by_the_full_check_window`).
  - Mặc định `0` (kiểm tra đủ mỗi lần), để giữ đảm bảo "sửa đổi trong ngày vẫn được phát
    hiện" mà test `test_same_day_balance_revision_refreshes_only_changed_statement` bảo vệ.
    Việc bật là quyết định của người dùng (đánh đổi tốc độ lấy độ trễ phát hiện sửa đổi).
- Gói tài trợ vnstock có hạn mức cao hơn: chỉ cần giảm `request_interval_seconds` tương ứng;
  số request không đổi.

`fetched_at` là ngày tải, không phải mặc định ngày công bố. Nguồn lịch sử có bằng
chứng ngày công bố/vintage có thể tải hôm nay nhưng vẫn xác lập `available_at`
trong quá khứ; nếu không có bằng chứng, không tự lùi thời điểm biết dữ liệu.

**Rổ VN30 có hai loại căn cứ, không trộn lẫn** (`backend/app/data/universe.py`):

| Nhãn | Nguồn | Dùng cho ngày nào |
|---|---|---|
| `OBSERVED_SNAPSHOT` | danh sách lấy từ nguồn trong ngày (bảng `vn30_observations`) | **đúng ngày quan sát** |
| `VERIFIED_HISTORY` | dựng ngược từ lần quan sát mới nhất qua `vn30_changes.csv` (chuỗi kỳ rà soát verified, không hở quá 200 ngày) | khoảng `verified_from → verified_to` |

- Mỗi lần cập nhật rổ tạo một `OBSERVED_SNAPSHOT` cho đúng ngày đó và **giữ các ngày cũ**:
  quan sát 12/10 không làm mất hiệu lực lần chạy 10/10.
- Quan sát lại cùng ngày chỉ thay ảnh chụp của ngày đó.
- Ngày nằm giữa hai lần quan sát, hoặc sau lần quan sát cuối, **bị từ chối**
  (`MEMBERSHIP_UNVERIFIED`), trừ khi thuộc `VERIFIED_HISTORY`. Không bao giờ suy rổ quá khứ
  hay tương lai từ một ảnh chụp.
- Mỗi lần chạy lưu căn cứ rổ (`membership.basis`, `day`, `source`) để truy vết; UI hiển thị
  nhãn này.
- Ba ngày 09, 10 và 12/10/2026 được nạp từ file `data/universe-YYYY-MM-DD.json`, do lần tải
  thành công trong chính ngày đó ghi ra (`python -m scripts.vn30 import-observations`).
- **Backtest (giai đoạn 7) chỉ dùng `VERIFIED_HISTORY` hoặc đúng ngày quan sát**. Thiếu
  căn cứ thì từ chối; nếu thêm chế độ fixed-universe minh họa, phải đặt tên riêng và cảnh
  báo survivorship bias, không thay default.

## Backtest walk-forward — Giai đoạn 7, backtest-2.0.0

Engine nạp đầu vào một lần, đóng transaction SQLite rồi tính FA/TA theo từng kỳ.
FA dùng bộ chỉ tiêu/trọng số tĩnh theo ngành và peer của kỳ đó; không dùng thứ hạng hôm nay.
Mã thuộc lịch sử đã xác minh nhưng không còn trong lựa chọn hiện tại vẫn được nạp;
thiếu lịch sử của mã đó thì từ chối, không âm thầm bỏ để chỉ giữ các mã sống sót.
Rổ quan sát chỉ dùng đúng ngày; các khoảng trống không được nối thành kỳ giả.

Panel giữ ngày tín hiệu, phiên thực thi, phiên thực thi kỳ sau, known_at, căn cứ rổ,
FA khi bật/tắt chặn, TA, thanh khoản và lợi suất kỳ sau. BCTC phải có vintage/ngày công
bố được xác minh; revision null không được phục hồi bằng giá trị cũ. Giá dùng để
khớp là raw VND; phân tích dùng giá điều chỉnh đã xác minh. Không backtest NEWS.

Ba ablation cố định FA-only / TA-only / FA+TA được so sánh ở cả hai chế độ chặn.
FA+TA dùng 56,25%/43,75%, là chế độ riêng, không sửa công thức chuẩn 45/35/20.
So sánh dùng cùng cohort hoàn chỉnh FA/TA, không phân bổ lại trọng số theo mã thiếu.
IC là Spearman với average ranks khi đồng điểm; IC không xác định khi điểm/lợi suất
không có biến thiên. Phân vị chia năm nhóm nếu >=10 mã, ba nhóm nếu nhỏ hơn, tie
trong nhóm phân vị có thứ tự mã ổn định. Ngưỡng số nhóm là quy ước thiết kế.

Chia 70% đầu / 30% cuối theo kỳ, tối thiểu 12 kỳ train. Trước mỗi tín hiệu test,
chỉ các nhãn train đã kết thúc (`next_execution_date <= signal_date`) mới được dùng.
Kỳ ngay trước test thường chưa kết thúc nên bị loại khỏi train. Chọn bật/tắt bằng
IC trung bình train, hòa thì chọn bật; giữ nguyên trọng số và ngưỡng. Train mở rộng
ở kỳ tiếp theo, chỉ thêm kết quả đã kết thúc. Lợi suất/IC của kỳ test hiện tại không
được dùng để chọn chế độ hoặc chọn mã. So sánh toàn kỳ chỉ là chẩn đoán, không phải
đầu vào lựa chọn test. Mặc định chặn biên trong scoring chưa được chốt từ SYNTHETIC.

Thanh khoản: trung bình close raw × volume của 20 phiên đã biết tại tín hiệu >= ngưỡng
VND trong data_requirements. Participation khớp mở cửa dùng volume phiên trước,
không dùng volume cuối ngày chưa biết. Thiếu/null metric không thành 0; thiếu mã
hợp lệ cho top N trả UNAVAILABLE, có lý do, không có số lợi suất hay đường vốn.

NAV đánh dấu close theo phiên, lợi suất IC là adjusted open-to-open của hai phiên
khớp. CAGR dùng annual_sessions; Sharpe dùng lợi suất phiên trừ lãi suất phi rủi ro
quy đổi; max drawdown so với đỉnh NAV; turnover là tổng giá trị hai chiều/ NAV bình
quân. Benchmark fallback là danh mục đều các mã đủ điều kiện tái cân bằng cùng kỳ,
có cùng phí/thuế/lô/T+2, ghi rõ không phải chỉ số VN30. Không tạo chuỗi chỉ số giả.

SYNTHETIC tạo 30 mã SIMxx, giá và volume VND tổng hợp, lịch business-day nhân tạo
(không phải lịch HOSE), seed cố định. Một mã thiếu thanh khoản, một mã vào rổ muộn.
Kiểm tra quan hệ biết trước và nhiễu độc lập, phí làm giảm lợi suất, tính lặp lại
và hiệu năng. FA/TA của fixture là predictor tổng hợp, không phải BCTC giả.
Mọi output ghi “kiểm tra cơ chế, không phải bằng chứng hiệu quả”. Kết quả thật
vẫn từ chối nếu thiếu rổ/vintage/điều chỉnh/lịch chính thức; không tự chuyển demo.

Chạy và tái tạo: `python -m scripts.backtest --synthetic --pdf` và
`python -m scripts.backtest --synthetic --relation random --output data/reviews/backtest-random.json`.
JSON/PDF chỉ dùng nội bộ trong các thư mục đã ignore. Mỗi kết quả lưu config/hash
đầu vào/seed, các fold train/test, lựa chọn chặn và lý do loại mã.

`S_full` dùng công thức chuẩn, chỉ khả dụng nếu có tin quá khứ được xác minh.
`S_ex_news` là chế độ riêng: FA=0.5625, TA=0.4375, không gọi là công thức chuẩn.
Không tự chuyển chế độ sau lỗi nguồn mà không ghi nhận lựa chọn và lý do.

Tín hiệu sau đóng cửa phiên t, thực thi mở cửa phiên t+1. Chỉ sử dụng phiên thực
của sở giao dịch, không thay bằng ngày làm việc hành chính. Lô 100, T+2 phiên,
phí mua/bán 0.15% mỗi chiều, thuế bán 0.1%, slippage 0.1%; tất cả có config riêng.
T+2 là mô hình bảo thủ theo phiên; lịch/giờ settlement chính xác và các mức phí
là tham số mô phỏng cần đối chiếu khi dùng, không phải khẳng định quy định mới nhất.

Chọn top-3, trọng số mục tiêu đều, nhưng trọng số thực tế có thể lệch do tiền dư,
lô, chưa đủ settlement, biên độ hoặc thanh khoản. Giá khớp dùng raw OHLC thực,
không dùng adjusted close làm giá mua. Lợi suất cần corporate actions/cổ tức được
xác minh: cổ phiếu chia tách, quyền mua và tiền cổ tức phải xử lý riêng, tránh
tính hai lần khi dùng series adjusted. Thiếu bằng chứng điều chỉnh phải từ chối
strict backtest; không dùng dữ liệu giá thô để báo total return như đã điều chỉnh.

Giới hạn giá dùng giá tham chiếu và ngày sự kiện nếu lấy được, không mặc định
so với close hôm trước vì ngày không hưởng quyền có thể thay giá tham chiếu.
Phát hiện nhảy giá >7% là cờ cần kiểm tra, không tự sửa/bỏ dòng dữ liệu.

Benchmark cần chuỗi thật VN30/VNINDEX cùng thời gian, baseline mua giữ đều và
random top-N nhiều lần với seed cố định. Thiếu benchmark: ghi unavailable, không
vẽ đường vốn giả. IC Spearman dùng score tại t và lợi suất kỳ sau, không kết hợp
điểm đã biết tương lai. Tertile/top-bottom hợp lý hơn quintile cho 6 mã.

Lưu config/hash dữ liệu/IDs đầu vào/seed/version thư viện. Chia out-of-sample hoặc
walk-forward, không tối ưu công thức 45/35/20. Với <10 mã hoặc ít kỳ, mọi kết quả
mang tính minh họa; không khẳng định có ý nghĩa thống kê hay chắc chắn có lãi.
