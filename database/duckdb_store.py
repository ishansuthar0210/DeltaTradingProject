"""
DuckDB-backed store for OHLCV time-series data and trade records.
Provides fast analytical queries on market data with zero-config persistence.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import duckdb
import pandas as pd

from config import settings

logger = logging.getLogger(__name__)


class MarketDataStore:
    """
    Manages OHLCV market data and trade history in DuckDB.

    DuckDB runs in-process (no server needed) and provides excellent
    analytical performance for time-series queries.
    """

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or settings.duckdb_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(self.db_path)
        self._init_tables()

    def _init_tables(self):
        """Create tables if they don't exist."""
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS ohlcv (
                ticker      VARCHAR NOT NULL,
                date        TIMESTAMP NOT NULL,
                open        DOUBLE,
                high        DOUBLE,
                low         DOUBLE,
                close       DOUBLE,
                volume      DOUBLE,
                updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (ticker, date)
            )
        """)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                trade_id            VARCHAR PRIMARY KEY,
                ticker              VARCHAR NOT NULL,
                action              VARCHAR NOT NULL,
                requested_quantity  INTEGER,
                filled_quantity     INTEGER,
                requested_price     DOUBLE,
                fill_price          DOUBLE,
                slippage            DOUBLE,
                commission          DOUBLE,
                total_cost          DOUBLE,
                timestamp           TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                success             BOOLEAN DEFAULT TRUE,
                message             VARCHAR DEFAULT '',
                agent_reasoning     VARCHAR DEFAULT '',
                impact_headline     VARCHAR DEFAULT ''
            )
        """)
        # Migrate: add columns if missing (for existing DBs)
        for col, typ in [("agent_reasoning", "VARCHAR DEFAULT ''"), ("impact_headline", "VARCHAR DEFAULT ''"), ("trade_source", "VARCHAR DEFAULT 'AI'")]:
            try:
                self.conn.execute(f"ALTER TABLE trades ADD COLUMN {col} {typ}")
            except Exception:
                pass  # Column already exists
        # Create sequence first, then table that references it
        self.conn.execute("CREATE SEQUENCE IF NOT EXISTS snapshot_seq START 1")
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS portfolio_snapshots (
                id          INTEGER PRIMARY KEY DEFAULT nextval('snapshot_seq'),
                timestamp   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                cash        DOUBLE,
                total_value DOUBLE,
                total_pnl   DOUBLE,
                total_pnl_pct DOUBLE,
                positions_json VARCHAR
            )
        """)

    # ── OHLCV Operations ──────────────────────────────────────────────────────

    def upsert_ohlcv(self, ticker: str, df: pd.DataFrame) -> int:
        """
        Insert or update OHLCV data from a DataFrame.

        Expects columns: open, high, low, close, volume (lowercase).
        Index should be DatetimeIndex.
        Returns number of rows upserted.
        """
        if df.empty:
            return 0

        df = df.copy()
        df["ticker"] = ticker
        df["updated_at"] = datetime.utcnow()

        if isinstance(df.index, pd.DatetimeIndex):
            df = df.reset_index()
            date_col = df.columns[0]
            df = df.rename(columns={date_col: "date"})

        cols = ["ticker", "date", "open", "high", "low", "close", "volume", "updated_at"]
        df = df[[c for c in cols if c in df.columns]]

        # Use INSERT OR REPLACE via temp table approach
        self.conn.execute("CREATE TEMP TABLE IF NOT EXISTS ohlcv_staging AS SELECT * FROM ohlcv WHERE 1=0")
        self.conn.execute("DELETE FROM ohlcv_staging")
        self.conn.execute("INSERT INTO ohlcv_staging SELECT * FROM df")
        self.conn.execute("""
            INSERT OR REPLACE INTO ohlcv
            SELECT * FROM ohlcv_staging
        """)
        self.conn.execute("DROP TABLE IF EXISTS ohlcv_staging")

        row_count = len(df)
        logger.info(f"Upserted {row_count} OHLCV rows for {ticker}")
        return row_count

    def get_ohlcv(
        self,
        ticker: str,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> pd.DataFrame:
        """Retrieve OHLCV data for a ticker within an optional date range."""
        query = "SELECT date, open, high, low, close, volume FROM ohlcv WHERE ticker = ?"
        params: list = [ticker]

        if start:
            query += " AND date >= ?"
            params.append(start)
        if end:
            query += " AND date <= ?"
            params.append(end)

        query += " ORDER BY date ASC"

        df = self.conn.execute(query, params).fetchdf()
        if not df.empty:
            df = df.set_index("date")
        return df

    def get_latest_price(self, ticker: str) -> Optional[float]:
        """Get the most recent close price for a ticker."""
        result = self.conn.execute(
            "SELECT close FROM ohlcv WHERE ticker = ? ORDER BY date DESC LIMIT 1",
            [ticker],
        ).fetchone()
        return result[0] if result else None

    # ── Trade Operations ──────────────────────────────────────────────────────

    def record_trade(self, trade: dict) -> None:
        """Record a completed trade."""
        self.conn.execute("""
            INSERT INTO trades (
                trade_id, ticker, action, requested_quantity, filled_quantity,
                requested_price, fill_price, slippage, commission, total_cost,
                timestamp, success, message, agent_reasoning, impact_headline, trade_source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            trade["trade_id"], trade["ticker"], trade["action"],
            trade["requested_quantity"], trade["filled_quantity"],
            trade["requested_price"], trade["fill_price"],
            trade["slippage"], trade["commission"], trade["total_cost"],
            trade.get("timestamp", datetime.utcnow()),
            trade.get("success", True), trade.get("message", ""),
            trade.get("agent_reasoning", ""), trade.get("impact_headline", ""),
            trade.get("trade_source", "AI"),
        ])
        logger.info(f"Recorded trade {trade['trade_id']}: {trade['action']} {trade['ticker']}")
    def get_trades(self, ticker: Optional[str] = None, limit: int = 100) -> List[dict]:
        """Retrieve trade history."""
        query = "SELECT * FROM trades"
        params: list = []
        if ticker:
            query += " WHERE ticker = ?"
            params.append(ticker)
        query += " ORDER BY timestamp DESC LIMIT ?"
        params.append(limit)

        result = self.conn.execute(query, params).fetchdf()
        return result.to_dict("records") if not result.empty else []

    def get_recent_trades(self, n: int = 20) -> List[dict]:
        """Get the N most recent trades across all tickers."""
        result = self.conn.execute(
            "SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?", [n]
        ).fetchdf()
        return result.to_dict("records") if not result.empty else []

    def search_trades(self, query: str, limit: int = 50) -> List[dict]:
        """Search trades by ticker, action, reasoning, or headline text."""
        q = f"%{query}%"
        result = self.conn.execute("""
            SELECT * FROM trades
            WHERE ticker ILIKE ? OR action ILIKE ? OR message ILIKE ?
               OR agent_reasoning ILIKE ? OR impact_headline ILIKE ?
            ORDER BY timestamp DESC LIMIT ?
        """, [q, q, q, q, q, limit]).fetchdf()
        return result.to_dict("records") if not result.empty else []

    def get_ohlcv_json(self, ticker: str, limit: int = 365) -> List[dict]:
        """Return OHLCV data as JSON for the TradingView chart."""
        result = self.conn.execute("""
            SELECT date AS time, open, high, low, close, volume
            FROM ohlcv WHERE ticker = ?
            ORDER BY date ASC LIMIT ?
        """, [ticker, limit]).fetchdf()
        if result.empty:
            return []
        # Convert timestamps to Unix seconds for lightweight-charts
        result["time"] = pd.to_datetime(result["time"]).map(lambda x: int(x.timestamp()))
        return result.to_dict("records")

    # ── Portfolio Snapshots ───────────────────────────────────────────────────

    def record_snapshot(self, snapshot: dict) -> None:
        """Record a portfolio snapshot."""
        import json
        self.conn.execute("""
            INSERT INTO portfolio_snapshots (timestamp, cash, total_value, total_pnl, total_pnl_pct, positions_json)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [
            snapshot.get("timestamp", datetime.utcnow()),
            snapshot["cash"],
            snapshot["total_value"],
            snapshot.get("total_pnl", 0.0),
            snapshot.get("total_pnl_pct", 0.0),
            json.dumps(snapshot.get("positions", [])),
        ])

    def get_equity_curve(self) -> List[dict]:
        """Get portfolio value over time for equity curve plotting."""
        result = self.conn.execute(
            "SELECT timestamp, total_value, cash, total_pnl_pct FROM portfolio_snapshots ORDER BY timestamp ASC"
        ).fetchdf()
        return result.to_dict("records") if not result.empty else []

    # ── Cleanup ───────────────────────────────────────────────────────────────

    def close(self):
        """Close the DuckDB connection."""
        self.conn.close()
        logger.info("DuckDB connection closed")
