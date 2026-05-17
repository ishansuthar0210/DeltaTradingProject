"""
FastAPI server — REST endpoints and WebSocket mount.

Endpoints:
  POST /api/run-pipeline     — Trigger the LangGraph pipeline for a ticker
  POST /api/test-signal      — Validation Lab: run pipeline with custom price override
  GET  /api/portfolio        — Current portfolio state
  GET  /api/trades           — Trade history
  GET  /api/search-trades    — Search trades (for Trade Journal)
  GET  /api/equity-curve     — Equity curve data
  GET  /api/ohlcv/{ticker}   — OHLCV candlestick data for TradingView chart
  GET  /api/agents/status    — Pipeline/agent status
  GET  /api/last-pipeline-detail — Full per-agent output breakdown
  GET  /api/performance      — Backtester performance metrics
  WS   /ws                   — Real-time WebSocket updates
"""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config import settings
from api.websocket import ws_manager

logger = logging.getLogger(__name__)


# ── FastAPI App ───────────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.app_name,
    description="Autonomous Multi-Agent Equity Trading System API",
    version="2.0.0",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request/Response Models ───────────────────────────────────────────────────

class PipelineRequest(BaseModel):
    ticker: str
    portfolio_state: Optional[dict] = None


class TestSignalRequest(BaseModel):
    ticker: str
    custom_price: float


class ManualTradeRequest(BaseModel):
    ticker: str
    action: str           # "BUY" or "SELL"
    quantity: Optional[int] = None  # If None, use default sizing


class PipelineResponse(BaseModel):
    status: str
    ticker: str
    trade_signal: dict = {}
    execution_result: dict = {}
    portfolio_state: dict = {}
    iterations: int = 0
    agent_outputs: dict = {}


# ── Shared State ──────────────────────────────────────────────────────────────

_pipeline_running = False
_last_pipeline_result = {}
_portfolio_state = {
    "cash": settings.initial_capital,
    "positions": {},
    "total_value": settings.initial_capital,
}


# ── REST Endpoints ────────────────────────────────────────────────────────────

@app.post("/api/run-pipeline", response_model=PipelineResponse)
async def run_pipeline_endpoint(request: PipelineRequest):
    """Trigger the full LangGraph trading pipeline for a ticker."""
    global _pipeline_running, _last_pipeline_result, _portfolio_state

    if _pipeline_running:
        raise HTTPException(status_code=409, detail="Pipeline is already running")

    _pipeline_running = True

    try:
        # Broadcast pipeline start
        await ws_manager.broadcast("agent_status", {
            "status": "running",
            "ticker": request.ticker,
            "agent": "researcher",
            "message": f"Starting pipeline for {request.ticker}",
        })

        # Run pipeline in thread to avoid blocking
        import sys
        import os
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        from orchestrator.graph import run_pipeline

        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: run_pipeline(
                request.ticker,
                request.portfolio_state or _portfolio_state,
            ),
        )

        _last_pipeline_result = result

        # Update shared portfolio state
        if result.get("portfolio_state"):
            _portfolio_state = result["portfolio_state"]

        """ 
        Broadcasts trade signal, portfolio update, and pipeline completion
        for the Dashbord to be updated real time
        """

        # Broadcast results
        await ws_manager.broadcast("trade_executed", {
            "ticker": request.ticker,
            "trade_signal": result.get("trade_signal", {}),
            "execution_result": result.get("execution_result", {}),
        })

        await ws_manager.broadcast("portfolio_update", {
            "portfolio": _portfolio_state,
        })

        await ws_manager.broadcast("pipeline_complete", {
            "ticker": request.ticker,
            "status": result.get("pipeline_status", "completed"),
            "iterations": result.get("iteration", 0),
            "agent_outputs": result.get("agent_outputs", {}),
            "trade_signal": result.get("trade_signal", {}),
        })

        return PipelineResponse(
            status=result.get("pipeline_status", "completed"),
            ticker=request.ticker,
            trade_signal=result.get("trade_signal", {}),
            execution_result=result.get("execution_result", {}),
            portfolio_state=_portfolio_state,
            iterations=result.get("iteration", 0),
            agent_outputs=result.get("agent_outputs", {}),
        )

    except Exception as e:
        logger.error(f"Pipeline error: {e}", exc_info=True)
        await ws_manager.broadcast("error", {
            "message": str(e),
            "ticker": request.ticker,
        })
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        _pipeline_running = False


