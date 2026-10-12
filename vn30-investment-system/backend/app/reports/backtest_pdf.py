"""Render only stored backtest results; no recomputation or synthetic market claims."""

from __future__ import annotations


def backtest_section(result, para, table, image, number, cm):
    para("Kiểm định walk-forward", "Heading2")
    para(result.get("label", "Dữ liệu thật: chỉ replay đầu vào lịch sử đã xác minh"))
    para(f"Trạng thái: {result.get('status', '—')}; chế độ: {result.get('mode', '—')}")
    para(f"Khoảng: {result.get('start_date', '—')} → {result.get('end_date', '—')}")
    para(
        f"Config hash: {result.get('config_hash', '—')}; data hash: {result.get('data_hash', '—')}"
    )
    cfg = result.get("config_snapshot", {}).get("effective_backtest", {})
    para(f"Phiên bản: {cfg.get('version', '—')}; seed: {result.get('seed', '—')}")
    para("Không backtest NEWS. FA/TA là chế độ riêng; không thay công thức điểm chuẩn.")
    para("Tín hiệu sau đóng cửa; khớp mở cửa phiên kế tiếp. Đơn vị vốn: VND.")
    para("CAGR, lợi suất và drawdown là tỷ lệ: 0,10 = 10%; IC/Sharpe không có đơn vị.")
    para(
        "Phí môi giới, thuế bán và trượt giá: "
        + "; ".join(
            f"{k}=" + f"{cfg[k] * 100:.2f}".replace(".", ",") + "%"
            if cfg.get(k) is not None
            else f"{k}=—"
            for k in ("buy_fee", "sell_fee", "sell_tax", "slippage")
        )
    )
    split = result.get("split", {})
    para(
        f"Train/test: {split.get('total_periods', '—')} kỳ; test từ "
        f"{split.get('test_start', '—')}; {split.get('test_periods', '—')} kỳ test."
    )
    para("Chọn on/off chỉ bằng IC của kỳ train đã kết thúc trước ngày tín hiệu test.")
    rows = [["Biến thể", "IC", "IC test", "CAGR test", "Sharpe test", "Drawdown test"]]
    for name, row in result.get("comparisons", {}).items():
        metrics = row.get("oos_metrics") or {}
        rows.append(
            [
                name,
                number(row.get("mean_ic")),
                number(row.get("oos_mean_ic")),
                number(metrics.get("cagr")),
                number(metrics.get("sharpe")),
                number(metrics.get("max_drawdown")),
            ]
        )
    if len(rows) > 1:
        table(rows, [3 * cm] * 6)
    for key, value in (result.get("metrics") or {}).items():
        para(f"{key}: {number(value)}")
    benchmark = result.get("benchmarks", {}).get("equal_weight_eligible", {})
    para(benchmark.get("label", "Benchmark chỉ số chưa có dữ liệu đã xác minh"))
    curve = result.get("equity_curve", [])
    if curve:
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        figure = Figure(figsize=(8, 4))
        FigureCanvasAgg(figure)
        axes = figure.subplots(2, 1)
        axes[0].plot([p["equity"] for p in curve], label="Strategy OOS")
        if benchmark.get("equity_curve"):
            axes[0].plot([p["equity"] for p in benchmark["equity_curve"]], label="Equal weight")
        axes[0].set_ylabel("NAV (VND)")
        axes[0].legend()
        axes[1].plot([p["drawdown"] for p in curve])
        axes[1].set_ylabel("Drawdown")
        axes[1].set_xlabel("Session")
        figure.tight_layout()
        image(figure, "NAV và drawdown ngoài mẫu; nguồn và phạm vi theo nhãn báo cáo.")
    for reason in result.get("reasons", []) + result.get("limitations", []):
        para(reason)
