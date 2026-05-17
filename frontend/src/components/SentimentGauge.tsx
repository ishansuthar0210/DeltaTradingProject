/**
 * SentimentGauge — Thermometer gauge with bull/bear icons and Market Temperature score.
 */

import bullImg from './bull-bg.png';
import bearImg from './bear-bg.png';
import neutralImg from './neutral-bg.png';

interface SentimentGaugeProps {
  score: number;       // -1 to 1
  label: string;       // BULLISH / BEARISH / NEUTRAL
  articleCount: number;
}

export default function SentimentGauge({ score, label, articleCount }: SentimentGaugeProps) {
  // Map score from [-1, 1] to [0, 100] for needle position
  const pct = Math.max(0, Math.min(100, (score + 1) * 50));
  const temp = Math.round(score * 100);

  const watermarkClass = score > 0.15 ? 'bull-watermark' : score < -0.15 ? 'bear-watermark' : 'neutral-watermark';
  const getWatermarkStyle = () => {
    if (score > 0) return { backgroundImage: `url(${bullImg})` };
    if (score < 0) return { backgroundImage: `url(${bearImg})` };
    if (score == 0) return { backgroundImage: `url(${neutralImg})` };
  };

  // const getColor = () => {
  //   if (score > 0.15) return 'var(--accent-green)';
  //   if (score < -0.15) return 'var(--accent-red)';
  //   return 'var(--accent-amber)';
  // };

  return (
    <div className={`card sentiment-section fade-in fade-in-delay-4 ${watermarkClass}`}>
      <div className="sentiment-bg-overlay" style={getWatermarkStyle()}/>
      <div className="card-header" >
        <span className="card-title">Market Sentiment</span>
        <span className={`card-badge ${label === 'BULLISH' ? 'badge-green' : label === 'BEARISH' ? 'badge-red' : 'badge-amber'}`}>
          {label}
        </span>
      </div>
      <div className="gauge-container">
        <div style={{ flex: 1 }}>
          <div className="gauge-track">
            <div className="gauge-needle" style={{ left: `calc(${pct}% - 2px)` }} />
          </div>
          <div className="gauge-labels">
            <span>Bearish</span>
            <span>Neutral</span>
            <span>Bullish</span>
          </div>
        </div>
        <div className="gauge-score" style={{ color: score > 0 ? 'var(--accent-green)' : 'var(--accent-red)' }}>
        {/* <div className="gauge-score" style={{ color: getColor() }}> */}
          {temp > 0 ? '+' : ''}{temp}
        </div>
      </div>

      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: 'var(--space-sm)' }}>
        Based on {articleCount} article{articleCount !== 1 ? 's' : ''} • Score: {score.toFixed(3)}
      </div>
    </div>
  );
}