@app.post("/api/test-signal")
async def test_signal_endpoint(request: TestSignalRequest):
    """
    Validation Lab: Run agents with a custom price override.
    Returns what the agents would decide at the given price without executing.
    """
    try:
        from agents.researcher import researcher_agent
        from agents.technical_analyst import technical_analyst_agent
        from agents.risk_manager import risk_manager_agent
        from agents.portfolio_manager import portfolio_manager_agent

        # Build a minimal state with the custom price
        state = {
            "ticker": request.ticker,
            "iteration": 0,
            "performance_acceptable": True,
            "feedback_notes": [],
            "news_articles": [],
            "sentiment_score": 0.0,
            "sentiment_label": "NEUTRAL",
            "relevant_history": [],
            "technical_signals": {},
            "ohlcv_data": {
                "ticker": request.ticker,
                "latest_close": request.custom_price,
                "latest_open": request.custom_price,
                "latest_high": request.custom_price * 1.01,
                "latest_low": request.custom_price * 0.99,
                "latest_volume": 0,
                "atr": request.custom_price * 0.02,
                "data_points": 1,
            },
            "position_size": 0,
            "kelly_fraction": 0.0,
            "risk_reward_ratio": 0.0,
            "max_position_value": 0.0,
            "trade_signal": {},
            "portfolio_state": _portfolio_state,
            "execution_result": {},
            "pipeline_status": "",
            "agent_outputs": {},
        }

        # Run agents sequentially (skip researcher for speed, use cached sentiment)
        def run_test():
            s = state.copy()
            # Quick researcher pass
            try:
                s.update(researcher_agent(s))
            except Exception as e:
                logger.warning(f"Test researcher failed: {e}")
                s["agent_outputs"] = s.get("agent_outputs", {})
                s["agent_outputs"]["researcher"] = {"top_headline": "N/A (test mode)", "relevance_score": 0}

            # Override OHLCV with custom price
            s["ohlcv_data"]["latest_close"] = request.custom_price
            s["technical_signals"] = s.get("technical_signals", {})
            s["technical_signals"]["composite_score"] = 0.0
            s["technical_signals"]["composite_signal"] = "HOLD"

            # Risk manager
            s.update(risk_manager_agent(s))

            # Portfolio manager (decision)
            s.update(portfolio_manager_agent(s))

            return s

        result = await asyncio.get_event_loop().run_in_executor(None, run_test)

        return {
            "ticker": request.ticker,
            "custom_price": request.custom_price,
            "trade_signal": result.get("trade_signal", {}),
            "agent_outputs": result.get("agent_outputs", {}),
        }

    except Exception as e:
        logger.error(f"Test signal error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/portfolio")
async def get_portfolio():
    """Get current portfolio state."""
    return _portfolio_state


@app.get("/api/trades")
async def get_trades(ticker: Optional[str] = None, limit: int = 50):
    """Get trade history."""
    try:
        from database.duckdb_store import MarketDataStore
        db = MarketDataStore()
        trades = db.get_trades(ticker=ticker, limit=limit)
        return {"trades": trades, "count": len(trades)}
    except Exception as e:
        return {"trades": [], "count": 0, "error": str(e)}


@app.get("/api/search-trades")
async def search_trades(q: str = "", limit: int = 50):
    """Search trades for the Trade Journal."""
    try:
        from database.duckdb_store import MarketDataStore
        db = MarketDataStore()
        if q:
            trades = db.search_trades(query=q, limit=limit)
        else:
            trades = db.get_trades(limit=limit)
        return {"trades": trades, "count": len(trades)}
    except Exception as e:
        return {"trades": [], "count": 0, "error": str(e)}


