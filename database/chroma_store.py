"""
ChromaDB-backed vector store for news articles and trade feedback.
Enables RAG — agents can retrieve similar historical news to inform decisions.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import chromadb

from config import settings

logger = logging.getLogger(__name__)


class NewsVectorStore:
    """
    Wraps ChromaDB PersistentClient for storing and retrieving:
      1. News articles with sentiment metadata
      2. Trade feedback linking outcomes to the news that influenced them

    This is the core of the "learning" feedback loop: when the backtester
    determines a trade was influenced by misleading sentiment, it annotates
    the article in the store so future RAG queries surface that context.
    """

    def __init__(self, persist_dir: Optional[str] = None):
        from pathlib import Path

        self.persist_dir = persist_dir or settings.chroma_path
        Path(self.persist_dir).mkdir(parents=True, exist_ok=True)

        self.client = chromadb.PersistentClient(path=self.persist_dir)

        logger.info("[Chroma] Initializing collections (may download embedding model on first run)...")

        # Main collection for news articles
        self.news_collection = self.client.get_or_create_collection(
            name="news_articles",
            metadata={"hnsw:space": "cosine"},
        )

        # Collection for trade feedback / outcome annotations
        self.feedback_collection = self.client.get_or_create_collection(
            name="trade_feedback",
            metadata={"hnsw:space": "cosine"},
        )

        logger.info(
            f"[Chroma] Collections ready — news: {self.news_collection.count()} docs, "
            f"feedback: {self.feedback_collection.count()} docs"
        )

    # ── News Articles ─────────────────────────────────────────────────────────

    def add_article(
        self,
        title: str,
        summary: str,
        ticker: str,
        source: str = "",
        url: str = "",
        sentiment_score: float = 0.0,
        sentiment_label: str = "NEUTRAL",
        published: Optional[str] = None,
    ) -> str:
        """
        Add a news article to the vector store.
        Returns the generated document ID.
        """
        doc_text = f"{title}. {summary}"
        doc_id = self._generate_id(doc_text)

        # Check for duplicates
        existing = self.news_collection.get(ids=[doc_id])
        if existing and existing["ids"]:
            logger.debug(f"Article already exists: {doc_id[:12]}...")
            return doc_id

        metadata: Dict[str, Any] = {
            "ticker": ticker,
            "source": source,
            "url": url,
            "sentiment_score": sentiment_score,
            "sentiment_label": sentiment_label,
            "published": published or datetime.utcnow().isoformat(),
            "added_at": datetime.utcnow().isoformat(),
            "trade_outcome": "unknown",  # Updated later by backtester
        }

        self.news_collection.add(
            documents=[doc_text],
            metadatas=[metadata],
            ids=[doc_id],
        )
        logger.debug(f"Added article: {title[:60]}...")
        return doc_id

    def query_similar(
        self,
        query_text: str,
        n_results: int = 5,
        ticker: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        RAG retrieval: find the most similar news articles to a query.
        Optionally filter by ticker.
        """
        where_filter = {"ticker": ticker} if ticker else None

        try:
            results = self.news_collection.query(
                query_texts=[query_text],
                n_results=min(n_results, max(self.news_collection.count(), 1)),
                where=where_filter if where_filter and self.news_collection.count() > 0 else None,
            )
        except Exception as e:
            logger.warning(f"ChromaDB query failed: {e}")
            return []

        articles = []
        if results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                distance = results["distances"][0][i] if results["distances"] else 0.0
                articles.append({
                    "id": results["ids"][0][i],
                    "text": doc,
                    "metadata": meta,
                    "similarity": 1 - distance,  # cosine distance → similarity
                })

        return articles

    # ── Trade Feedback ────────────────────────────────────────────────────────

    def add_trade_feedback(
        self,
        trade_id: str,
        ticker: str,
        action: str,
        outcome: str,         # "profit" | "loss" | "breakeven"
        pnl: float,
        news_ids: List[str],
        reasoning: str = "",
    ) -> str:
        """
        Store a trade outcome linked to the news articles that influenced it.
        This is the key mechanism for the learning feedback loop.
        """
        doc_text = (
            f"Trade {trade_id}: {action} {ticker}. "
            f"Outcome: {outcome} (PnL: ${pnl:.2f}). "
            f"Reasoning: {reasoning}"
        )
        doc_id = f"feedback_{trade_id}"

        metadata = {
            "trade_id": trade_id,
            "ticker": ticker,
            "action": action,
            "outcome": outcome,
            "pnl": pnl,
            "news_ids": ",".join(news_ids),
            "timestamp": datetime.utcnow().isoformat(),
        }

        self.feedback_collection.upsert(
            documents=[doc_text],
            metadatas=[metadata],
            ids=[doc_id],
        )

        # Also update the original news articles with trade outcome
        for news_id in news_ids:
            try:
                self.news_collection.update(
                    ids=[news_id],
                    metadatas=[{"trade_outcome": outcome}],
                )
            except Exception:
                pass  # Article may not exist

        logger.info(f"Recorded feedback for trade {trade_id}: {outcome}")
        return doc_id

    def get_feedback_for_ticker(
        self,
        ticker: str,
        n_results: int = 10,
    ) -> List[Dict[str, Any]]:
        """Retrieve past trade feedback for a ticker (for learning)."""
        try:
            results = self.feedback_collection.query(
                query_texts=[f"Trade outcome for {ticker}"],
                n_results=min(n_results, max(self.feedback_collection.count(), 1)),
                where={"ticker": ticker} if self.feedback_collection.count() > 0 else None,
            )
        except Exception:
            return []

        feedback = []
        if results and results["documents"]:
            for i, doc in enumerate(results["documents"][0]):
                meta = results["metadatas"][0][i] if results["metadatas"] else {}
                feedback.append({"text": doc, "metadata": meta})

        return feedback

    # ── Utilities ─────────────────────────────────────────────────────────────

    @staticmethod
    def _generate_id(text: str) -> str:
        """Generate a deterministic ID from text content."""
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def get_stats(self) -> Dict[str, int]:
        """Return collection sizes."""
        return {
            "news_articles": self.news_collection.count(),
            "trade_feedback": self.feedback_collection.count(),
        }