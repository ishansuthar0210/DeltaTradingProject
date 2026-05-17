"""
Technical Analyst Agent — LangGraph node function.

Responsibilities:
  1. Fetch OHLCV data (from DuckDB cache or yfinance)
  2. Compute indicators: RSI, MACD, Bollinger Bands, SMA, ATR
  3. Generate a composite technical signal with confidence score
  4. Return technical analysis results to the shared state
"""

from __future__ import annotations

import logging
from typing import Any, Dict

import yfinance as yf
import pandas as pd

from tools.indicators import compute_all, compute_atr
from database.duckdb_store import MarketDataStore
from api.websocket import broadcast_status
from config import settings

logger = logging.getLogger(__name__)


def technical_analyst_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LangGraph node: Technical analysis phase.

    Reads:  state["ticker"]
    Writes: state["technical_signals"], state["ohlcv_data"]
    """
    ticker = state.get("ticker", "AAPL")
    broadcast_status("technical_analyst", ticker, f"Computing indicators for {ticker}...")
    logger.info(f"[TechnicalAnalyst] Starting analysis for {ticker}")

    # ── 1. Get OHLCV Data ─────────────────────────────────────────────────
    db = MarketDataStore()

    # Force fresh data if configured (default: True)
    if settings.force_fresh_data:
        logger.info(f"[TechnicalAnalyst] Force-fetching fresh data for {ticker}")
        df = _fetch_and_cache(ticker, db)
    else:
        df = db.get_ohlcv(ticker)
        if df.empty or len(df) < 50:
            logger.info(f"[TechnicalAnalyst] Fetching fresh data from yfinance for {ticker}")
            df = _fetch_and_cache(ticker, db)

    if df.empty:
        logger.error(f"[TechnicalAnalyst] No data available for {ticker}")
        return {
            "technical_signals": {},
            "ohlcv_data": {},
        }

    # Ensure correct column names (lowercase)
    df.columns = [c.lower() for c in df.columns]
    df.attrs["ticker"] = ticker

    # ── 2. Compute All Indicators ─────────────────────────────────────────
    tech_signals = compute_all(df)

    # ── 3. Compute ATR for Risk Manager ───────────────────────────────────
    atr = compute_atr(df)
    latest_atr = float(atr.dropna().iloc[-1]) if atr is not None and not atr.dropna().empty else 0.0

    # ── 4. Build OHLCV candle array for frontend chart (source of truth) ──
    candles_df = df[["open", "high", "low", "close", "volume"]].copy()
    candles_df = candles_df.reset_index()
    date_col = candles_df.columns[0]
    candles_df = candles_df.rename(columns={date_col: "time"})
    # Ensure precision-independent conversion to Unix seconds
    candles_df["time"] = pd.to_datetime(candles_df["time"]).map(lambda x: int(x.timestamp()))
    candles = candles_df.to_dict("records")

    # ── 5. Prepare OHLCV summary for state ────────────────────────────────
    latest = df.iloc[-1]
    ohlcv_summary = {
        "ticker": ticker,
        "latest_close": float(latest["close"]),
        "latest_open": float(latest["open"]),
        "latest_high": float(latest["high"]),
        "latest_low": float(latest["low"]),
        "latest_volume": float(latest["volume"]),
        "atr": latest_atr,
        "data_points": len(df),
        "date_range": {
            "start": str(df.index[0]),
            "end": str(df.index[-1]),
        },
        "candles": candles,  # Full array for frontend chart
    }

    # ── 6. Log & Return ───────────────────────────────────────────────────
    logger.info(
        f"[TechnicalAnalyst] {ticker}: "
        f"RSI={tech_signals.rsi}, "
        f"MACD={tech_signals.macd_signal}, "
        f"BB={tech_signals.bb_signal}, "
        f"Trend={tech_signals.trend_signal}, "
        f"Composite={tech_signals.composite_score:.3f} ({tech_signals.composite_signal})"
    )

    prev_outputs = state.get("agent_outputs", {})
    prev_outputs["technical"] = {
        "rsi": tech_signals.rsi,
        "macd_signal": tech_signals.macd_signal,
        "bb_signal": tech_signals.bb_signal,
        "composite_signal": tech_signals.composite_signal,
        "composite_score": tech_signals.composite_score,
        "latest_close": float(latest["close"]),
    }

    return {
        "technical_signals": tech_signals.model_dump(),
        "ohlcv_data": ohlcv_summary,
        "agent_outputs": prev_outputs,
    }



def _fetch_and_cache(ticker: str, db: MarketDataStore) -> pd.DataFrame:
    """Fetch data from yfinance and cache in DuckDB."""
    try:
        ticker_obj = yf.Ticker(ticker)
        df = ticker_obj.history(
            period=settings.default_data_period,
            interval=settings.default_data_interval,
        )

        if df.empty:
            logger.warning(f"yfinance returned empty data for {ticker}")
            return pd.DataFrame()

        # Normalize columns
        df.columns = [c.lower() for c in df.columns]
        cols_to_keep = ["open", "high", "low", "close", "volume"]
        df = df[[c for c in cols_to_keep if c in df.columns]]

        # Forward/backward fill
        df = df.ffill().bfill()

        # Cache in DuckDB
        db.upsert_ohlcv(ticker, df)

        return df

    except Exception as e:
        logger.error(f"Failed to fetch data for {ticker}: {e}")
        return pd.DataFrame()
