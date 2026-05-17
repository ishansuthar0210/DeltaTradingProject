/**
 * PriceChart — TradingView lightweight-charts v5 integration.
 * Accepts optional ohlcvData prop from pipeline (source of truth) or fetches from API.
 * refreshKey forces re-render after trades.
 */

import { useRef, useEffect, useState, useCallback } from 'react';
import { createChart, ColorType, CandlestickSeries, LineSeries, BarSeries, AreaSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi, SeriesType, CandlestickData, LineData, BarData, AreaData, Time } from 'lightweight-charts';

type ChartMode = 'Candlestick' | 'Line' | 'Bar' | 'Area';

interface Marker {
  time: number;
  position: string;
  color: string;
  shape: string;
  text: string;
}

interface PriceChartProps {
  ticker: string;
  ohlcvData?: Array<{ time: number; open: number; high: number; low: number; close: number; volume?: number }>;
  refreshKey?: number;
}

const API_BASE = '/api';

export default function PriceChart({ ticker, ohlcvData, refreshKey }: PriceChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [mode, setMode] = useState<ChartMode>('Candlestick');
  const [loading, setLoading] = useState(false);

  const fetchData = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/ohlcv/${ticker}`);
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    } finally {
      setLoading(false);
    }
  }, [ticker]);

  useEffect(() => {
    if (!containerRef.current) return;

    if (chartRef.current) {
      chartRef.current.remove();
      chartRef.current = null;
    }

    const chart = createChart(containerRef.current, {
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: 'hsl(220, 10%, 50%)',
        fontFamily: "'JetBrains Mono', monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: 'hsla(225, 15%, 25%, 0.2)' },
        horzLines: { color: 'hsla(225, 15%, 25%, 0.2)' },
      },
      crosshair: { mode: 0 },
      rightPriceScale: { borderColor: 'hsla(225, 15%, 25%, 0.3)' },
      timeScale: { borderColor: 'hsla(225, 15%, 25%, 0.3)', timeVisible: true },
      handleScroll: true,
      handleScale: true,
    });
    chartRef.current = chart;

    // Always fetch from API to get both candle data and markers
    fetchData().then((json) => {
      // Use ohlcvData prop (pipeline source of truth) if available, else API data
      const candles = (ohlcvData && ohlcvData.length > 0) ? ohlcvData : json?.data;
      const markers = json?.markers || [];

      if (!candles || candles.length === 0) return;

      if (mode === 'Candlestick') {
        const series = chart.addSeries(CandlestickSeries, {
          upColor: 'hsl(145, 70%, 50%)',
          downColor: 'hsl(0, 75%, 58%)',
          borderDownColor: 'hsl(0, 75%, 58%)',
          borderUpColor: 'hsl(145, 70%, 50%)',
          wickDownColor: 'hsl(0, 60%, 50%)',
          wickUpColor: 'hsl(145, 55%, 45%)',
        });
        series.setData(candles as CandlestickData<Time>[]);
        addMarkers(series, markers);
      } else if (mode === 'Bar') {
        const series = chart.addSeries(BarSeries, {
          upColor: 'hsl(145, 70%, 50%)',
          downColor: 'hsl(0, 75%, 58%)',
        });
        series.setData(candles as BarData<Time>[]);
        addMarkers(series, markers);
      } else if (mode === 'Area') {
        const series = chart.addSeries(AreaSeries, {
          lineColor: 'hsl(185, 90%, 55%)',
          topColor: 'hsla(185, 90%, 55%, 0.3)',
          bottomColor: 'hsla(185, 90%, 55%, 0.02)',
          lineWidth: 2,
        });
        const lineData = candles.map((d: { time: number; close: number }) => ({ time: d.time, value: d.close }));
        series.setData(lineData as AreaData<Time>[]);
      } else {
        const series = chart.addSeries(LineSeries, {
          color: 'hsl(185, 90%, 55%)',
          lineWidth: 2,
        });
        const lineData = candles.map((d: { time: number; close: number }) => ({ time: d.time, value: d.close }));
        series.setData(lineData as LineData<Time>[]);
      }

      chart.timeScale().fitContent();
    });

    const handleResize = () => {
      if (containerRef.current && chartRef.current) {
        chartRef.current.applyOptions({ width: containerRef.current.clientWidth });
      }
    };
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
      chart.remove();
      chartRef.current = null;
    };
  }, [ticker, mode, fetchData, ohlcvData, refreshKey]);

  function addMarkers(series: ISeriesApi<SeriesType>, markers?: Marker[]) {
    if (!markers || markers.length === 0) return;
    try {
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      (series as any).setMarkers(
        markers
          .sort((a, b) => a.time - b.time)
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          .map((m) => ({ ...m, time: m.time as any }))
      );
    } catch {
      // markers may fail
    }
  }

  const modes: ChartMode[] = ['Candlestick', 'Line', 'Bar', 'Area'];

  return (
    <div className="card price-chart fade-in fade-in-delay-2">
      <div className="card-header">
        <span className="card-title">📊 {ticker} Price Chart</span>
        <div className="chart-controls">
          {modes.map((m) => (
            <button key={m} className={`chart-mode-btn ${mode === m ? 'active' : ''}`} onClick={() => setMode(m)}>
              {m}
            </button>
          ))}
        </div>
      </div>
      {loading && (
        <div style={{ textAlign: 'center', padding: '1rem', color: 'var(--text-muted)', fontSize: '0.8rem' }}>
          <span className="spinner" style={{ marginRight: 8 }} /> Loading chart data...
        </div>
      )}
      <div ref={containerRef} className="chart-container" />
    </div>
  );
}
