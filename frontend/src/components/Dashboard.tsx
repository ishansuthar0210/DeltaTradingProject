/**
 * Dashboard — Main layout: Stats → PriceChart → Intelligence Grid → Master Summary → Sentiment + Equity → Trade Journal
 */

import { useState, useCallback, useEffect } from 'react';
import EquityCurve from './EquityCurve';
import TradeLog from './TradeLog';
import AgentStatus from './AgentStatus';
import PriceChart from './PriceChart';
import SentimentGauge from './SentimentGauge';
import ValidationLab from './ValidationLab';
import MasterSummary from './MasterSummary';
import { useWebSocket } from '../hooks/useWebSocket';
import logo from './DELTA_TRADING_LOGO(1).png';

const API_BASE = '/api';
const WS_URL = `ws://${window.location.hostname}:8000/ws`;
const WATCHLIST = ['AAPL', 'MSFT', 'GOOGL', 'AMZN', 'TSLA'];

interface PortfolioState {
  cash: number;
  positions: Record<string, unknown>;
  total_value: number;
  total_pnl: number;
  total_pnl_pct: number;
}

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

interface AgentOutputs {
  researcher?: { top_headline?: string; relevance_score?: number; article_count?: number; sentiment_score?: number; sentiment_label?: string };
  technical?: { rsi?: number; macd_signal?: string; bb_signal?: string; composite_signal?: string; composite_score?: number; latest_close?: number };
  risk?: { risk_summary?: string; position_size?: number; kelly_fraction?: number; risk_reward_ratio?: number };
  portfolio?: { executive_decision?: string; confidence?: number; action?: string };
}

