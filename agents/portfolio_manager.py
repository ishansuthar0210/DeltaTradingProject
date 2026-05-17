"""
Portfolio Manager Agent — The Brain — LangGraph node function.

Responsibilities:
  1. Synthesize all upstream signals (sentiment, technical, risk)
  2. Apply weighted scoring to generate a final trade decision
  3. Produce a structured TradeSignal JSON
  4. Evaluate performance history to decide if feedback loop is needed
  5. Return trade signal and portfolio state to the shared state
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict

from config import settings
from database.models import TradeAction, TradeSignal
from api.websocket import broadcast_status

logger = logging.getLogger(__name__)


def portfolio_manager_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LangGraph node: Portfolio management (decision) phase.

    Reads:  state["ticker"], state["sentiment_score"], state["sentiment_label"],
            state["technical_signals"], state["ohlcv_data"],
            state["position_size"], state["kelly_fraction"],
            state["risk_reward_ratio"], state["max_position_value"],
            state["relevant_history"], state["iteration"]
    Writes: state["trade_signal"], state["portfolio_state"],
            state["performance_acceptable"], state["feedback_notes"]
    """
    ticker = state.get("ticker", "AAPL")
    broadcast_status("portfolio_manager", ticker, f"Synthesizing decision for {ticker}...")
    logger.info(f"[PortfolioManager] Synthesizing decision for {ticker}")

    # ── Gather Inputs ─────────────────────────────────────────────────────
    sentiment_score = state.get("sentiment_score", 0.0)
    sentiment_label = state.get("sentiment_label", "NEUTRAL")
    tech_signals = state.get("technical_signals", {})
    ohlcv = state.get("ohlcv_data", {})
    position_size = state.get("position_size", 0)
    kelly_fraction = state.get("kelly_fraction", 0.0)
    risk_reward = state.get("risk_reward_ratio", 0.0)
    max_pos_value = state.get("max_position_value", 0.0)
    relevant_history = state.get("relevant_history", [])
    iteration = state.get("iteration", 0)

    current_price = ohlcv.get("latest_close", 0.0)
    atr = ohlcv.get("atr", 0.0)

    # ── 1. Weighted Composite Scoring ─────────────────────────────────────
    technical_score = tech_signals.get("composite_score", 0.0)
    risk_score = _compute_risk_score(kelly_fraction, risk_reward)

    weighted_score = (
        settings.weight_technical * technical_score
        + settings.weight_sentiment * sentiment_score
        + settings.weight_risk * risk_score
    )

    # ── 2. Apply Historical Context Adjustment ────────────────────────────
    history_adjustment = _evaluate_historical_context(relevant_history)
    adjusted_score = weighted_score + history_adjustment
    adjusted_score = max(-1.0, min(1.0, adjusted_score))

    # ── 3. Generate Decision ──────────────────────────────────────────────
    if adjusted_score > 0.00 and position_size > 0:
        action = TradeAction.BUY
        confidence = min(adjusted_score, 1.0)
    elif adjusted_score < -0.05:
        action = TradeAction.SELL
        confidence = min(abs(adjusted_score), 1.0)
    else:
        action = TradeAction.HOLD
        confidence = 1.0 - abs(adjusted_score)

    # ── 4. Calculate Stop-Loss / Take-Profit ──────────────────────────────
    if atr > 0 and current_price > 0:
        stop_loss = round(current_price - 2.0 * atr, 2)
        take_profit = round(current_price + 3.0 * atr, 2)
    else:
        stop_loss = round(current_price * 0.97, 2)
        take_profit = round(current_price * 1.05, 2)

    # ── 5. Build Trade Signal ─────────────────────────────────────────────
    # Get impact headline from researcher agent_outputs
    prev_outputs = state.get("agent_outputs", {})
    researcher_data = prev_outputs.get("researcher", {})
    impact_headline = researcher_data.get("top_headline", "")
    relevance_score = researcher_data.get("relevance_score", 0.0)

    reasoning = _build_reasoning(
        ticker, action, adjusted_score,
        sentiment_label, sentiment_score,
        tech_signals, kelly_fraction, risk_reward,
        history_adjustment, iteration,
    )

    trade_signal = TradeSignal(
        ticker=ticker,
        action=action,
        confidence=round(confidence, 4),
        quantity=position_size if action == TradeAction.BUY else 0,
        entry_price=current_price,
        stop_loss=stop_loss,
        take_profit=take_profit,
        reasoning=reasoning,
        impact_headline=impact_headline,
        relevance_score=relevance_score,
        timestamp=datetime.utcnow(),
    )

    # ── 6. Performance Check (Feedback Loop Decision) ─────────────────────
    performance_acceptable = True
    feedback_notes = []

    if iteration > 0:
        # After a retrain loop, accept the result to avoid infinite cycles
        logger.info(f"[PortfolioManager] Iteration {iteration} — accepting result")
    else:
        # On first pass, check if the signal quality warrants a review
        if confidence < 0.30 and action != TradeAction.HOLD:
            performance_acceptable = False
            feedback_notes.append(
                f"Low confidence ({confidence:.2f}) on {action.value} signal. "
                f"Re-evaluating with updated historical context."
            )
            logger.info(f"[PortfolioManager] Low confidence — triggering feedback loop")

        if risk_reward < 1.0 and action == TradeAction.BUY:
            performance_acceptable = False
            feedback_notes.append(
                f"Poor risk/reward ratio ({risk_reward:.2f}). "
                f"Need better entry or risk parameters."
            )
            logger.info(f"[PortfolioManager] Poor R:R — triggering feedback loop")

    # ── 7. Portfolio State ────────────────────────────────────────────────
    portfolio_state = state.get("portfolio_state", {
        "cash": settings.initial_capital,
        "positions": {},
        "total_value": settings.initial_capital,
    })

    # ── 8. Executive decision for UI ──────────────────────────────────────
    exec_decision = f"{action.value} {ticker} — {confidence:.0%} confidence"
    if action == TradeAction.BUY:
        exec_decision += f" — {position_size} shares @ ${current_price:.2f}"
    elif action == TradeAction.HOLD:
        exec_decision = f"HOLD {ticker} — insufficient edge ({adjusted_score:+.3f})"

    prev_outputs["portfolio"] = {
        "executive_decision": exec_decision,
        "confidence": confidence,
        "action": action.value,
    }

    logger.info(
        f"[PortfolioManager] {ticker}: {action.value} "
        f"(confidence={confidence:.3f}, score={adjusted_score:.3f}), "
        f"qty={position_size}, price=${current_price:.2f}"
        f"[PortfolioManager] Reasoning: {reasoning}"
    )

    return {
        "trade_signal": trade_signal.model_dump(mode="json"),
        "portfolio_state": portfolio_state,
        "performance_acceptable": performance_acceptable,
        "feedback_notes": feedback_notes,
        "iteration": iteration + 1,
        "agent_outputs": prev_outputs,
    }


