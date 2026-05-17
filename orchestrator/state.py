"""
Strictly-typed state schema for the LangGraph trading pipeline.
This TypedDict defines every field that flows between agent nodes.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, TypedDict


class TradingState(TypedDict, total=False):
    """
    Complete state schema passed between all LangGraph agent nodes.

    Each agent reads specific fields and writes to its own output fields.
    Using total=False so fields can be added incrementally by each node.
    """

    # ── Input ─────────────────────────────────────────────────────────────
    ticker: str

    # ── Researcher Agent Output ───────────────────────────────────────────
    news_articles: List[Dict[str, Any]]       # List of article dicts
    sentiment_score: float                     # Aggregated score [-1, 1]
    sentiment_label: str                       # BULLISH / BEARISH / NEUTRAL
    relevant_history: List[str]                # RAG results from ChromaDB

    # ── Technical Analyst Agent Output ────────────────────────────────────
    technical_signals: Dict[str, Any]          # TechnicalSignals as dict
    ohlcv_data: Dict[str, Any]                # Latest OHLCV summary + ATR

    # ── Risk Manager Agent Output ─────────────────────────────────────────
    position_size: int                         # Number of shares
    kelly_fraction: float                      # Adjusted Kelly fraction
    risk_reward_ratio: float                   # Risk/Reward ratio
    max_position_value: float                  # Max $ to allocate

    # ── Portfolio Manager Agent Output ────────────────────────────────────
    trade_signal: Dict[str, Any]              # Serialized TradeSignal
    portfolio_state: Dict[str, Any]           # Current holdings + cash

    # ── Feedback Loop Control ─────────────────────────────────────────────
    iteration: int                             # Current loop iteration count
    performance_acceptable: bool               # Whether to proceed or retrain
    feedback_notes: List[str]                  # Notes for the next iteration

    # ── Execution Results ─────────────────────────────────────────────────
    execution_result: Dict[str, Any]          # TradeResult from PaperBroker
    pipeline_status: str                       # "completed" / "error" / "retrain"

    # ── Agent Intelligence (for UI) ──────────────────────────────────────
    agent_outputs: Dict[str, Any]             # Per-agent output for Live Intelligence Grid
