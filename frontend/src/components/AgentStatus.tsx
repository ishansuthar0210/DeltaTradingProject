/**
 * IntelligenceGrid — 5-column Live Intelligence panel replacing the old AgentStatus.
 * Shows real-time per-agent data: headlines, indicators, risk, decision, execution status.
 */

interface AgentOutputs {
  researcher?: { top_headline?: string; relevance_score?: number; article_count?: number; sentiment_score?: number; sentiment_label?: string };
  technical?: { rsi?: number; macd_signal?: string; bb_signal?: string; composite_signal?: string; composite_score?: number; latest_close?: number };
  risk?: { risk_summary?: string; position_size?: number; kelly_fraction?: number; risk_reward_ratio?: number };
  portfolio?: { executive_decision?: string; confidence?: number; action?: string };
}

interface AgentStatusProps {
  pipelineRunning: boolean;
  activeAgent: string;
  lastTicker: string;
  iterations: number;
  agentOutputs: AgentOutputs;
  lastTradeAction: string;
}

const AGENTS = [
  { id: 'researcher', key: 'researcher', icon: '🔍', className: 'researcher', label: 'Researcher' },
  { id: 'technical_analyst', key: 'technical', icon: '📊', className: 'technical', label: 'Technical' },
  { id: 'risk_manager', key: 'risk', icon: '🛡️', className: 'risk', label: 'Risk' },
  { id: 'portfolio_manager', key: 'portfolio', icon: '🧠', className: 'portfolio', label: 'Portfolio' },
  { id: 'execute', key: 'execution', icon: '⚡', className: 'execution', label: 'Execution' },
];

export default function AgentStatus({ pipelineRunning, activeAgent, agentOutputs, lastTradeAction }: AgentStatusProps) {
  const getWidgetClass = (agentId: string): string => {
    if (!pipelineRunning) return 'intel-widget';
    if (agentId === activeAgent) return 'intel-widget active';
    const idx = AGENTS.findIndex((a) => a.id === agentId);
    const activeIdx = AGENTS.findIndex((a) => a.id === activeAgent);
    if (idx < activeIdx) return 'intel-widget completed';
    return 'intel-widget';
  };

  const res = agentOutputs.researcher || {};
  const tech = agentOutputs.technical || {};
  const risk = agentOutputs.risk || {};
  const port = agentOutputs.portfolio || {};

  const rsiValue = tech.rsi ?? 50;
  const rsiClass = rsiValue > 70 ? 'overbought' : rsiValue < 30 ? 'oversold' : 'neutral';
  const compositeSignal = tech.composite_signal || 'HOLD';
  const signalClass = compositeSignal === 'BUY' ? 'signal-buy' : compositeSignal === 'SELL' ? 'signal-sell' : 'signal-hold';
  const isExecActive = pipelineRunning && activeAgent === 'execute';
  const hasRecentTrade = lastTradeAction === 'BUY' || lastTradeAction === 'SELL';

  return (
    <div className="intel-grid fade-in fade-in-delay-3">
      {/* ── Researcher ──────────────────────── */}
      <div className={getWidgetClass('researcher')}>
        <div className="intel-widget-header">
          <div className="intel-icon researcher">🔍</div>
          <span className="intel-label">Researcher</span>
          {pipelineRunning && activeAgent === 'researcher' && <span className="spinner" style={{ width: 12, height: 12 }} />}
        </div>
        <div className="intel-body">
          <div className="intel-headline">{res.top_headline || 'Awaiting pipeline run...'}</div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 'auto' }}>
            <span className="intel-meta">{res.article_count ?? 0} articles</span>
            {res.relevance_score !== undefined && res.relevance_score > 0 && (
              <span className="card-badge badge-blue" style={{ fontSize: '0.62rem' }}>
                Relevance {res.relevance_score.toFixed(0)}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* ── Technical Analyst ───────────────── */}
      <div className={getWidgetClass('technical_analyst')}>
        <div className="intel-widget-header">
          <div className="intel-icon technical">📊</div>
          <span className="intel-label">Technical</span>
          {pipelineRunning && activeAgent === 'technical_analyst' && <span className="spinner" style={{ width: 12, height: 12 }} />}
        </div>
        <div className="intel-body">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span className="intel-meta">RSI {rsiValue.toFixed(1)}</span>
            <span className={`signal-badge ${signalClass}`}>{compositeSignal}</span>
          </div>
          <div className="rsi-bar-container">
            <div className={`rsi-bar ${rsiClass}`} style={{ width: `${rsiValue}%` }} />
          </div>
          <div className="intel-meta">
            MACD: {tech.macd_signal || '—'} • BB: {tech.bb_signal || '—'}
          </div>
          {tech.latest_close !== undefined && tech.latest_close > 0 && (
            <div className="intel-meta" style={{ color: 'var(--text-primary)', fontWeight: 600 }}>
              ${tech.latest_close.toFixed(2)}
            </div>
          )}
        </div>
      </div>

      {/* ── Risk Manager ───────────────────── */}
      <div className={getWidgetClass('risk_manager')}>
        <div className="intel-widget-header">
          <div className="intel-icon risk">🛡️</div>
          <span className="intel-label">Risk</span>
          {pipelineRunning && activeAgent === 'risk_manager' && <span className="spinner" style={{ width: 12, height: 12 }} />}
        </div>
        <div className="intel-body">
          <div className="intel-headline" style={{ fontSize: '0.74rem' }}>
            {risk.risk_summary || 'Awaiting analysis...'}
          </div>
          {risk.position_size !== undefined && risk.position_size > 0 && (
            <div className="intel-meta" style={{ marginTop: 'auto' }}>
              Size: {risk.position_size} shares
            </div>
          )}
        </div>
      </div>

      {/* ── Portfolio Manager ──────────────── */}
      <div className={getWidgetClass('portfolio_manager')}>
        <div className="intel-widget-header">
          <div className="intel-icon portfolio">🧠</div>
          <span className="intel-label">Portfolio</span>
          {pipelineRunning && activeAgent === 'portfolio_manager' && <span className="spinner" style={{ width: 12, height: 12 }} />}
        </div>
        <div className="intel-body">
          <div className="intel-headline" style={{ fontWeight: 600 }}>
            {port.executive_decision || 'Awaiting decision...'}
          </div>
          {port.confidence !== undefined && port.confidence > 0 && (
            <div className="intel-meta" style={{ marginTop: 'auto' }}>
              Confidence: {(port.confidence * 100).toFixed(1)}%
            </div>
          )}
        </div>
      </div>

      {/* ── Execution ──────────────────────── */}
      <div className={getWidgetClass('execute')} style={{ borderStyle: 'dashed' }}>
        <div className="intel-widget-header">
          <div className="intel-icon execution">⚡</div>
          <span className="intel-label">Execution</span>
        </div>
        <div className="intel-body" style={{ alignItems: 'center', justifyContent: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-sm)' }}>
            <span className={`exec-glow ${isExecActive || hasRecentTrade ? 'active' : 'idle'}`} />
            <span style={{ fontSize: '0.78rem', color: isExecActive || hasRecentTrade ? 'var(--accent-green)' : 'var(--text-muted)' }}>
              {isExecActive ? 'Executing...' : hasRecentTrade ? 'Trade Active' : 'Idle'}
            </span>
          </div>
          {lastTradeAction && (
            <div className="intel-meta" style={{ marginTop: 'var(--space-sm)' }}>
              Last: {lastTradeAction}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
