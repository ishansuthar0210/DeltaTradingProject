"""
Technical indicator computation using pandas-ta.
Provides a clean wrapper API and composite signal generation.
"""

from __future__ import annotations

import logging
from typing import Optional

import pandas as pd
import pandas_ta as ta

from config import settings
from database.models import TechnicalSignals

logger = logging.getLogger(__name__)


def compute_rsi(df: pd.DataFrame, period: Optional[int] = None) -> pd.Series:
    """Compute RSI (Relative Strength Index)."""
    period = period or settings.rsi_period
    return ta.rsi(df["close"], length=period)


def compute_macd(
    df: pd.DataFrame,
    fast: Optional[int] = None,
    slow: Optional[int] = None,
    signal: Optional[int] = None,
) -> pd.DataFrame:
    """Compute MACD (Moving Average Convergence Divergence)."""
    fast = fast or settings.macd_fast
    slow = slow or settings.macd_slow
    signal = signal or settings.macd_signal
    return ta.macd(df["close"], fast=fast, slow=slow, signal=signal)


def compute_bbands(
    df: pd.DataFrame,
    period: Optional[int] = None,
    std: Optional[float] = None,
) -> pd.DataFrame:
    """Compute Bollinger Bands."""
    period = period or settings.bb_period
    std = std or settings.bb_std
    return ta.bbands(df["close"], length=period, std=std)


