"""
Central configuration for the AI Paper Trading System.
Uses Pydantic BaseSettings for env-var loading with sensible defaults.
"""

from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List


# ── Project root ──────────────────────────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "storage"
DUCKDB_PATH = DATA_DIR / "market_data.duckdb"
CHROMA_PATH = DATA_DIR / "chroma_db"


class Settings(BaseSettings):
    """Application-wide settings loaded from .env or environment variables."""

    # ── General ───────────────────────────────────────────────────────────────
    app_name: str = "DELTA TRADING"
    debug: bool = False

    # ── Watchlist ─────────────────────────────────────────────────────────────
    watchlist: List[str] = Field(
        default=["AAPL", "MSFT", "GOOGL", "AMZN", "TSLA"],
        description="Default tickers to monitor",
    )

    # ── Capital & Risk ────────────────────────────────────────────────────────
    initial_capital: float = 100_000.0
    max_risk_per_trade: float = 0.02          # 2% max risk per trade
    kelly_fraction: float = 0.5               # Half-Kelly by default
    slippage_bps: float = 5.0                 # 5 basis points slippage
    commission_per_trade: float = 0.0         # $0 commissions (modern brokers)

    # ── Technical Indicator Defaults ──────────────────────────────────────────
    rsi_period: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    bb_period: int = 20
    bb_std: float = 2.0
    sma_periods: List[int] = Field(default=[20, 50, 200])

    # ── Sentiment Weights ─────────────────────────────────────────────────────
    vader_weight: float = 0.6
    textblob_weight: float = 0.4

    # ── Agent Weights (Portfolio Manager scoring) ─────────────────────────────
    weight_technical: float = 0.40
    weight_sentiment: float = 0.30
    weight_risk: float = 0.30

    # ── Performance Thresholds (Backtester feedback) ──────────────────────────
    min_sharpe_ratio: float = 0.5
    min_win_rate: float = 0.40
    max_drawdown_pct: float = 0.20            # 20% max drawdown
    feedback_lookback_trades: int = 20        # Evaluate last N trades

    # ── Signal Calibration ─────────────────────────────────────────────────────
    signal_sensitivity: float = 0.0002          # Composite score threshold for BUY/SELL (lower = more signals)
    force_fresh_data: bool = True             # Always fetch live yfinance data, skip cache

    # ── Data Fetching ─────────────────────────────────────────────────────────
    default_data_period: str = "1y"
    default_data_interval: str = "1d"
    news_max_articles: int = 15
    chroma_query_results: int = 5

    # ── API ────────────────────────────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: List[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000"]
    )

    # ── LangGraph ─────────────────────────────────────────────────────────────
    max_retrain_iterations: int = 3           # Max feedback loops before force-exit

    # ── Paths ─────────────────────────────────────────────────────────────────
    duckdb_path: str = str(DUCKDB_PATH)
    chroma_path: str = str(CHROMA_PATH)

    model_config = {
        "env_file": str(PROJECT_ROOT / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }


# ── Singleton ─────────────────────────────────────────────────────────────────
settings = Settings()