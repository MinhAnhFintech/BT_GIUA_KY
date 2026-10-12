// Candles + moving averages, volume, RSI and MACD in four panes. Every point comes from
// GET /api/stocks/{symbol}/prices?indicators=true (series computed by the scoring code).
import { useEffect, useRef } from 'react';
import {
  CandlestickSeries,
  ColorType,
  createChart,
  HistogramSeries,
  LineSeries,
  type IChartApi,
  type Time,
} from 'lightweight-charts';
import type { Prices } from '../api/client';
import { day, int, num } from '../lib/format';
import { TableWrap } from './ui';

type Bar = { time: string; open: number; high: number; low: number; close: number; volume: number | null };
type Point = { time: string; value: number };

const COLORS = {
  up: '#127a4b',
  down: '#c23b32',
  ma: ['#1d5fd1', '#b26a00', '#6b3fa0'],
  rsi: '#1d5fd1',
  macd: '#1d5fd1',
  signal: '#b26a00',
  grid: '#e7ebf0',
  text: '#3b4656',
};

function bars(prices: Prices): Bar[] {
  return (prices.bars as Record<string, unknown>[])
    .filter((b) => [b.open, b.high, b.low, b.close].every((v) => typeof v === 'number'))
    .map((b) => ({
      time: String(b.time).slice(0, 10),
      open: b.open as number,
      high: b.high as number,
      low: b.low as number,
      close: b.close as number,
      volume: typeof b.volume === 'number' ? b.volume : null,
    }));
}

export function PriceChart({ prices }: { prices: Prices }) {
  const host = useRef<HTMLDivElement>(null);
  const data = bars(prices);
  const indicators = (prices.indicators ?? {}) as { params?: { ma_windows?: number[]; rsi_window?: number }; series?: Record<string, Point[]> };
  const series = indicators.series ?? {};
  const maWindows = indicators.params?.ma_windows ?? [];
  const rsiKey = `rsi${indicators.params?.rsi_window ?? ''}`;

  useEffect(() => {
    if (!host.current || !data.length) return;
    const chart: IChartApi = createChart(host.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: '#ffffff' },
        textColor: COLORS.text,
        fontFamily: 'Be Vietnam Pro, system-ui, sans-serif',
        panes: { separatorColor: COLORS.grid },
      },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      localization: { locale: 'vi-VN', priceFormatter: (p: number) => num(p, 2) },
      timeScale: { borderColor: COLORS.grid },
      rightPriceScale: { borderColor: COLORS.grid },
    });
    const t = (s: string) => s as Time;
    chart
      .addSeries(CandlestickSeries, { upColor: COLORS.up, downColor: COLORS.down, wickUpColor: COLORS.up, wickDownColor: COLORS.down, borderVisible: false })
      .setData(data.map((b) => ({ time: t(b.time), open: b.open, high: b.high, low: b.low, close: b.close })));
    maWindows.forEach((w, i) => {
      const points = series[`ma${w}`] ?? [];
      chart
        .addSeries(LineSeries, { color: COLORS.ma[i % COLORS.ma.length], lineWidth: 1, priceLineVisible: false, lastValueVisible: false, title: `MA${w}` })
        .setData(points.map((p) => ({ time: t(p.time), value: p.value })));
    });
    chart
      .addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false, title: 'KL' }, 1)
      .setData(data.filter(b=>b.volume!==null).map((b) => ({ time: t(b.time), value: b.volume as number, color: b.close >= b.open ? '#9fd3b8' : '#efb1ab' })));
    chart
      .addSeries(LineSeries, { color: COLORS.rsi, lineWidth: 1, priceLineVisible: false, title: 'RSI' }, 2)
      .setData((series[rsiKey] ?? []).map((p) => ({ time: t(p.time), value: p.value })));
    chart
      .addSeries(HistogramSeries, { priceLineVisible: false, title: 'Histogram' }, 3)
      .setData((series.macd_histogram ?? []).map((p) => ({ time: t(p.time), value: p.value, color: p.value >= 0 ? '#9fd3b8' : '#efb1ab' })));
    chart
      .addSeries(LineSeries, { color: COLORS.macd, lineWidth: 1, priceLineVisible: false, title: 'MACD' }, 3)
      .setData((series.macd ?? []).map((p) => ({ time: t(p.time), value: p.value })));
    chart
      .addSeries(LineSeries, { color: COLORS.signal, lineWidth: 1, priceLineVisible: false, title: 'Tín hiệu' }, 3)
      .setData((series.macd_signal ?? []).map((p) => ({ time: t(p.time), value: p.value })));
    // Relative pane sizes (price, volume, RSI, MACD); applied after autoSize lays out.
    const panes = chart.panes();
    [5, 1.6, 1.6, 2].forEach((factor, i) => panes[i]?.setStretchFactor(factor));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [prices]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!data.length) return <p className="muted">Không có phiên giá nào trước mốc cắt.</p>;
  const last = data[data.length - 1];
  const lastOf = (key: string) => (series[key] ?? []).at(-1)?.value;
  return (
    <figure className="chart" aria-label={`Biểu đồ nến ${prices.symbol} từ ${day(data[0].time)} đến ${day(last.time)}, kèm MA, khối lượng, RSI và MACD`}>
      <div ref={host} className="chart-host" />
      <figcaption className="small muted">
        {data.length} phiên, đơn vị giá {prices.price_unit}, khối lượng {prices.volume_unit}. Phiên cuối {day(last.time)}: đóng cửa{' '}
        {num(last.close, 2)}; {maWindows.map((w) => `MA${w} ${num(lastOf(`ma${w}`), 2)}`).join(', ')}; RSI {num(lastOf(rsiKey), 1)}; MACD{' '}
        {num(lastOf('macd'), 3)} / tín hiệu {num(lastOf('macd_signal'), 3)}. Nguồn {prices.source}; chỉ báo tính bằng mã chấm điểm của hệ
        thống. Biểu đồ: TradingView Lightweight Charts.
      </figcaption>
      <details>
        <summary>Bảng số liệu 20 phiên gần nhất</summary>
        <TableWrap label="Số liệu giá 20 phiên gần nhất">
          <table className="table compact">
            <thead>
              <tr>
                <th scope="col">Phiên</th>
                <th scope="col" className="num">Mở</th>
                <th scope="col" className="num">Cao</th>
                <th scope="col" className="num">Thấp</th>
                <th scope="col" className="num">Đóng</th>
                <th scope="col" className="num">Khối lượng</th>
              </tr>
            </thead>
            <tbody>
              {data.slice(-20).reverse().map((b) => (
                <tr key={b.time}>
                  <th scope="row">{day(b.time)}</th>
                  <td className="num">{num(b.open, 2)}</td>
                  <td className="num">{num(b.high, 2)}</td>
                  <td className="num">{num(b.low, 2)}</td>
                  <td className="num">{num(b.close, 2)}</td>
                  <td className="num">{int(b.volume)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableWrap>
      </details>
    </figure>
  );
}
