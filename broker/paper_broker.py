"""
PaperBroker — Simulated trade execution engine.

Features:
  - Configurable slippage model (basis points)
  - Configurable commission model (per-trade fee)
  - Market and Limit order support
  - Position tracking with average entry price
  - P&L computation (realized + unrealized)
  - Equity curve generation
  - Trade history persistence via DuckDB
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import settings
from database.models import (
    Position,
    PortfolioSnapshot,
    TradeAction,
    TradeResult,
    TradeSignal,
)

logger = logging.getLogger(__name__)


class PaperBroker:
    """
    Simulates a brokerage for paper trading.

    Tracks positions, applies slippage and commissions, maintains
    a trade log, and generates equity curve snapshots.
    """

    def __init__(
        self,
        initial_capital: Optional[float] = None,
        slippage_bps: Optional[float] = None,
        commission: Optional[float] = None,
    ):
        self.initial_capital = initial_capital or settings.initial_capital
        self.cash = self.initial_capital
        self.slippage_bps = slippage_bps or settings.slippage_bps
        self.commission = commission or settings.commission_per_trade

        # Positions: ticker → Position
        self.positions: Dict[str, Position] = {}

        # Trade history
        self.trade_history: List[TradeResult] = []

        # Equity curve snapshots
        self.snapshots: List[PortfolioSnapshot] = []

        # Record initial snapshot
        self._record_snapshot()

    # ── Core Execution ────────────────────────────────────────────────────────

    def execute_trade(self, signal: TradeSignal) -> TradeResult:
        """
        Execute a trade based on a TradeSignal.

        Applies slippage and commissions to simulate realistic execution.
        Returns a TradeResult with fill details.
        """
        trade_id = str(uuid.uuid4())[:8]

        if signal.action == TradeAction.HOLD:
            return TradeResult(
                trade_id=trade_id,
                ticker=signal.ticker,
                action=TradeAction.HOLD,
                requested_quantity=0,
                filled_quantity=0,
                requested_price=signal.entry_price,
                fill_price=signal.entry_price,
                slippage=0.0,
                commission=0.0,
                total_cost=0.0,
                success=True,
                message="HOLD — no trade executed",
            )

        if signal.action == TradeAction.BUY:
            return self._execute_buy(trade_id, signal)
        else:
            return self._execute_sell(trade_id, signal)

    def _execute_buy(self, trade_id: str, signal: TradeSignal) -> TradeResult:
        """Execute a buy order with slippage."""
        # Apply slippage (price moves up for buys)
        slippage_factor = 1 + (self.slippage_bps / 10_000)
        fill_price = round(signal.entry_price * slippage_factor, 4)
        slippage = round(fill_price - signal.entry_price, 4)

        # Calculate cost
        total_cost = fill_price * signal.quantity + self.commission

        # Check if we have enough cash
        if total_cost > self.cash:
            # Reduce quantity to fit budget
            max_shares = int((self.cash - self.commission) / fill_price)
            if max_shares <= 0:
                return TradeResult(
                    trade_id=trade_id,
                    ticker=signal.ticker,
                    action=TradeAction.BUY,
                    requested_quantity=signal.quantity,
                    filled_quantity=0,
                    requested_price=signal.entry_price,
                    fill_price=fill_price,
                    slippage=slippage,
                    commission=0.0,
                    total_cost=0.0,
                    success=False,
                    message="Insufficient funds",
                )
            filled_qty = max_shares
        else:
            filled_qty = signal.quantity

        total_cost = fill_price * filled_qty + self.commission

        # Update cash
        self.cash -= total_cost

        # Update position
        if signal.ticker in self.positions:
            pos = self.positions[signal.ticker]
            # Calculate new average entry price
            total_shares = pos.quantity + filled_qty
            if total_shares > 0:
                new_avg = (
                    (pos.avg_entry_price * pos.quantity + fill_price * filled_qty)
                    / total_shares
                )
            else:
                new_avg = fill_price
            pos.quantity = total_shares
            pos.avg_entry_price = round(new_avg, 4)
            pos.current_price = fill_price
        else:
            self.positions[signal.ticker] = Position(
                ticker=signal.ticker,
                quantity=filled_qty,
                avg_entry_price=fill_price,
                current_price=fill_price,
            )

        result = TradeResult(
            trade_id=trade_id,
            ticker=signal.ticker,
            action=TradeAction.BUY,
            requested_quantity=signal.quantity,
            filled_quantity=filled_qty,
            requested_price=signal.entry_price,
            fill_price=fill_price,
            slippage=slippage,
            commission=self.commission,
            total_cost=round(total_cost, 2),
            success=True,
            message=f"Bought {filled_qty} shares at ${fill_price:.4f}",
        )

        self.trade_history.append(result)
        self._persist_trade(result)
        self._record_snapshot()

        logger.info(
            f"[PaperBroker] BUY {filled_qty} {signal.ticker} @ ${fill_price:.2f} "
            f"(slippage: ${slippage:.4f}, commission: ${self.commission:.2f})"
        )

        return result

    def _execute_sell(self, trade_id: str, signal: TradeSignal) -> TradeResult:
        """Execute a sell order with slippage."""
        pos = self.positions.get(signal.ticker)

        if not pos or pos.quantity <= 0:
            return TradeResult(
                trade_id=trade_id,
                ticker=signal.ticker,
                action=TradeAction.SELL,
                requested_quantity=signal.quantity,
                filled_quantity=0,
                requested_price=signal.entry_price,
                fill_price=signal.entry_price,
                slippage=0.0,
                commission=0.0,
                total_cost=0.0,
                success=False,
                message=f"No position to sell for {signal.ticker}",
            )

        # Apply slippage (price moves down for sells)
        slippage_factor = 1 - (self.slippage_bps / 10_000)
        fill_price = round(signal.entry_price * slippage_factor, 4)
        slippage = round(signal.entry_price - fill_price, 4)

        # Sell all shares in position
        filled_qty = pos.quantity
        revenue = fill_price * filled_qty - self.commission

        # Calculate realized P&L
        realized_pnl = (fill_price - pos.avg_entry_price) * filled_qty - self.commission
        pos.realized_pnl += realized_pnl

        # Update cash
        self.cash += revenue

        # Clear position
        pos.quantity = 0
        pos.current_price = fill_price

        result = TradeResult(
            trade_id=trade_id,
            ticker=signal.ticker,
            action=TradeAction.SELL,
            requested_quantity=signal.quantity,
            filled_quantity=filled_qty,
            requested_price=signal.entry_price,
            fill_price=fill_price,
            slippage=slippage,
            commission=self.commission,
            total_cost=round(revenue, 2),
            success=True,
            message=f"Sold {filled_qty} shares at ${fill_price:.4f} (PnL: ${realized_pnl:.2f})",
        )

        self.trade_history.append(result)
        self._persist_trade(result)
        self._record_snapshot()

        logger.info(
            f"[PaperBroker] SELL {filled_qty} {signal.ticker} @ ${fill_price:.2f} "
            f"(PnL: ${realized_pnl:.2f})"
        )

        return result

    # ── Portfolio State ───────────────────────────────────────────────────────

    def update_prices(self, prices: Dict[str, float]) -> None:
        """Update current prices for all positions."""
        for ticker, price in prices.items():
            if ticker in self.positions:
                pos = self.positions[ticker]
                pos.current_price = price
                pos.unrealized_pnl = (price - pos.avg_entry_price) * pos.quantity

    def get_portfolio_value(self) -> float:
        """Calculate total portfolio value (cash + positions)."""
        positions_value = sum(
            pos.current_price * pos.quantity
            for pos in self.positions.values()
            if pos.quantity > 0
        )
        return self.cash + positions_value

    def get_portfolio_snapshot(self) -> Dict[str, Any]:
        """Get current portfolio state as a dict."""
        total_value = self.get_portfolio_value()
        total_pnl = total_value - self.initial_capital

        return {
            "cash": round(self.cash, 2),
            "positions": {
                ticker: {
                    "quantity": pos.quantity,
                    "avg_entry_price": pos.avg_entry_price,
                    "current_price": pos.current_price,
                    "unrealized_pnl": round(pos.unrealized_pnl, 2),
                    "realized_pnl": round(pos.realized_pnl, 2),
                }
                for ticker, pos in self.positions.items()
                if pos.quantity > 0
            },
            "total_value": round(total_value, 2),
            "total_pnl": round(total_pnl, 2),
            "total_pnl_pct": round((total_pnl / self.initial_capital) * 100, 4),
        }

    def get_equity_curve(self) -> List[Dict[str, Any]]:
        """Get equity curve data points."""
        return [
            {
                "timestamp": s.timestamp.isoformat(),
                "total_value": s.total_value,
                "cash": s.cash,
                "pnl_pct": s.total_pnl_pct,
            }
            for s in self.snapshots
        ]

    # ── State Serialization ───────────────────────────────────────────────────

    def load_state(self, state: Dict[str, Any]) -> None:
        """Load portfolio state from a dict (used when resuming)."""
        self.cash = state.get("cash", self.initial_capital)
        positions_data = state.get("positions", {})

        self.positions = {}
        for ticker, pos_data in positions_data.items():
            if isinstance(pos_data, dict):
                self.positions[ticker] = Position(
                    ticker=ticker,
                    quantity=pos_data.get("quantity", 0),
                    avg_entry_price=pos_data.get("avg_entry_price", 0.0),
                    current_price=pos_data.get("current_price", 0.0),
                    unrealized_pnl=pos_data.get("unrealized_pnl", 0.0),
                    realized_pnl=pos_data.get("realized_pnl", 0.0),
                )

    # ── Private Helpers ───────────────────────────────────────────────────────

    def _record_snapshot(self) -> None:
        """Take a portfolio snapshot for equity curve tracking."""
        total_value = self.get_portfolio_value()
        total_pnl = total_value - self.initial_capital

        snapshot = PortfolioSnapshot(
            timestamp=datetime.utcnow(),
            cash=self.cash,
            positions=[
                pos for pos in self.positions.values() if pos.quantity > 0
            ],
            total_value=round(total_value, 2),
            total_pnl=round(total_pnl, 2),
            total_pnl_pct=round((total_pnl / self.initial_capital) * 100, 4),
        )
        self.snapshots.append(snapshot)

    def _persist_trade(self, result: TradeResult) -> None:
        """Persist trade to DuckDB."""
        try:
            from database.duckdb_store import MarketDataStore
            db = MarketDataStore()
            db.record_trade(result.model_dump(mode="json"))
        except Exception as e:
            logger.warning(f"Failed to persist trade: {e}")
