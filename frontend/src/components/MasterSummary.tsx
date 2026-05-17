/**
 * MasterSummary — Synthesizes all agent reasoning into a single human-readable paragraph.
 * Color-coded by signal direction (green=BUY, red=SELL, amber=HOLD).
 */

interface AgentOutputs {
  researcher?: { top_headline?: string; relevance_score?: number; article_count?: number; sentiment_score?: number; sentiment_label?: string };
  technical?: { rsi?: number; macd_signal?: string; bb_signal?: string; composite_signal?: string; composite_score?: number; latest_close?: number };
  risk?: { risk_summary?: string; position_size?: number; kelly_fraction?: number; risk_reward_ratio?: number };
  portfolio?: { executive_decision?: string; confidence?: number; action?: string };
}

interface MasterSummaryProps {
  agentOutputs: AgentOutputs;
  lastSignal: Record<string, unknown> | null;
  ticker: string;
}

export default function MasterSummary({ agentOutputs, lastSignal, ticker }: MasterSummaryProps) {
  const tech = agentOutputs.technical || {};
  const res = agentOutputs.researcher || {};
  const risk = agentOutputs.risk || {};
  const port = agentOutputs.portfolio || {};

  // Prioritize final executive signal over intermediate technical signal
  const signal = (lastSignal?.action as string) || port.action || tech.composite_signal || 'HOLD';
  const confidence = port.confidence ?? (lastSignal?.confidence as number) ?? 0;
  const hasData = !!(tech.rsi || res.article_count || port.executive_decision);

  if (!hasData) {
    return (
      <div className="card master-summary hold fade-in fade-in-delay-3">
        <div className="summary-signal hold">⏳ Awaiting Pipeline</div>
        <div className="summary-text">
          Run the pipeline for <strong>{ticker}</strong> to generate an AI-synthesized trading thesis.
        </div>
      </div>
    );
  }

  // Build narrative
  const parts: string[] = [];

  // Executive Decision (Final "Why")
  if (port.executive_decision) {
    parts.push(`**Decision Logic:** ${port.executive_decision}`);
  }

  // Sentiment
  if (res.sentiment_label && res.article_count) {
    const sentWord = res.sentiment_label === 'BULLISH' ? 'positive' : res.sentiment_label === 'BEARISH' ? 'negative' : 'mixed';
    parts.push(`Sentiment is ${sentWord} across ${res.article_count} article${res.article_count !== 1 ? 's' : ''} (score: ${(res.sentiment_score ?? 0).toFixed(2)}).`);
  }

  // Technicals
  if (tech.rsi !== undefined) {
    const rsiDesc = tech.rsi > 70 ? 'overbought territory' : tech.rsi < 30 ? 'oversold territory' : 'neutral range';
    parts.push(`RSI at ${tech.rsi.toFixed(1)} (${rsiDesc}), MACD ${tech.macd_signal || 'neutral'}, Bollinger ${tech.bb_signal || 'neutral'}.`);
  }

  // Risk
  if (risk.risk_summary) {
    parts.push(risk.risk_summary);
  } else if (risk.position_size) {
    parts.push(`Risk manager approves ${risk.position_size} shares.`);
  }

  // Headline
  if (res.top_headline) {
    parts.push(`Top headline: "${res.top_headline}"`);
  }

  const signalClass = signal === 'BUY' ? 'bullish' : signal === 'SELL' ? 'bearish' : 'hold';
  const signalBadge = signal === 'BUY' ? 'buy' : signal === 'SELL' ? 'sell' : 'hold';
  const icon = signal === 'BUY' ? '📈' : signal === 'SELL' ? '📉' : '⏸️';

  return (
    <div className={`card master-summary ${signalClass} fade-in fade-in-delay-3`}>
      <div className={`summary-signal ${signalBadge}`}>
        {icon} {signal} — {ticker}
      </div>
      <div className="summary-text">{parts.join(' ')}</div>
      <div className="summary-meta">
        <span>🎯 Confidence: <strong>{(confidence * 100).toFixed(1)}%</strong></span>
        <span>📊 Composite: <strong>{(tech.composite_score ?? 0).toFixed(3)}</strong></span>
        {tech.latest_close ? <span>💰 Price: <strong>${tech.latest_close.toFixed(2)}</strong></span> : null}
      </div>
    </div>
  );
}