def compute_sma(df: pd.DataFrame, periods: Optional[list] = None) -> pd.DataFrame:
    """Compute Simple Moving Averages for multiple periods."""
    periods = periods or settings.sma_periods
    result = pd.DataFrame(index=df.index)
    for p in periods:
        result[f"sma_{p}"] = ta.sma(df["close"], length=p)
    return result


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Compute Average True Range (used for volatility-based sizing)."""
    return ta.atr(df["high"], df["low"], df["close"], length=period)


def compute_all(df: pd.DataFrame) -> TechnicalSignals:
    """
    Compute all indicators and produce a unified TechnicalSignals object
    with composite scoring.

    Expects a DataFrame with columns: open, high, low, close, volume
    and at least 200 rows for accurate long-term indicators.
    """
    if df.empty or len(df) < 20:
        logger.warning("Insufficient data for indicator computation")
        return TechnicalSignals(ticker="UNKNOWN")

    ticker = df.attrs.get("ticker", "UNKNOWN")
    latest = df.iloc[-1]

    # ── RSI (Graduated Scoring) ─────────────────────────────────────────────
    rsi_series = compute_rsi(df)
    rsi_val = _safe_last(rsi_series)
    rsi_signal = "NEUTRAL"
    rsi_score = 0.0
    if rsi_val is not None:
        if rsi_val > 80:
            rsi_signal = "OVERBOUGHT"
            rsi_score = -1.0
        elif rsi_val > 70:
            rsi_signal = "OVERBOUGHT"
            rsi_score = -0.7
        elif rsi_val > 60:
            rsi_signal = "NEUTRAL"
            rsi_score = -0.3    # Mild bearish pressure
        elif rsi_val < 20:
            rsi_signal = "OVERSOLD"
            rsi_score = 1.0
        elif rsi_val < 30:
            rsi_signal = "OVERSOLD"
            rsi_score = 0.7
        elif rsi_val < 40:
            rsi_signal = "NEUTRAL"
            rsi_score = 0.3     # Mild bullish pressure
        else:
            rsi_score = (50 - rsi_val) / 50 * -0.2  # Very mild, centered at 50

    # ── MACD (Crossover + Histogram Momentum) ──────────────────────────────
    macd_df = compute_macd(df)
    macd_val = None
    macd_signal_val = None
    macd_hist = None
    macd_signal_str = "NEUTRAL"
    macd_score = 0.0

    if macd_df is not None and not macd_df.empty:
        cols = macd_df.columns.tolist()
        macd_val = _safe_last(macd_df.iloc[:, 0]) if len(cols) > 0 else None
        macd_hist = _safe_last(macd_df.iloc[:, 1]) if len(cols) > 1 else None
        macd_signal_val = _safe_last(macd_df.iloc[:, 2]) if len(cols) > 2 else None

        if macd_val is not None and macd_signal_val is not None:
            if macd_val > macd_signal_val:
                macd_signal_str = "BULLISH"
                macd_score = 0.8
            elif macd_val < macd_signal_val:
                macd_signal_str = "BEARISH"
                macd_score = -0.8

        # Histogram momentum boost: rising histogram = strengthening trend
        if macd_hist is not None and len(macd_df) >= 2:
            prev_hist = _safe_last(macd_df.iloc[:, 1].iloc[:-1])
            if prev_hist is not None:
                if macd_hist > prev_hist and macd_hist > 0:
                    macd_score = min(macd_score + 0.2, 1.0)   # Rising bullish momentum
                elif macd_hist < prev_hist and macd_hist < 0:
                    macd_score = max(macd_score - 0.2, -1.0)  # Falling bearish momentum

    # ── Bollinger Bands (Mean Reversion + Squeeze Detection) ───────────────
    bb_df = compute_bbands(df)
    bb_lower = bb_upper = bb_middle = None
    bb_signal = "NEUTRAL"
    bb_score = 0.0

    if bb_df is not None and not bb_df.empty:
        cols = bb_df.columns.tolist()
        bb_lower = _safe_last(bb_df.iloc[:, 0]) if len(cols) > 0 else None
        bb_middle = _safe_last(bb_df.iloc[:, 1]) if len(cols) > 1 else None
        bb_upper = _safe_last(bb_df.iloc[:, 2]) if len(cols) > 2 else None

        close = latest["close"]
        if bb_upper and bb_lower and bb_middle:
            bb_width = bb_upper - bb_lower
            bb_pct = (bb_width / bb_middle * 100) if bb_middle > 0 else 0

            if close >= bb_upper:
                bb_signal = "OVERBOUGHT"
                bb_score = -1.0   # Strong mean reversion sell
            elif close <= bb_lower:
                bb_signal = "OVERSOLD"
                bb_score = 1.0    # Strong mean reversion buy
            else:
                # Distance from middle band
                if bb_width > 0:
                    bb_score = (bb_middle - close) / (bb_width / 2)
                    bb_score = max(-1.0, min(1.0, bb_score))

            # Squeeze detection: very narrow bands = imminent breakout
            if bb_pct < 3.0:
                bb_signal = "SQUEEZE"
                # Amplify the directional signal during squeeze
                bb_score = bb_score * 1.3
                bb_score = max(-1.0, min(1.0, bb_score))

    # ── SMAs (Trend) ──────────────────────────────────────────────────────
    sma_df = compute_sma(df)
    sma_20 = _safe_last(sma_df.get("sma_20"))
    sma_50 = _safe_last(sma_df.get("sma_50"))
    sma_200 = _safe_last(sma_df.get("sma_200"))

    trend_signal = "NEUTRAL"
    trend_score = 0.0
    close_price = latest["close"]

    bullish_count = 0
    bearish_count = 0
    for sma_val in [sma_20, sma_50, sma_200]:
        if sma_val is not None:
            if close_price > sma_val:
                bullish_count += 1
            else:
                bearish_count += 1

    if bullish_count >= 2:
        trend_signal = "BULLISH"
        trend_score = bullish_count / 3
    elif bearish_count >= 2:
        trend_signal = "BEARISH"
        trend_score = -bearish_count / 3

    # Golden cross / death cross
    if sma_50 and sma_200:
        if sma_50 > sma_200:
            trend_score = min(trend_score + 0.3, 1.0)
        else:
            trend_score = max(trend_score - 0.3, -1.0)

    # ── Composite Score (Configurable Sensitivity) ────────────────────────
    scores = [rsi_score * 0.25, macd_score * 0.30, bb_score * 0.25, trend_score * 0.20]
    composite = sum(scores)
    composite = max(-1.0, min(1.0, composite))

    threshold = settings.signal_sensitivity
    if composite > threshold:
        composite_signal = "BUY"
    elif composite < -threshold:
        composite_signal = "SELL"
    else:
        composite_signal = "HOLD"

    return TechnicalSignals(
        ticker=ticker,
        rsi=rsi_val,
        rsi_signal=rsi_signal,
        macd=macd_val,
        macd_signal_line=macd_signal_val,
        macd_histogram=macd_hist,
        macd_signal=macd_signal_str,
        bb_upper=bb_upper,
        bb_middle=bb_middle,
        bb_lower=bb_lower,
        bb_signal=bb_signal,
        sma_20=sma_20,
        sma_50=sma_50,
        sma_200=sma_200,
        trend_signal=trend_signal,
        composite_score=round(composite, 4),
        composite_signal=composite_signal,
    )


# ── Private Helpers ───────────────────────────────────────────────────────────

def _safe_last(series: Optional[pd.Series]) -> Optional[float]:
    """Safely get the last non-NaN value from a series."""
    if series is None or series.empty:
        return None
    last = series.dropna()
    if last.empty:
        return None
    return round(float(last.iloc[-1]), 4)
