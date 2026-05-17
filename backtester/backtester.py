"""
Backtester — Performance evaluation and feedback loop engine.

Responsibilities:
  1. Evaluate recent trade performance (Sharpe, win rate, drawdown)
  2. Identify which news sentiments led to losing trades
  3. Write annotated trade outcomes back to ChromaDB vector store
  4. Enable agents to "learn" by surfacing past mistakes in RAG queries

This module is the key to the feedback loop: it connects trade outcomes
back to the news articles that influenced those decisions.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import settings
from database.models import PerformanceMetrics

logger = logging.getLogger(__name__)


class Backtester:
    """
    Evaluates trading performance and feeds results back into the
    vector store for agent learning.
    """

    def __init__(self):
        self._db = None
        self._chroma = None

    @property
    def db(self):
        """Lazy-load DuckDB store."""
        if self._db is None:
            from database.duckdb_store import MarketDataStore
            self._db = MarketDataStore()
        return self._db

    @property
    def chroma(self):
        """Lazy-load ChromaDB store."""
        if self._chroma is None:
            from database.chroma_store import NewsVectorStore
            self._chroma = NewsVectorStore()
        return self._chroma

    # ── Performance Evaluation ────────────────────────────────────────────────

    def evaluate_performance(
        self,
        ticker: Optional[str] = None,
        n_trades: Optional[int] = None,
    ) -> PerformanceMetrics:
        """
        Evaluate performance of recent trades.

        Args:
            ticker: Optional filter by ticker
            n_trades: Number of recent trades to evaluate

        Returns:
            PerformanceMetrics with computed statistics
        """
        n_trades = n_trades or settings.feedback_lookback_trades
        trades = self.db.get_trades(ticker=ticker, limit=n_trades)

        if not trades:
            logger.info("[Backtester] No trades to evaluate")
            return PerformanceMetrics()

        # Filter to executed trades (not HOLDs)
        executed = [
            t for t in trades
            if t.get("action") in ("BUY", "SELL") and t.get("success", True)
        ]

        if not executed:
            return PerformanceMetrics()

        # ── Calculate P&L per trade pair ──────────────────────────────────
        pnls = self._calculate_trade_pnls(executed)

        if not pnls:
            return PerformanceMetrics(total_trades=len(executed))

        # ── Core Metrics ─────────────────────────────────────────────────
        winning = [p for p in pnls if p > 0]
        losing = [p for p in pnls if p < 0]

        total_return = sum(pnls)
        total_return_pct = (total_return / settings.initial_capital) * 100

        win_rate = len(winning) / len(pnls) if pnls else 0
        avg_win = sum(winning) / len(winning) if winning else 0
        avg_loss = sum(losing) / len(losing) if losing else 0

        # Profit factor
        gross_profit = sum(winning) if winning else 0
        gross_loss = abs(sum(losing)) if losing else 1  # Avoid division by zero
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

        # ── Sharpe Ratio ──────────────────────────────────────────────────
        sharpe = self._compute_sharpe(pnls)

        # ── Max Drawdown ──────────────────────────────────────────────────
        max_dd, max_dd_pct = self._compute_max_drawdown(pnls)

        metrics = PerformanceMetrics(
            total_trades=len(pnls),
            winning_trades=len(winning),
            losing_trades=len(losing),
            win_rate=round(win_rate, 4),
            total_return=round(total_return, 2),
            total_return_pct=round(total_return_pct, 4),
            sharpe_ratio=round(sharpe, 4),
            max_drawdown=round(max_dd, 2),
            max_drawdown_pct=round(max_dd_pct, 4),
            avg_win=round(avg_win, 2),
            avg_loss=round(avg_loss, 2),
            profit_factor=round(profit_factor, 4),
        )

        logger.info(
            f"[Backtester] Performance: {metrics.total_trades} trades, "
            f"Win Rate={metrics.win_rate:.1%}, "
            f"Sharpe={metrics.sharpe_ratio:.2f}, "
            f"Max DD={metrics.max_drawdown_pct:.1%}"
        )

        return metrics

    def is_performance_acceptable(self, metrics: PerformanceMetrics) -> bool:
        """
        Check if performance meets minimum thresholds.
        Returns False if retraining is warranted.
        """
        if metrics.total_trades < 5:
            return True  # Not enough data to judge

        checks = [
            (metrics.sharpe_ratio >= settings.min_sharpe_ratio,
             f"Sharpe {metrics.sharpe_ratio:.2f} < {settings.min_sharpe_ratio}"),
            (metrics.win_rate >= settings.min_win_rate,
             f"Win rate {metrics.win_rate:.1%} < {settings.min_win_rate:.1%}"),
            (metrics.max_drawdown_pct <= settings.max_drawdown_pct,
             f"Max DD {metrics.max_drawdown_pct:.1%} > {settings.max_drawdown_pct:.1%}"),
        ]

        failures = [msg for passed, msg in checks if not passed]

        if failures:
            logger.warning(
                f"[Backtester] Performance below thresholds: {'; '.join(failures)}"
            )
            return False

        return True

    # ── Feedback Loop ─────────────────────────────────────────────────────────

    def analyze_and_store_feedback(self, ticker: str) -> Dict[str, Any]:
        """
        Main feedback loop method:
          1. Evaluate recent performance
          2. Identify losing trades
          3. Link losses to news articles in ChromaDB
          4. Store feedback for future RAG retrieval

        This is called when the LangGraph conditional edge triggers a retrain.
        """
        metrics = self.evaluate_performance(ticker)

        trades = self.db.get_trades(ticker=ticker, limit=settings.feedback_lookback_trades)
        feedback_stored = 0

        # Find pairs of BUY → SELL to compute per-trade P&L
        buy_trades = [t for t in reversed(trades) if t.get("action") == "BUY"]
        sell_trades = [t for t in reversed(trades) if t.get("action") == "SELL"]

        for i, buy in enumerate(buy_trades):
            # Match with corresponding sell
            sell = sell_trades[i] if i < len(sell_trades) else None

            if sell:
                pnl = (
                    sell.get("fill_price", 0) * sell.get("filled_quantity", 0)
                    - buy.get("fill_price", 0) * buy.get("filled_quantity", 0)
                )
            else:
                pnl = 0  # Open position

            outcome = "profit" if pnl > 0 else ("loss" if pnl < 0 else "breakeven")

            # Find related news articles from ChromaDB
            related_news = self.chroma.query_similar(
                query_text=f"News for {ticker} around trade time",
                n_results=3,
                ticker=ticker,
            )
            news_ids = [n.get("id", "") for n in related_news if n.get("id")]

            # Store feedback
            self.chroma.add_trade_feedback(
                trade_id=buy.get("trade_id", f"trade_{i}"),
                ticker=ticker,
                action="BUY",
                outcome=outcome,
                pnl=pnl,
                news_ids=news_ids,
                reasoning=f"Trade pair P&L: ${pnl:.2f}",
            )
            feedback_stored += 1

        logger.info(
            f"[Backtester] Stored {feedback_stored} feedback entries for {ticker}"
        )

        return {
            "metrics": metrics.model_dump(),
            "feedback_stored": feedback_stored,
            "is_acceptable": self.is_performance_acceptable(metrics),
        }

    # ── Private Helpers ───────────────────────────────────────────────────────

    def _calculate_trade_pnls(self, trades: List[dict]) -> List[float]:
        """
        Calculate P&L from trade history.
        Groups BUY/SELL pairs to compute per-round-trip returns.
        """
        pnls = []
        buys = {}  # ticker → list of buy trades

        for trade in sorted(trades, key=lambda t: t.get("timestamp", "")):
            ticker = trade.get("ticker", "")
            action = trade.get("action", "")

            if action == "BUY":
                buys.setdefault(ticker, []).append(trade)
            elif action == "SELL" and ticker in buys and buys[ticker]:
                buy = buys[ticker].pop(0)
                buy_cost = buy.get("fill_price", 0) * buy.get("filled_quantity", 0)
                sell_revenue = trade.get("fill_price", 0) * trade.get("filled_quantity", 0)
                pnl = sell_revenue - buy_cost
                pnls.append(pnl)

        return pnls

    def _compute_sharpe(self, pnls: List[float], risk_free: float = 0.0) -> float:
        """Compute Sharpe ratio from P&L series."""
        if len(pnls) < 2:
            return 0.0

        mean_return = sum(pnls) / len(pnls)
        variance = sum((p - mean_return) ** 2 for p in pnls) / (len(pnls) - 1)
        std_dev = math.sqrt(variance) if variance > 0 else 1.0

        sharpe = (mean_return - risk_free) / std_dev
        # Annualize (assuming ~252 trading days)
        return sharpe * math.sqrt(252 / max(len(pnls), 1))

    def _compute_max_drawdown(self, pnls: List[float]) -> tuple[float, float]:
        """Compute maximum drawdown from P&L series."""
        if not pnls:
            return 0.0, 0.0

        cumulative = []
        total = settings.initial_capital
        for pnl in pnls:
            total += pnl
            cumulative.append(total)

        peak = cumulative[0]
        max_dd = 0.0

        for value in cumulative:
            peak = max(peak, value)
            drawdown = peak - value
            max_dd = max(max_dd, drawdown)

        max_dd_pct = max_dd / settings.initial_capital if settings.initial_capital > 0 else 0
        return max_dd, max_dd_pct