@app.get("/api/ohlcv/{ticker}")
async def get_ohlcv(ticker: str, limit: int = 365):
    """Get OHLCV candlestick data for TradingView chart.
    Prefers pipeline's last-fetched candles (source of truth) over DB cache."""
    try:
        from database.duckdb_store import MarketDataStore
        import pandas as pd_mod

        data = []
        # Prefer pipeline candles if available for this ticker
        pipeline_ticker = _last_pipeline_result.get("ticker", "")
        pipeline_candles = (_last_pipeline_result.get("ohlcv_data") or {}).get("candles", [])
        if pipeline_ticker == ticker and pipeline_candles:
            data = pipeline_candles
            logger.info(f"[API] Serving {len(data)} candles for {ticker} from pipeline state. First time: {data[0]['time'] if data else 'N/A'}")
        else:
            db = MarketDataStore()
            data = db.get_ohlcv_json(ticker, limit=limit)
            logger.info(f"[API] Serving {len(data)} candles for {ticker} from DuckDB. First time: {data[0]['time'] if data else 'N/A'}")
            if not data:
                import yfinance as yf
                ticker_obj = yf.Ticker(ticker)
                df = ticker_obj.history(
                    period=settings.default_data_period,
                    interval=settings.default_data_interval,
                )
                if not df.empty:
                    df.columns = [c.lower() for c in df.columns]
                    cols_to_keep = ["open", "high", "low", "close", "volume"]
                    df = df[[c for c in cols_to_keep if c in df.columns]]
                    db.upsert_ohlcv(ticker, df)
                    data = db.get_ohlcv_json(ticker, limit=limit)
                    logger.info(f"[API] Fetched {len(data)} fresh candles from yfinance for {ticker}")

        # Get trade markers (with source distinction)
        db = MarketDataStore()
        trades = db.get_trades(ticker=ticker, limit=100)
        markers = []
        for t in trades:
            if t.get("success") and t.get("action") in ("BUY", "SELL"):
                ts = t.get("timestamp")
                if ts:
                    # Robust timestamp conversion for markers
                    if isinstance(ts, str):
                        dt = pd_mod.to_datetime(ts)
                    else:
                        dt = ts
                    unix_ts = int(dt.timestamp())
                    is_manual = t.get("trade_source", "AI") == "MANUAL"
                    is_buy = t["action"] == "BUY"
                    markers.append({
                        "time": unix_ts,
                        "position": "belowBar" if is_buy else "aboveBar",
                        "color": ("#3b82f6" if is_manual else "#22c55e") if is_buy else ("#f97316" if is_manual else "#ef4444"),
                        "shape": ("circle" if is_manual else "arrowUp") if is_buy else ("circle" if is_manual else "arrowDown"),
                        "text": f"{'👤' if is_manual else '🤖'} {t['action']} {t.get('filled_quantity', 0)}",
                    })

        return {"data": data, "markers": markers, "ticker": ticker}
    except Exception as e:
        logger.error(f"OHLCV fetch error: {e}", exc_info=True)
        return {"data": [], "markers": [], "ticker": ticker, "error": str(e)}


@app.get("/api/equity-curve")
async def get_equity_curve():
    """Get equity curve data for charting."""
    try:
        from database.duckdb_store import MarketDataStore
        db = MarketDataStore()
        curve = db.get_equity_curve()
        return {"curve": curve, "points": len(curve)}
    except Exception as e:
        return {"curve": [], "points": 0, "error": str(e)}


@app.get("/api/agents/status")
async def get_agents_status():
    """Get current pipeline/agent status."""
    return {
        "pipeline_running": _pipeline_running,
        "last_result": {
            "ticker": _last_pipeline_result.get("ticker", ""),
            "status": _last_pipeline_result.get("pipeline_status", "idle"),
            "iterations": _last_pipeline_result.get("iteration", 0),
        },
        "watchlist": settings.watchlist,
    }


