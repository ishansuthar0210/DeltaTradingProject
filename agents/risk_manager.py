"""
Risk Manager Agent — LangGraph node function.

Responsibilities:
  1. Calculate optimal position size using Kelly Criterion (fractional)
  2. Apply volatility-adjusted sizing using ATR
  3. Enforce maximum risk limits per trade
  4. Set stop-loss and take-profit levels
  5. Return risk parameters to the shared state
"""

from __future__ import annotations

import logging
import math
from typing import Any, Dict

from config import settings
from database.duckdb_store import MarketDataStore
from api.websocket import broadcast_status

logger = logging.getLogger(__name__)


def risk_manager_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LangGraph node: Risk management phase.

    Reads:  state["ticker"], state["technical_signals"], state["ohlcv_data"],
            state["sentiment_score"], state["portfolio_state"]
    Writes: state["position_size"], state["kelly_fraction"],
            state["risk_reward_ratio"], state["max_position_value"]
    """
    ticker = state.get("ticker", "AAPL")
    broadcast_status("risk_manager", ticker, f"Assessing risk for {ticker}...")
    tech_signals = state.get("technical_signals", {})
    ohlcv = state.get("ohlcv_data", {})
    sentiment_score = state.get("sentiment_score", 0.0)
    portfolio_state = state.get("portfolio_state", {})

    logger.info(f"[RiskManager] Computing position sizing for {ticker}")

    current_price = ohlcv.get("latest_close", 0.0)
    atr = ohlcv.get("atr", 0.0)

    if current_price <= 0:
        logger.warning(f"[RiskManager] Invalid price for {ticker}: {current_price}")
        return _zero_risk_output()

    # ── 1. Estimate Win Probability & Payoff Ratio ────────────────────────
    win_prob, payoff_ratio = _estimate_edge(tech_signals, sentiment_score)

    # ── 2. Kelly Criterion ────────────────────────────────────────────────
    kelly_full = _kelly_criterion(win_prob, payoff_ratio)
    kelly_adjusted = kelly_full * settings.kelly_fraction  # Fractional Kelly

    # ── 3. Volatility-Adjusted Sizing ─────────────────────────────────────
    vol_adjustment = _volatility_adjustment(atr, current_price)

    # ── 4. Final Position Size ────────────────────────────────────────────
    portfolio_value = portfolio_state.get("total_value", settings.initial_capital)
    cash_available = portfolio_state.get("cash", settings.initial_capital)

    # Max capital to risk on this trade
    max_risk_capital = portfolio_value * settings.max_risk_per_trade

    # Kelly-based allocation
    kelly_allocation = portfolio_value * kelly_adjusted

    # Volatility-adjusted allocation
    vol_allocation = kelly_allocation * vol_adjustment

    # Final position value (minimum of all constraints)
    position_value = min(vol_allocation, max_risk_capital, cash_available * 0.95)
    position_value = max(position_value, 0.0)

    # Calculate shares
    shares = int(position_value / current_price) if current_price > 0 else 0

    # ── 5. Stop-Loss & Take-Profit ────────────────────────────────────────
    stop_loss, take_profit = _calculate_exits(
        current_price, atr, tech_signals
    )

    # ── 6. Risk/Reward Ratio ──────────────────────────────────────────────
    risk_per_share = abs(current_price - stop_loss) if stop_loss > 0 else current_price * 0.02
    reward_per_share = abs(take_profit - current_price) if take_profit > 0 else current_price * 0.04
    risk_reward = reward_per_share / risk_per_share if risk_per_share > 0 else 0.0

    logger.info(
        f"[RiskManager] {ticker}: Kelly={kelly_adjusted:.3f}, "
        f"Vol-Adj={vol_adjustment:.3f}, "
        f"Position=${position_value:.2f} ({shares} shares), "
        f"SL=${stop_loss:.2f}, TP=${take_profit:.2f}, "
        f"R:R={risk_reward:.2f}"
    )

    # Build risk summary for UI
    if atr > 0 and current_price > 0:
        atr_pct = (atr / current_price) * 100
        risk_summary = f"Vol: {atr_pct:.1f}% ATR | Kelly: {kelly_adjusted:.1%} | R:R {risk_reward:.1f}:1"
    else:
        risk_summary = f"Kelly: {kelly_adjusted:.1%} | R:R {risk_reward:.1f}:1"

    prev_outputs = state.get("agent_outputs", {})
    prev_outputs["risk"] = {
        "risk_summary": risk_summary,
        "position_size": shares,
        "kelly_fraction": round(kelly_adjusted, 4),
        "risk_reward_ratio": round(risk_reward, 4),
    }

    return {
        "position_size": shares,
        "kelly_fraction": round(kelly_adjusted, 4),
        "risk_reward_ratio": round(risk_reward, 4),
        "max_position_value": round(position_value, 2),
        "agent_outputs": prev_outputs,
    }


# ── Private Helpers ───────────────────────────────────────────────────────────

def _kelly_criterion(win_prob: float, payoff_ratio: float) -> float:
    """
    Classic Kelly Criterion: f* = (b*p - q) / b
    where b = payoff ratio, p = win probability, q = 1 - p
    """
    if payoff_ratio <= 0 or win_prob <= 0:
        return 0.0

    q = 1 - win_prob
    kelly = (payoff_ratio * win_prob - q) / payoff_ratio
    return max(0.0, min(kelly, 1.0))  # Clamp to [0, 1]


def _estimate_edge(
    tech_signals: Dict[str, Any], sentiment_score: float
) -> tuple[float, float]:
    """
    Estimate win probability and payoff ratio from available signals.
    This is a heuristic — in production, these would come from backtest stats.
    """
    composite_score = tech_signals.get("composite_score", 0.0)

    # Base win probability centered at 50%
    # Shift by technical score and sentiment
    combined_signal = composite_score * 0.6 + sentiment_score * 0.4
    win_prob = 0.50 + combined_signal * 0.20  # Maps [-1,1] → [0.30, 0.70]
    win_prob = max(0.30, min(0.70, win_prob))

    # Payoff ratio: assume slightly asymmetric (risk less, gain more)
    # Better signals → better expected payoff
    payoff_ratio = 1.5 + abs(combined_signal) * 0.5  # Range [1.5, 2.0]

    return win_prob, payoff_ratio


def _volatility_adjustment(atr: float, current_price: float) -> float:
    """
    Scale position inversely with volatility.
    Higher ATR relative to price → smaller position.
    """
    if current_price <= 0 or atr <= 0:
        return 1.0

    # ATR as percentage of price
    atr_pct = atr / current_price

    # Typical ATR% for equities is 1-3%
    # Scale: low vol (1%) → 1.2x, normal (2%) → 1.0x, high (3%+) → 0.7x
    if atr_pct <= 0.01:
        return 1.2
    elif atr_pct <= 0.02:
        return 1.0
    elif atr_pct <= 0.03:
        return 0.8
    else:
        return max(0.5, 1.0 - (atr_pct - 0.02) * 10)


def _calculate_exits(
    current_price: float, atr: float, tech_signals: Dict[str, Any]
) -> tuple[float, float]:
    """
    Calculate stop-loss and take-profit levels.
    Uses ATR-based stops when available, falls back to percentage-based.
    """
    if atr > 0:
        # ATR-based stops: 2x ATR for stop-loss, 3x ATR for take-profit
        stop_loss = current_price - (2.0 * atr)
        take_profit = current_price + (3.0 * atr)
    else:
        # Fallback: percentage-based
        stop_loss = current_price * 0.97   # 3% stop
        take_profit = current_price * 1.05  # 5% target

    # Adjust based on Bollinger Bands if available
    bb_lower = tech_signals.get("bb_lower")
    bb_upper = tech_signals.get("bb_upper")

    if bb_lower and bb_lower > 0:
        stop_loss = max(stop_loss, bb_lower * 0.99)

    if bb_upper and bb_upper > 0:
        take_profit = min(take_profit, bb_upper * 1.01)

    return round(stop_loss, 2), round(take_profit, 2)


def _zero_risk_output() -> Dict[str, Any]:
    """Return a zero-risk output (no trade)."""
    return {
        "position_size": 0,
        "kelly_fraction": 0.0,
        "risk_reward_ratio": 0.0,
        "max_position_value": 0.0,
    }