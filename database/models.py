"""
Pydantic models shared across the entire system.
These define the canonical shapes for market data, news, trades, and portfolio state.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


# ── Enums ─────────────────────────────────────────────────────────────────────

class TradeAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class SentimentLabel(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


# ── Market Data ───────────────────────────────────────────────────────────────

class OHLCVRecord(BaseModel):
    """Single OHLCV bar."""
    ticker: str
    date: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    updated_at: datetime = Field(default_factory=datetime.utcnow)


# ── News ──────────────────────────────────────────────────────────────────────

class NewsArticle(BaseModel):
    """Represents a single news article fetched from RSS or yfinance."""
    id: str = Field(default="", description="Unique article identifier")
    title: str
    summary: str = ""
    source: str = ""
    published: Optional[datetime] = None
    url: str = ""
    ticker: str = ""


class SentimentResult(BaseModel):
    """Sentiment scoring result for a piece of text."""
    score: float = Field(ge=-1.0, le=1.0, description="Normalized sentiment score")
    label: SentimentLabel = SentimentLabel.NEUTRAL
    vader_score: float = 0.0
    textblob_score: float = 0.0


# ── Trade Signals ─────────────────────────────────────────────────────────────

class TradeSignal(BaseModel):
    """Structured trade signal produced by the Portfolio Manager."""
    ticker: str
    action: TradeAction = TradeAction.HOLD
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    quantity: int = 0
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit: float = 0.0
    reasoning: str = ""
    impact_headline: str = ""
    relevance_score: float = Field(default=0.0, ge=0.0, le=100.0)
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class TradeResult(BaseModel):
    """Result of executing a trade via the PaperBroker."""
    trade_id: str
    ticker: str
    action: TradeAction
    requested_quantity: int
    filled_quantity: int
    requested_price: float
    fill_price: float       # After slippage
    slippage: float
    commission: float
    total_cost: float       # fill_price * filled_quantity + commission
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    success: bool = True
    message: str = ""
    agent_reasoning: str = ""
    impact_headline: str = ""
    trade_source: str = "AI"              # "AI" or "MANUAL"


class AgentOutput(BaseModel):
    """Per-agent output data for UI display in the Live Intelligence Grid."""
    # Researcher
    top_headline: str = ""
    relevance_score: float = 0.0
    article_count: int = 0
    sentiment_score: float = 0.0
    sentiment_label: str = "NEUTRAL"
    # Technical Analyst
    rsi: Optional[float] = None
    macd_signal: str = "NEUTRAL"
    bb_signal: str = "NEUTRAL"
    composite_signal: str = "HOLD"
    composite_score: float = 0.0
    latest_close: float = 0.0
    # Risk Manager
    risk_summary: str = ""
    position_size: int = 0
    kelly_fraction: float = 0.0
    risk_reward_ratio: float = 0.0
    # Portfolio Manager
    executive_decision: str = ""
    confidence: float = 0.0
    # Execution
    execution_active: bool = False
    last_trade_action: str = ""


# ── Portfolio ─────────────────────────────────────────────────────────────────

class Position(BaseModel):
    """A single position in the portfolio."""
    ticker: str
    quantity: int
    avg_entry_price: float
    current_price: float = 0.0
    unrealized_pnl: float = 0.0
    realized_pnl: float = 0.0


class PortfolioSnapshot(BaseModel):
    """Point-in-time snapshot of the entire portfolio."""
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    cash: float
    positions: List[Position] = Field(default_factory=list)
    total_value: float = 0.0
    total_pnl: float = 0.0
    total_pnl_pct: float = 0.0


# ── Technical Indicators ──────────────────────────────────────────────────────

class TechnicalSignals(BaseModel):
    """Aggregated technical indicator output."""
    ticker: str
    rsi: Optional[float] = None
    rsi_signal: str = "NEUTRAL"           # OVERBOUGHT / OVERSOLD / NEUTRAL
    macd: Optional[float] = None
    macd_signal_line: Optional[float] = None
    macd_histogram: Optional[float] = None
    macd_signal: str = "NEUTRAL"          # BULLISH / BEARISH / NEUTRAL
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    bb_signal: str = "NEUTRAL"            # OVERBOUGHT / OVERSOLD / NEUTRAL
    sma_20: Optional[float] = None
    sma_50: Optional[float] = None
    sma_200: Optional[float] = None
    trend_signal: str = "NEUTRAL"         # BULLISH / BEARISH / NEUTRAL
    composite_score: float = 0.0          # -1.0 to 1.0
    composite_signal: str = "NEUTRAL"     # BUY / SELL / HOLD


# ── Backtester ────────────────────────────────────────────────────────────────

class PerformanceMetrics(BaseModel):
    """Performance metrics computed by the backtester."""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    win_rate: float = 0.0
    total_return: float = 0.0
    total_return_pct: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    profit_factor: float = 0.0
    evaluated_at: datetime = Field(default_factory=datetime.utcnow)
