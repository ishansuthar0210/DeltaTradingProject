/**
 * EquityCurve — Real-time portfolio value line chart using Recharts.
 */

import { useMemo } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';

interface EquityCurveProps {
  data: Array<{
    timestamp: string;
    total_value: number;
    cash: number;
    pnl_pct: number;
  }>;
}

export default function EquityCurve({ data }: EquityCurveProps) {
  const chartData = useMemo(() => {
    if (data.length === 0) {
      // Generate demo data when no real data exists
      const demo = [];
      let value = 100000;
      for (let i = 0; i < 30; i++) {
        value += (Math.random() - 0.47) * 800;
        demo.push({
          label: `Day ${i + 1}`,
          value: Math.round(value * 100) / 100,
          pnl: Math.round((value - 100000) * 100) / 100,
        });
      }
      return demo;
    }

    return data.map((point) => ({
      label: new Date(point.timestamp).toLocaleDateString('en-US', {
        month: 'short',
        day: 'numeric',
      }),
      value: point.total_value,
      pnl: point.pnl_pct,
    }));
  }, [data]);

  const isPositive =
    chartData.length > 0 &&
    chartData[chartData.length - 1].value >= chartData[0].value;

  const gradientId = isPositive ? 'greenGradient' : 'redGradient';

  return (
    <div className="fade-in">
      <div className="card-header">
        <span className="card-title">📈 Equity Curve</span>
        {chartData.length > 0 && (
          <span className={`card-badge ${isPositive ? 'badge-green' : 'badge-red'}`}>
            {isPositive ? '▲' : '▼'}{' '}
            {Math.abs(
              chartData[chartData.length - 1].value - chartData[0].value
            ).toLocaleString('en-US', { style: 'currency', currency: 'USD' })}
          </span>
        )}
      </div>

      <ResponsiveContainer width="100%" height={300}>
        <AreaChart data={chartData} margin={{ top: 5, right: 20, bottom: 5, left: 10 }}>
          <defs>
            <linearGradient id="greenGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="hsl(145, 70%, 50%)" stopOpacity={0.3} />
              <stop offset="100%" stopColor="hsl(145, 70%, 50%)" stopOpacity={0.02} />
            </linearGradient>
            <linearGradient id="redGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="hsl(0, 75%, 58%)" stopOpacity={0.3} />
              <stop offset="100%" stopColor="hsl(0, 75%, 58%)" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="hsla(225, 15%, 25%, 0.3)" />
          <XAxis
            dataKey="label"
            stroke="hsl(220, 10%, 40%)"
            tick={{ fontSize: 11, fill: 'hsl(220, 10%, 50%)' }}
            axisLine={false}
            tickLine={false}
          />
          <YAxis
            stroke="hsl(220, 10%, 40%)"
            tick={{ fontSize: 11, fill: 'hsl(220, 10%, 50%)' }}
            axisLine={false}
            tickLine={false}
            tickFormatter={(v: number) => `$${(v / 1000).toFixed(0)}k`}
          />
          <Tooltip
            contentStyle={{
              background: 'hsl(225, 20%, 13%)',
              border: '1px solid hsla(225, 30%, 40%, 0.25)',
              borderRadius: '10px',
              fontSize: '0.78rem',
              fontFamily: "'JetBrains Mono', monospace",
            }}
            labelStyle={{ color: 'hsl(220, 10%, 60%)' }}
            formatter={(value: number) => [
              `$${value.toLocaleString('en-US', { minimumFractionDigits: 2 })}`,
              'Portfolio Value',
            ]}
          />
          <Area
            type="monotone"
            dataKey="value"
            stroke={isPositive ? 'hsl(145, 70%, 50%)' : 'hsl(0, 75%, 58%)'}
            strokeWidth={2}
            fill={`url(#${gradientId})`}
            dot={false}
            activeDot={{
              r: 4,
              fill: isPositive ? 'hsl(145, 70%, 50%)' : 'hsl(0, 75%, 58%)',
              stroke: 'hsl(225, 20%, 13%)',
              strokeWidth: 2,
            }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
