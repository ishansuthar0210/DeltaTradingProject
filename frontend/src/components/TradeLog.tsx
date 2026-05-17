/**
 * TradeLog — Trade Journal with search and agent reasoning column.
 */

import { useState, useMemo } from 'react';

interface Trade {
  trade_id: string;
  ticker: string;
  action: string;
  filled_quantity: number;
  fill_price: number;
  slippage: number;
  commission: number;
  total_cost: number;
  timestamp: string;
  success: boolean;
  message: string;
  agent_reasoning?: string;
  impact_headline?: string;
  trade_source?: string;
}

interface TradeLogProps {
  trades: Trade[];
}

export default function TradeLog({ trades }: TradeLogProps) {
  const [search, setSearch] = useState('');

  const filtered = useMemo(() => {
    if (!search.trim()) return trades;
    const q = search.toLowerCase();
    return trades.filter(
      (t) =>
        t.ticker?.toLowerCase().includes(q) ||
        t.action?.toLowerCase().includes(q) ||
        t.message?.toLowerCase().includes(q) ||
        t.agent_reasoning?.toLowerCase().includes(q) ||
        t.impact_headline?.toLowerCase().includes(q)
    );
  }, [trades, search]);

  return (
    <div className="card trade-log fade-in fade-in-delay-5">
      <div className="card-header">
        <span className="card-title">📋 Trade Journal</span>
        <div className="journal-search">
          <input
            className="journal-search-input"
            type="text"
            placeholder="Search trades..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            id="trade-search"
          />
          <span className="card-badge badge-blue">{filtered.length} trades</span>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">
          <div className="empty-state-icon">📊</div>
          <div className="empty-state-text">
            {search ? 'No trades match your search.' : 'No trades yet. Run the pipeline to start trading.'}
          </div>
        </div>
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table className="trade-table" id="trade-log-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Ticker</th>
                <th>Action</th>
                <th>Source</th>
                <th>Qty</th>
                <th>Price</th>
                <th>Total</th>
                <th>Status</th>
                <th>Agent Reasoning</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((trade, i) => (
                <tr key={trade.trade_id || i}>
                  <td>
                    {trade.timestamp
                      ? new Date(trade.timestamp).toLocaleString('en-US', {
                          month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
                        })
                      : '—'}
                  </td>
                  <td style={{ fontWeight: 600 }}>{trade.ticker}</td>
                  <td>
                    <span className={trade.action === 'BUY' ? 'action-buy' : trade.action === 'SELL' ? 'action-sell' : 'action-hold'}>
                      {trade.action}
                    </span>
                  </td>
                  <td>
                    <span className={trade.trade_source === 'MANUAL' ? 'source-manual' : 'source-ai'}>
                      {trade.trade_source === 'MANUAL' ? '👤 Manual' : '🤖 AI'}
                    </span>
                  </td>
                  <td>{trade.filled_quantity}</td>
                  <td>${trade.fill_price?.toFixed(2) ?? '—'}</td>
                  <td style={{ fontWeight: 600 }}>
                    ${trade.total_cost?.toLocaleString('en-US', { minimumFractionDigits: 2 }) ?? '—'}
                  </td>
                  <td>
                    <span className={`card-badge ${trade.success ? 'badge-green' : 'badge-red'}`}>
                      {trade.success ? '✓ Filled' : '✗ Failed'}
                    </span>
                  </td>
                  <td className="td-reasoning">
                    {trade.agent_reasoning || trade.message || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
