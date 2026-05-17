"""
AI Paper Trader — Entry Point

Starts the FastAPI server with uvicorn.
Initializes all data stores on startup.

Usage:
    python main.py
    python main.py --port 8000 --host 0.0.0.0
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# ── Ensure project root is on path ───────────────────────────────────────────
PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

# ── Logging Setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s │ %(name)-28s │ %(levelname)-7s │ %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")


def init_stores():
    """Initialize data stores (create directories, tables, collections)."""
    from config import DATA_DIR

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logger.info(f"Data directory: {DATA_DIR}")

    # Initialize DuckDB
    try:
        from database.duckdb_store import MarketDataStore
        db = MarketDataStore()
        logger.info("✓ DuckDB initialized")
        db.close()
    except Exception as e:
        logger.error(f"✗ DuckDB init failed: {e}")

    # Initialize ChromaDB
    try:
        from database.chroma_store import NewsVectorStore
        chroma = NewsVectorStore()
        stats = chroma.get_stats()
        logger.info(f"✓ ChromaDB initialized — {stats}")
    except Exception as e:
        logger.error(f"✗ ChromaDB init failed: {e}")


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="AI Paper Trader Server")
    parser.add_argument("--host", default=None, help="Host to bind to")
    parser.add_argument("--port", type=int, default=None, help="Port to bind to")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload")
    args = parser.parse_args()

    from config import settings

    host = args.host or settings.api_host
    port = args.port or settings.api_port

    logger.info("=" * 60)
    logger.info(f"  {settings.app_name}")
    logger.info(f"  Multi-Agent Equity Trading System")
    logger.info("=" * 60)
    logger.info(f"  Watchlist:  {settings.watchlist}")
    logger.info(f"  Capital:    ${settings.initial_capital:,.2f}")
    logger.info(f"  Kelly:      {settings.kelly_fraction} (fractional)")
    logger.info(f"  Slippage:   {settings.slippage_bps} bps")
    logger.info(f"  Server:     http://{host}:{port}")
    logger.info(f"  Dashboard:  http://localhost:5173")
    logger.info("=" * 60)

    # Initialize stores
    init_stores()

    # Set loop for WebSocket manager
    import asyncio
    from api.websocket import ws_manager
    ws_manager.set_loop(asyncio.get_event_loop())

    # Start uvicorn
    import uvicorn

    uvicorn.run(
        "api.server:app",
        host=host,
        port=port,
        reload=args.reload,
        log_level="info",
    )


if __name__ == "__main__":
    main()