export default function Dashboard() {
  const [selectedTicker, setSelectedTicker] = useState('AAPL');
  const [pipelineRunning, setPipelineRunning] = useState(false);
  const [manualTrading, setManualTrading] = useState(false);
  const [activeAgent, setActiveAgent] = useState('');
  const [iterations, setIterations] = useState(0);
  const [labOpen, setLabOpen] = useState(false);
  const [chartRefreshKey, setChartRefreshKey] = useState(0);
  const [portfolio, setPortfolio] = useState<PortfolioState>({
    cash: 100000, positions: {}, total_value: 100000, total_pnl: 0, total_pnl_pct: 0,
  });
  const [trades, setTrades] = useState<Trade[]>([]);
  const [equityCurve, setEquityCurve] = useState<Array<{ timestamp: string; total_value: number; cash: number; pnl_pct: number }>>([]);
  const [lastSignal, setLastSignal] = useState<Record<string, unknown> | null>(null);
  const [agentOutputs, setAgentOutputs] = useState<AgentOutputs>({});
  const [lastTradeAction, setLastTradeAction] = useState('');
  const [pipelineCandles, setPipelineCandles] = useState<Array<{ time: number; open: number; high: number; low: number; close: number }>>([]);

  const { isConnected, lastMessage } = useWebSocket(WS_URL);

  // Handle WebSocket messages
  useEffect(() => {
    if (!lastMessage) return;
    const { event, data } = lastMessage;

    switch (event) {
      case 'agent_status':
        setActiveAgent((data as { agent?: string }).agent || '');
        setPipelineRunning(true);
        break;
      case 'trade_executed': {
        const td = data as { trade_signal?: Record<string, unknown> };
        setLastSignal(td.trade_signal || null);
        if (td.trade_signal) {
          setLastTradeAction(String(td.trade_signal.action || ''));
        }
        fetchTrades();
        setChartRefreshKey((k) => k + 1);
        break;
      }
      case 'portfolio_update':
        if ((data as { portfolio?: PortfolioState }).portfolio) {
          setPortfolio((data as { portfolio: PortfolioState }).portfolio);
        }
        break;
      case 'pipeline_complete': {
        setPipelineRunning(false);
        setActiveAgent('');
        const pc = data as { iterations?: number; agent_outputs?: AgentOutputs; trade_signal?: Record<string, unknown> };
        setIterations(pc.iterations || 0);
        if (pc.agent_outputs) setAgentOutputs(pc.agent_outputs);
        if (pc.trade_signal) setLastSignal(pc.trade_signal);
        fetchEquityCurve();
        fetchTrades();
        setChartRefreshKey((k) => k + 1);
        break;
      }
      case 'error':
        setPipelineRunning(false);
        setActiveAgent('');
        break;
    }
  }, [lastMessage]);

  useEffect(() => { fetchPortfolio(); fetchTrades(); fetchEquityCurve(); }, []);

  const fetchPortfolio = async () => {
    try { const res = await fetch(`${API_BASE}/portfolio`); if (res.ok) setPortfolio(await res.json()); } catch { /* */ }
  };
  const fetchTrades = async () => {
    try { const res = await fetch(`${API_BASE}/trades?limit=50`); if (res.ok) { const d = await res.json(); setTrades(d.trades || []); } } catch { /* */ }
  };
  const fetchEquityCurve = async () => {
    try { const res = await fetch(`${API_BASE}/equity-curve`); if (res.ok) { const d = await res.json(); setEquityCurve(d.curve || []); } } catch { /* */ }
  };

  const runPipeline = useCallback(async () => {
    if (pipelineRunning || manualTrading) return;
    setPipelineRunning(true);
    setActiveAgent('researcher');
    setIterations(0);
    setAgentOutputs({});
    setLastTradeAction('');
    setPipelineCandles([]);

    try {
      const res = await fetch(`${API_BASE}/run-pipeline`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker: selectedTicker }),
      });
      if (res.ok) {
        const result = await res.json();
        setPortfolio(result.portfolio_state || portfolio);
        setIterations(result.iterations || 0);
        setLastSignal(result.trade_signal || null);
        if (result.agent_outputs) setAgentOutputs(result.agent_outputs);
        if (result.trade_signal?.action) setLastTradeAction(String(result.trade_signal.action));
        // Extract pipeline candles for chart source-of-truth
        const candles = result.ohlcv_data?.candles;
        if (candles && candles.length > 0) {
          setPipelineCandles(candles);
        }
      }
    } catch (err) {
      console.error('Pipeline error:', err);
    } finally {
      setPipelineRunning(false);
      setActiveAgent('');
      fetchTrades();
      fetchEquityCurve();
      setChartRefreshKey((k) => k + 1);
    }
  }, [selectedTicker, pipelineRunning, manualTrading, portfolio]);

  const executeManualTrade = useCallback(async (action: 'BUY' | 'SELL') => {
    if (pipelineRunning || manualTrading) return;
    setManualTrading(true);

    try {
      const res = await fetch(`${API_BASE}/manual-trade`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ticker: selectedTicker, action }),
      });
      if (res.ok) {
        const result = await res.json();
        if (result.portfolio) setPortfolio(result.portfolio);
        setLastTradeAction(`MANUAL ${action}`);
        fetchTrades();
        fetchEquityCurve();
        setChartRefreshKey((k) => k + 1);
      } else {
        const errText = await res.text();
        console.error('Manual trade failed:', errText);
      }
    } catch (err) {
      console.error('Manual trade error:', err);
    } finally {
      setManualTrading(false);
    }
  }, [selectedTicker, pipelineRunning, manualTrading]);

  const pnlClass = portfolio.total_pnl > 0 ? 'positive' : portfolio.total_pnl < 0 ? 'negative' : 'neutral';
  const sentScore = agentOutputs.researcher?.sentiment_score ?? 0;
  const sentLabel = agentOutputs.researcher?.sentiment_label ?? 'NEUTRAL';
  const articleCount = agentOutputs.researcher?.article_count ?? 0;
  const isBusy = pipelineRunning || manualTrading;

  return (
    <div className="app-container">
      {/* ── Header ─────────────────────────────────────────── */}
      <header className="header" id="app-header">
        <div className="header-brand">
          <div className="header-logo">
            <img 
              src={logo} 
              // alt="Delta Trading"
            />
          </div>
          <div>
            <div className="header-title">DELTA TRADING</div>
            <div className="header-subtitle">Multi-Agent Trading System</div>
          </div>
        </div>

        <div className="header-status">
          <div className="status-indicator">
            <div className={`status-dot ${isConnected ? 'connected' : 'disconnected'}`} />
            {isConnected ? 'Live' : 'Offline'}
          </div>

          <select className="ticker-select" id="ticker-selector" value={selectedTicker}
            onChange={(e) => setSelectedTicker(e.target.value)} disabled={isBusy}>
            {WATCHLIST.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>

          <button className="btn-primary" id="run-pipeline-btn" onClick={runPipeline} disabled={isBusy}>
            {pipelineRunning ? <><span className="spinner" style={{ marginRight: 8 }} /> Running...</> : '▶ Run Pipeline'}
          </button>

          <button className="btn-buy" id="manual-buy-btn" onClick={() => executeManualTrade('BUY')} disabled={isBusy}>
            {manualTrading ? '...' : '📈 MANUAL BUY'}
          </button>
          <button className="btn-sell" id="manual-sell-btn" onClick={() => executeManualTrade('SELL')} disabled={isBusy}>
            {manualTrading ? '...' : '📉 MANUAL SELL'}
          </button>

          <button className="btn-ghost" onClick={() => setLabOpen(true)}>🧪 Lab</button>
        </div>
      </header>

      {/* ── Dashboard Grid ────────────────────────────────── */}
      <main className="dashboard">
        {/* Stat Cards */}
        <div className="stats-row fade-in fade-in-delay-1">
          <div className="card stat-card">
            <div className="stat-label">Portfolio Value</div>
            <div className={`stat-value ${pnlClass}`}>
              ${portfolio.total_value?.toLocaleString('en-US', { minimumFractionDigits: 2 }) ?? '100,000.00'}
            </div>
            <div className={`stat-change ${pnlClass}`}>
              {portfolio.total_pnl >= 0 ? '▲' : '▼'} ${Math.abs(portfolio.total_pnl || 0).toLocaleString('en-US', { minimumFractionDigits: 2 })}
            </div>
          </div>
          <div className="card stat-card">
            <div className="stat-label">Cash Available</div>
            <div className="stat-value neutral">
              ${portfolio.cash?.toLocaleString('en-US', { minimumFractionDigits: 2 }) ?? '100,000.00'}
            </div>
            <div className="stat-change" style={{ color: 'var(--text-muted)' }}>
              {Object.keys(portfolio.positions || {}).length} open positions
            </div>
          </div>
          <div className="card stat-card">
            <div className="stat-label">Total P&L</div>
            <div className={`stat-value ${pnlClass}`}>
              {portfolio.total_pnl_pct >= 0 ? '+' : ''}{(portfolio.total_pnl_pct || 0).toFixed(2)}%
            </div>
            <div className={`stat-change ${pnlClass}`}>
              {portfolio.total_pnl >= 0 ? '▲' : '▼'} ${Math.abs(portfolio.total_pnl || 0).toFixed(2)}
            </div>
          </div>
          <div className="card stat-card">
            <div className="stat-label">Last Signal</div>
            <div className="stat-value neutral" style={{ fontSize: '1.2rem' }}>
              {lastSignal ? `${(lastSignal as { action?: string }).action || 'HOLD'} ${(lastSignal as { ticker?: string }).ticker || ''}` : '— —'}
            </div>
            <div className="stat-change" style={{ color: 'var(--text-muted)' }}>
              {lastSignal ? `Confidence: ${(((lastSignal as { confidence?: number }).confidence || 0) * 100).toFixed(1)}%` : 'No signals yet'}
            </div>
          </div>
        </div>

        {/* Price Chart (hero) — uses pipeline candles as source of truth */}
        <PriceChart
          ticker={selectedTicker}
          ohlcvData={pipelineCandles.length > 0 ? pipelineCandles : undefined}
          refreshKey={chartRefreshKey}
        />

        {/* Intelligence Grid */}
        <AgentStatus
          pipelineRunning={pipelineRunning}
          activeAgent={activeAgent}
          lastTicker={selectedTicker}
          iterations={iterations}
          agentOutputs={agentOutputs}
          lastTradeAction={lastTradeAction}
        />

        {/* Master Summary — synthesizes all agent reasoning */}
        <MasterSummary
          agentOutputs={agentOutputs}
          lastSignal={lastSignal}
          ticker={selectedTicker}
        />

        {/* Sentiment + Equity side by side */}
        <SentimentGauge score={sentScore} label={sentLabel} articleCount={articleCount} />

        <div className="card equity-section fade-in fade-in-delay-4">
          <EquityCurve data={equityCurve} />
        </div>

        {/* Trade Journal */}
        <TradeLog trades={trades} />
      </main>

      {/* Validation Lab Modal */}
      <ValidationLab isOpen={labOpen} onClose={() => setLabOpen(false)} />
    </div>
  );
}
