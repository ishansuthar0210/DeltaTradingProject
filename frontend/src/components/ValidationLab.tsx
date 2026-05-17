/**
 * ValidationLab — Modal overlay for testing custom price inputs against the agent pipeline.
 */

import { useState } from 'react';

const API_BASE = '/api';
const WATCHLIST = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA'];

interface ValidationLabProps {
  isOpen: boolean;
  onClose: () => void;
}

interface TestResult {
  ticker: string;
  custom_price: number;
  trade_signal: Record<string, unknown>;
  agent_outputs: Record<string, Record<string, unknown>>;
}

export default function ValidationLab({ isOpen, onClose }: ValidationLabProps) {
  const [ticker, setTicker] = useState('AAPL');
  const [price, setPrice] = useState('');
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<TestResult | null>(null);
  const [error, setError] = useState('');

  if (!isOpen) return null;

  const runTest = async () => {
    const p = parseFloat(price);
    if (!p || p <= 0) { setError('Enter a valid price'); return; }

    setLoading(true);
    setError('');
    setResult(null);

    try {
      const res = await fetch(`${API_BASE}/test-signal`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker, custom_price: p }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      setResult(data);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  };

  const signal = result?.trade_signal as Record<string, unknown> | undefined;
  const outputs = result?.agent_outputs || {};

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-content" onClick={(e) => e.stopPropagation()} style={{ position: 'relative' }}>
        <button className="modal-close" onClick={onClose}>✕</button>
        <div className="modal-title">🧪 Validation & Testing Lab</div>

        <div className="lab-form">
          <div>
            <div className="lab-input-label">Ticker</div>
            <select className="lab-input" value={ticker} onChange={(e) => setTicker(e.target.value)} style={{ width: '100%' }}>
              {WATCHLIST.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div>
            <div className="lab-input-label">Custom Price ($)</div>
            <input
              className="lab-input"
              type="number"
              step="0.01"
              placeholder="e.g. 185.50"
              value={price}
              onChange={(e) => setPrice(e.target.value)}
              onKeyDown={(e) => e.key === 'Enter' && runTest()}
              style={{ width: '100%' }}
            />
          </div>
          <button className="btn-primary" onClick={runTest} disabled={loading} style={{ width: '100%' }}>
            {loading ? <><span className="spinner" style={{ width: 14, height: 14, marginRight: 8 }} /> Testing...</> : '⚡ Test Signal'}
          </button>
        </div>

        {error && <div style={{ color: 'var(--accent-red)', fontSize: '0.8rem', marginTop: 'var(--space-md)' }}>{error}</div>}

        {result && signal && (
          <div className="lab-result">
            <div style={{ marginBottom: 'var(--space-sm)', fontWeight: 600, fontSize: '0.85rem' }}>
              Agent Decision at ${result.custom_price.toFixed(2)}
            </div>
            <div className="lab-result-row">
              <span style={{ color: 'var(--text-muted)' }}>Action</span>
              <span className={`signal-badge ${String(signal.action) === 'BUY' ? 'signal-buy' : String(signal.action) === 'SELL' ? 'signal-sell' : 'signal-hold'}`}>
                {String(signal.action || 'HOLD')}
              </span>
            </div>
            <div className="lab-result-row">
              <span style={{ color: 'var(--text-muted)' }}>Confidence</span>
              <span>{((Number(signal.confidence) || 0) * 100).toFixed(1)}%</span>
            </div>
            <div className="lab-result-row">
              <span style={{ color: 'var(--text-muted)' }}>Quantity</span>
              <span>{String(signal.quantity || 0)} shares</span>
            </div>
            <div className="lab-result-row">
              <span style={{ color: 'var(--text-muted)' }}>Stop Loss</span>
              <span>${Number(signal.stop_loss || 0).toFixed(2)}</span>
            </div>
            <div className="lab-result-row">
              <span style={{ color: 'var(--text-muted)' }}>Take Profit</span>
              <span>${Number(signal.take_profit || 0).toFixed(2)}</span>
            </div>
            {(() => {
              const ed = String((outputs.portfolio as Record<string, unknown>)?.executive_decision ?? '');
              return ed ? (
                <div style={{ marginTop: 'var(--space-sm)', fontSize: '0.75rem', color: 'var(--text-secondary)', fontStyle: 'italic' }}>
                  {ed}
                </div>
              ) : null;
            })()}
          </div>
        )}
      </div>
    </div>
  );
}