@app.get("/api/last-pipeline-detail")
async def get_last_pipeline_detail():
    """Get full per-agent output from the last pipeline run."""
    return {
        "agent_outputs": _last_pipeline_result.get("agent_outputs", {}),
        "trade_signal": _last_pipeline_result.get("trade_signal", {}),
        "ticker": _last_pipeline_result.get("ticker", ""),
        "iterations": _last_pipeline_result.get("iteration", 0),
    }


@app.get("/api/performance")
async def get_performance(ticker: Optional[str] = None):
    """Get backtester performance metrics."""
    try:
        from backtester.backtester import Backtester
        bt = Backtester()
        metrics = bt.evaluate_performance(ticker=ticker)
        return metrics.model_dump()
    except Exception as e:
        return {"error": str(e)}


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "app": settings.app_name}


# ── Manual Trade Endpoint ─────────────────────────────────────────────────────

@app.post("/api/manual-trade")
async def manual_trade_endpoint(request: ManualTradeRequest):
    """Execute a manual trade bypassing the AI pipeline."""
    global _portfolio_state

    try:
        from broker.paper_broker import PaperBroker
        from database.models import TradeSignal, TradeAction
        from database.duckdb_store import MarketDataStore

        action_str = request.action.upper()
        if action_str not in ("BUY", "SELL"):
            raise HTTPException(status_code=400, detail="Action must be BUY or SELL")

        action = TradeAction.BUY if action_str == "BUY" else TradeAction.SELL

        # Get current price
        db = MarketDataStore()
        current_price = db.get_latest_price(request.ticker)
        if not current_price:
            import yfinance as yf
            t = yf.Ticker(request.ticker)
            hist = t.history(period="1d")
            if hist.empty:
                raise HTTPException(status_code=404, detail=f"No price data for {request.ticker}")
            current_price = float(hist["Close"].iloc[-1])

        # Default quantity: use 2% risk sizing
        quantity = request.quantity
        if not quantity or quantity <= 0:
            max_spend = _portfolio_state.get("cash", settings.initial_capital) * settings.max_risk_per_trade * 10
            quantity = max(1, int(max_spend / current_price))

        signal = TradeSignal(
            ticker=request.ticker,
            action=action,
            confidence=1.0,
            quantity=quantity,
            entry_price=current_price,
            stop_loss=round(current_price * (0.97 if action == TradeAction.BUY else 1.03), 2),
            take_profit=round(current_price * (1.05 if action == TradeAction.BUY else 0.95), 2),
            reasoning=f"Manual {action_str} override by user",
        )

        broker = PaperBroker()
        broker.load_state(_portfolio_state)
        result = broker.execute_trade(signal)
        result.trade_source = "MANUAL"

        _portfolio_state = broker.get_portfolio_snapshot()

        # Persist with manual source
        trade_data = result.model_dump(mode="json")
        trade_data["trade_source"] = "MANUAL"
        db.record_trade(trade_data)

        # Broadcast updates
        await ws_manager.broadcast("trade_executed", {
            "ticker": request.ticker,
            "trade_signal": signal.model_dump(mode="json"),
            "execution_result": trade_data,
            "source": "MANUAL",
        })
        await ws_manager.broadcast("portfolio_update", {"portfolio": _portfolio_state})

        return {
            "status": "executed",
            "trade": trade_data,
            "portfolio": _portfolio_state,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Manual trade error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ── WebSocket Endpoint ───────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await ws_manager.connect(websocket)
    try:
        while True:
            # Keep connection alive, handle incoming messages
            data = await websocket.receive_text()
            # Echo back or handle client messages
            try:
                import json
                msg = json.loads(data)
                if msg.get("type") == "ping":
                    await ws_manager.send_personal(
                        websocket, "pong", {"message": "alive"}
                    )
            except Exception:
                pass
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
