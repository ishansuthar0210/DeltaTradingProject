"""
LangGraph StateGraph definition for the trading pipeline.

This is the core orchestration engine that wires all agents together
with conditional edges forming the feedback loop.

Flow:
  START → Researcher → TechnicalAnalyst → RiskManager → PortfolioManager
       → (conditional) → PaperBroker (execute) → END
                       → Backtester (retrain) → Researcher (loop back)
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Literal

from langgraph.graph import StateGraph, START, END

from orchestrator.state import TradingState
from agents.researcher import researcher_agent
from agents.technical_analyst import technical_analyst_agent
from agents.risk_manager import risk_manager_agent
from agents.portfolio_manager import portfolio_manager_agent
from api.websocket import broadcast_status
from config import settings

logger = logging.getLogger(__name__)


# ── Conditional Edge Function ─────────────────────────────────────────────────

def should_execute_or_retrain(state: TradingState) -> Literal["execute", "retrain"]:
    """
    Decide whether to execute the trade or loop back for retraining.

    Returns "execute" if performance is acceptable.
    Returns "retrain" if the Portfolio Manager flagged issues and
    we haven't exceeded the max iteration count.
    """
    performance_ok = state.get("performance_acceptable", True)
    iteration = state.get("iteration", 0)
    max_iterations = settings.max_retrain_iterations

    if not performance_ok and iteration < max_iterations:
        logger.info(
            f"[Graph] Feedback loop triggered — iteration {iteration}/{max_iterations}"
        )
        return "retrain"

    if iteration >= max_iterations:
        logger.warning(
            f"[Graph] Max iterations ({max_iterations}) reached — forcing execution"
        )

    return "execute"


# ── Execution Node ────────────────────────────────────────────────────────────

def execute_trade_node(state: TradingState) -> Dict[str, Any]:
    """
    Execute the trade via PaperBroker and return results.
    This is a LangGraph node, not a direct broker call — keeps the graph pure.
    """
    from broker.paper_broker import PaperBroker
    from database.models import TradeSignal, TradeAction

    ticker = state.get("ticker", "UNKNOWN")
    broadcast_status("execute", ticker, f"Executing trade for {ticker}...")

    trade_signal_data = state.get("trade_signal", {})
    portfolio_state = state.get("portfolio_state", {})

    if not trade_signal_data:
        logger.warning("[Execute] No trade signal to execute")
        return {
            "execution_result": {},
            "pipeline_status": "completed",
        }

    # Reconstruct TradeSignal from dict
    signal = TradeSignal(**trade_signal_data)

    if signal.action == TradeAction.HOLD:
        logger.info(f"[Execute] HOLD signal for {signal.ticker} — no trade executed")
        return {
            "execution_result": {"action": "HOLD", "ticker": signal.ticker},
            "pipeline_status": "completed",
        }

    # Execute via PaperBroker
    broker = PaperBroker()
    broker.load_state(portfolio_state)

    result = broker.execute_trade(signal)
    updated_portfolio = broker.get_portfolio_snapshot()

    logger.info(
        f"[Execute] Trade executed: {result.action.value} {result.ticker} — "
        f"filled {result.filled_quantity} @ ${result.fill_price:.2f}"
    )

    return {
        "execution_result": result.model_dump(mode="json"),
        "portfolio_state": updated_portfolio,
        "pipeline_status": "completed",
    }


# ── Backtester Feedback Node ─────────────────────────────────────────────────

def backtester_feedback_node(state: TradingState) -> Dict[str, Any]:
    """
    When the feedback loop is triggered, run the backtester to
    analyze recent performance and store feedback in ChromaDB.
    """
    from backtester.backtester import Backtester

    ticker = state.get("ticker", "AAPL")
    broadcast_status("backtester", ticker, f"Analyzing performance for {ticker}...")

    feedback_notes = state.get("feedback_notes", [])

    logger.info(
        f"[Backtester] Running feedback analysis for {ticker} — "
        f"notes: {feedback_notes}"
    )

    bt = Backtester()
    bt.analyze_and_store_feedback(ticker)

    return {
        "feedback_notes": feedback_notes,
        "pipeline_status": "retrain",
    }


# ── Graph Construction ────────────────────────────────────────────────────────

def build_trading_graph() -> StateGraph:
    """
    Construct and compile the LangGraph trading pipeline.

    Returns a compiled graph ready for invocation.
    """
    graph = StateGraph(TradingState)

    # ── Register Nodes ────────────────────────────────────────────────────
    graph.add_node("researcher", researcher_agent)
    graph.add_node("technical_analyst", technical_analyst_agent)
    graph.add_node("risk_manager", risk_manager_agent)
    graph.add_node("portfolio_manager", portfolio_manager_agent)
    graph.add_node("execute_trade", execute_trade_node)
    graph.add_node("backtester_feedback", backtester_feedback_node)

    # ── Linear Flow ───────────────────────────────────────────────────────
    graph.add_edge(START, "researcher")
    graph.add_edge("researcher", "technical_analyst")
    graph.add_edge("technical_analyst", "risk_manager")
    graph.add_edge("risk_manager", "portfolio_manager")

    # ── Conditional Edge (Feedback Loop) ──────────────────────────────────
    graph.add_conditional_edges(
        "portfolio_manager",
        should_execute_or_retrain,
        {
            "execute": "execute_trade",
            "retrain": "backtester_feedback",
        },
    )

    # ── Feedback loop back to researcher ──────────────────────────────────
    graph.add_edge("backtester_feedback", "researcher")

    # ── Terminal edge ─────────────────────────────────────────────────────
    graph.add_edge("execute_trade", END)

    logger.info("[Graph] Trading pipeline graph compiled successfully")
    return graph


# ── Compiled Pipeline (singleton) ─────────────────────────────────────────────

trading_pipeline = build_trading_graph().compile()


def run_pipeline(ticker: str, portfolio_state: dict = None) -> Dict[str, Any]:
    """
    Convenience function to run the full trading pipeline for a ticker.

    Args:
        ticker: Stock ticker symbol (e.g., "AAPL")
        portfolio_state: Optional current portfolio state dict

    Returns:
        Final state dict with all agent outputs and execution results
    """
    initial_state: TradingState = {
        "ticker": ticker,
        "iteration": 0,
        "performance_acceptable": True,
        "feedback_notes": [],
        "news_articles": [],
        "sentiment_score": 0.0,
        "sentiment_label": "NEUTRAL",
        "relevant_history": [],
        "technical_signals": {},
        "ohlcv_data": {},
        "position_size": 0,
        "kelly_fraction": 0.0,
        "risk_reward_ratio": 0.0,
        "max_position_value": 0.0,
        "trade_signal": {},
        "portfolio_state": portfolio_state or {
            "cash": settings.initial_capital,
            "positions": {},
            "total_value": settings.initial_capital,
        },
        "execution_result": {},
        "pipeline_status": "",
        "agent_outputs": {},
    }

    result = trading_pipeline.invoke(
        initial_state,
        {"recursion_limit": settings.max_retrain_iterations * 5 + 10},
    )

    logger.info(
        f"[Pipeline] Completed for {ticker} — "
        f"status={result.get('pipeline_status', 'unknown')}"
    )

    return result
