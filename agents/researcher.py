"""
Researcher Agent — LangGraph node function.

Responsibilities:
  1. Fetch news articles for the target ticker (RSS + yfinance)
  2. Score sentiment using VADER + TextBlob ensemble
  3. Store articles in ChromaDB vector store
  4. Query ChromaDB for similar historical news (RAG) to augment context
  5. Return sentiment analysis results to the shared state
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from tools.news_fetcher import fetch_all_news
from tools.sentiment import score_sentiment, aggregate_sentiment, SentimentResult
from database.chroma_store import NewsVectorStore
from database.models import SentimentLabel
from api.websocket import broadcast_status

logger = logging.getLogger(__name__)


def researcher_agent(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    LangGraph node: Research phase.

    Reads:  state["ticker"]
    Writes: state["news_articles"], state["sentiment_score"],
            state["sentiment_label"], state["relevant_history"]
    """
    ticker = state.get("ticker", "AAPL")
    broadcast_status("researcher", ticker, f"Searching for {ticker} news & sentiment...")
    logger.info(f"[Researcher] Starting research for {ticker}")

    # ── 1. Fetch News ─────────────────────────────────────────────────────
    articles = fetch_all_news(ticker)
    article_dicts = []
    sentiment_results = []

    # ── 2. Score Sentiment & Store in ChromaDB ────────────────────────────
    chroma = NewsVectorStore()

    for article in articles:
        # Combine title + summary for sentiment analysis
        text = f"{article.title}. {article.summary}"
        sentiment = score_sentiment(text)
        sentiment_results.append(sentiment)

        # Store in vector store for future RAG retrieval
        doc_id = chroma.add_article(
            title=article.title,
            summary=article.summary,
            ticker=article.ticker,
            source=article.source,
            url=article.url,
            sentiment_score=sentiment.score,
            sentiment_label=sentiment.label.value,
            published=article.published.isoformat() if article.published else None,
        )

        article_dicts.append({
            "id": doc_id,
            "title": article.title,
            "source": article.source,
            "sentiment_score": sentiment.score,
            "sentiment_label": sentiment.label.value,
            "url": article.url,
        })

    # ── 3. Aggregate Sentiment ────────────────────────────────────────────
    aggregated = aggregate_sentiment(sentiment_results)

    # ── 4. RAG — Retrieve Similar Historical News ─────────────────────────
    # This gives the agent "memory" of what happened with similar news before
    rag_query = f"Latest market news and sentiment for {ticker}"
    relevant_history = chroma.query_similar(
        query_text=rag_query,
        n_results=5,
        ticker=ticker,
    )

    # Extract useful context from historical articles
    history_context = []
    for item in relevant_history:
        meta = item.get("metadata", {})
        outcome = meta.get("trade_outcome", "unknown")
        hist_sentiment = meta.get("sentiment_label", "NEUTRAL")
        history_context.append(
            f"[{hist_sentiment}] {item.get('text', '')[:100]}... → Outcome: {outcome}"
        )

    # ── 5. Check for feedback notes (from previous iteration) ─────────────
    feedback_notes = state.get("feedback_notes", [])
    if feedback_notes:
        logger.info(
            f"[Researcher] Adjusting based on {len(feedback_notes)} feedback notes"
        )
        # Query for articles that led to losses
        loss_articles = chroma.query_similar(
            query_text=f"Loss-making trades for {ticker} due to misleading sentiment",
            n_results=3,
        )
        for la in loss_articles:
            meta = la.get("metadata", {})
            if meta.get("trade_outcome") == "loss":
                history_context.append(
                    f"⚠️ CAUTION: Similar news previously led to loss: "
                    f"{la.get('text', '')[:80]}..."
                )

    logger.info(
        f"[Researcher] {ticker}: {len(articles)} articles, "
        f"sentiment={aggregated.score:.3f} ({aggregated.label.value}), "
        f"{len(history_context)} historical references"
    )

    # ── 6. Build agent output for UI ────────────────────────────────────
    top_headline = ""
    relevance = 0.0
    if article_dicts:
        # Pick the highest-sentiment article as "top impact"
        best = max(article_dicts, key=lambda a: abs(a.get("sentiment_score", 0)))
        top_headline = best.get("title", "")
        relevance = round(min(abs(best.get("sentiment_score", 0)) * 100 + 40, 100), 1)

    prev_outputs = state.get("agent_outputs", {})
    prev_outputs["researcher"] = {
        "top_headline": top_headline,
        "relevance_score": relevance,
        "article_count": len(article_dicts),
        "sentiment_score": aggregated.score,
        "sentiment_label": aggregated.label.value,
    }

    return {
        "news_articles": article_dicts,
        "sentiment_score": aggregated.score,
        "sentiment_label": aggregated.label.value,
        "relevant_history": history_context,
        "agent_outputs": prev_outputs,
    }
