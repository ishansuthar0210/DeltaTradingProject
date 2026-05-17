"""
WebSocket connection manager for real-time updates.

Broadcasts trade executions, portfolio changes, and agent state
transitions to connected frontend clients.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional
import json



from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """
    Manages WebSocket connections and broadcasts messages to all clients.

    Message protocol:
    {
        "event": "trade_executed" | "portfolio_update" | "agent_status" | "pipeline_complete" | "error",
        "data": { ... },
        "timestamp": "ISO8601"
    }
    """

    def __init__(self):
        self.active_connections: List[WebSocket] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop):
        """Set the main event loop for sync-to-async broadcasting."""
        self._loop = loop

    async def connect(self, websocket: WebSocket) -> None:
        """Accept a new WebSocket connection."""
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(
            f"[WS] Client connected — total: {len(self.active_connections)}"
        )

    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a disconnected client."""
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(
            f"[WS] Client disconnected — total: {len(self.active_connections)}"
        )

    async def broadcast(self, event: str, data: Dict[str, Any]) -> None:
        """Broadcast a message to all connected clients."""
        message = json.dumps(
            {
                "event": event,
                "data": data,
                "timestamp": datetime.utcnow().isoformat(),
            },
            default=str,  # Handle non-serializable types
        )

        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception:
                disconnected.append(connection)

        # Clean up broken connections
        for conn in disconnected:
            self.disconnect(conn)

    async def send_personal(
        self, websocket: WebSocket, event: str, data: Dict[str, Any]
    ) -> None:
        """Send a message to a specific client."""
        message = json.dumps(
            {
                "event": event,
                "data": data,
                "timestamp": datetime.utcnow().isoformat(),
            },
            default=str,
        )
        try:
            await websocket.send_text(message)
        except Exception as e:
            logger.warning(f"[WS] Failed to send to client: {e}")


# ── Singleton ─────────────────────────────────────────────────────────────────
ws_manager = ConnectionManager()


def broadcast_status(agent_name: str, ticker: str, message: str = ""):
    """
    Synchronous helper to broadcast agent status updates to all clients.
    Can be called from anywhere (sync nodes, tools, etc.).
    """
    if not ws_manager._loop:
        logger.warning("[WS] No loop set for broadcast_status")
        return

    data = {
        "status": "running",
        "ticker": ticker,
        "agent": agent_name,
        "message": message or f"{agent_name.replace('_', ' ').title()} is working...",
    }

    asyncio.run_coroutine_threadsafe(
        ws_manager.broadcast("agent_status", data),
        ws_manager._loop
    )