# ── Private Helpers ───────────────────────────────────────────────────────────

def _compute_risk_score(kelly_fraction: float, risk_reward: float) -> float:
    """
    Convert risk parameters into a [-1, 1] score.
    High Kelly + high R:R → positive score.
    """
    # Kelly > 0 means positive edge
    kelly_component = min(kelly_fraction * 2, 1.0)  # Scale 0-0.5 → 0-1.0

    # R:R > 2 is good, < 1 is bad
    rr_component = (risk_reward - 1.5) / 1.5  # Centers at 1.5
    rr_component = max(-1.0, min(1.0, rr_component))

    return (kelly_component * 0.5 + rr_component * 0.5)


def _evaluate_historical_context(history: list) -> float:
    """
    Adjust score based on RAG-retrieved historical context.
    If similar news previously led to losses, reduce confidence.
    """
    if not history:
        return 0.0

    caution_count = sum(1 for h in history if "CAUTION" in str(h).upper())
    loss_count = sum(1 for h in history if "loss" in str(h).lower())

    # Each caution/loss indicator pulls the score toward 0 (HOLD)
    adjustment = -(caution_count * 0.05 + loss_count * 0.03)
    return max(-0.15, adjustment)


def _build_reasoning(
    ticker: str,
    action: TradeAction,
    score: float,
    sentiment_label: str,
    sentiment_score: float,
    tech_signals: dict,
    kelly: float,
    risk_reward: float,
    history_adj: float,
    iteration: int,
) -> str:
    """Build a human-readable reasoning string for the trade signal."""
    parts = [
        f"Decision: {action.value} {ticker}",
        f"Composite Score: {score:.3f}",
        f"Sentiment: {sentiment_label} ({sentiment_score:+.3f})",
        f"Technical: {tech_signals.get('composite_signal', 'N/A')} "
        f"(RSI={tech_signals.get('rsi', 'N/A')}, MACD={tech_signals.get('macd_signal', 'N/A')})",
        f"Kelly: {kelly:.3f}, R:R={risk_reward:.2f}",
    ]

    if history_adj != 0:
        parts.append(f"Historical adjustment: {history_adj:+.3f}")

    if iteration > 0:
        parts.append(f"Iteration: {iteration} (feedback loop)")

    return " | ".join(parts)
