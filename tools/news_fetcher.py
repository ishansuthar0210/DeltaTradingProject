"""
News fetching from RSS feeds and yfinance.
Provides a reliable, legal way to get financial news without scraping.
"""

from __future__ import annotations

import hashlib
import logging
import socket
from datetime import datetime
from typing import List, Optional

import feedparser
import yfinance as yf

from database.models import NewsArticle
from config import settings

logger = logging.getLogger(__name__)

# ── RSS Feed Sources ──────────────────────────────────────────────────────────
# General financial news RSS feeds that are publicly available
RSS_FEEDS = [
    {
        "name": "Yahoo Finance",
        "url": "https://finance.yahoo.com/news/rssindex",
    },
    {
        "name": "MarketWatch",
        "url": "http://feeds.marketwatch.com/marketwatch/topstories/",
    },
    {
        "name": "CNBC",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
    },
    {
        "name": "Reuters Business",
        "url": "https://www.reutersagency.com/feed/?taxonomy=best-sectors&post_type=best",
    },
    {
        "name": "Investing.com",
        "url": "https://www.investing.com/rss/news.rss",
    },
]


def fetch_rss_news(
    ticker: str, max_articles: Optional[int] = None
) -> List[NewsArticle]:
    """
    Fetch news articles from RSS feeds, filtering for ticker mentions.
    Falls back to returning general market news if no ticker-specific articles found.
    """
    max_articles = max_articles or settings.news_max_articles
    articles: List[NewsArticle] = []

    # Set a global timeout for feedparser network calls
    original_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(10)  # 10 seconds per feed

    for feed_info in RSS_FEEDS:
        try:
            logger.info(f"[News] Fetching from {feed_info['name']}...")
            feed = feedparser.parse(feed_info["url"])
            for entry in feed.entries[:20]:  # Check top 20 entries per feed
                title = entry.get("title", "")
                summary = entry.get("summary", entry.get("description", ""))
                link = entry.get("link", "")
                published = entry.get("published", "")

                # Parse publication date
                pub_date = None
                if published:
                    try:
                        pub_date = datetime(*entry.published_parsed[:6])
                    except Exception:
                        pub_date = datetime.utcnow()

                # Check if article mentions the ticker or company
                text_to_check = f"{title} {summary}".upper()
                ticker_upper = ticker.upper()

                # Also check common company names
                company_names = _get_company_aliases(ticker_upper)
                is_relevant = any(
                    name in text_to_check for name in [ticker_upper] + company_names
                )

                if is_relevant or len(articles) < 3:
                    # Include some general market news even if not ticker-specific
                    article = NewsArticle(
                        id=_generate_article_id(title),
                        title=title,
                        summary=_clean_html(summary),
                        source=feed_info["name"],
                        published=pub_date,
                        url=link,
                        ticker=ticker if is_relevant else "MARKET",
                    )
                    articles.append(article)

                if len(articles) >= max_articles:
                    break

        except Exception as e:
            logger.warning(f"Failed to fetch RSS from {feed_info['name']}: {e}")
            continue

        if len(articles) >= max_articles:
            break

    # Restore timeout
    socket.setdefaulttimeout(original_timeout)

    logger.info(f"Fetched {len(articles)} articles from RSS feeds for {ticker}")
    return articles[:max_articles]


def fetch_yfinance_news(
    ticker: str, max_articles: Optional[int] = None
) -> List[NewsArticle]:
    """
    Fetch news from yfinance as a fallback/supplement.
    """
    max_articles = max_articles or settings.news_max_articles
    articles: List[NewsArticle] = []

    try:
        ticker_obj = yf.Ticker(ticker)
        news_items = ticker_obj.news or []

        for item in news_items[:max_articles]:
            title = item.get("title", "")
            summary = item.get("summary", item.get("description", ""))
            link = item.get("link", "")
            publisher = item.get("publisher", "Yahoo Finance")
            pub_timestamp = item.get("providerPublishTime", None)

            pub_date = None
            if pub_timestamp:
                try:
                    pub_date = datetime.fromtimestamp(pub_timestamp)
                except Exception:
                    pub_date = datetime.utcnow()

            article = NewsArticle(
                id=_generate_article_id(title),
                title=title,
                summary=summary,
                source=publisher,
                published=pub_date,
                url=link,
                ticker=ticker,
            )
            articles.append(article)

    except Exception as e:
        logger.warning(f"Failed to fetch yfinance news for {ticker}: {e}")

    logger.info(f"Fetched {len(articles)} articles from yfinance for {ticker}")
    return articles


def fetch_all_news(
    ticker: str, max_articles: Optional[int] = None
) -> List[NewsArticle]:
    """
    Fetch news from all sources, deduplicate, and return combined list.
    yfinance news is prioritized (ticker-specific), supplemented by RSS.
    """
    max_articles = max_articles or settings.news_max_articles

    # Start with yfinance (more targeted)
    articles = fetch_yfinance_news(ticker, max_articles)
    seen_ids = {a.id for a in articles}

    # Supplement with RSS
    if len(articles) < max_articles:
        rss_articles = fetch_rss_news(ticker, max_articles - len(articles))
        for article in rss_articles:
            if article.id not in seen_ids:
                articles.append(article)
                seen_ids.add(article.id)

    logger.info(f"Total articles for {ticker}: {len(articles)}")
    return articles[:max_articles]


# ── Private Helpers ───────────────────────────────────────────────────────────

def _generate_article_id(title: str) -> str:
    """Generate a deterministic ID from article title."""
    return hashlib.sha256(title.encode()).hexdigest()[:16]


def _clean_html(text: str) -> str:
    """Strip HTML tags from text."""
    from bs4 import BeautifulSoup

    if "<" in text and ">" in text:
        return BeautifulSoup(text, "html.parser").get_text(separator=" ", strip=True)
    return text


def _get_company_aliases(ticker: str) -> List[str]:
    """Map tickers to common company name variations for fuzzy matching."""
    aliases = {
        "AAPL": ["APPLE"],
        "MSFT": ["MICROSOFT"],
        "GOOGL": ["GOOGLE", "ALPHABET"],
        "GOOG": ["GOOGLE", "ALPHABET"],
        "AMZN": ["AMAZON"],
        "TSLA": ["TESLA"],
        "META": ["FACEBOOK", "META PLATFORMS"],
        "NVDA": ["NVIDIA"],
        "NFLX": ["NETFLIX"],
        "AMD": ["ADVANCED MICRO"],
        "JPM": ["JPMORGAN", "JP MORGAN"],
        "V": ["VISA"],
        "MA": ["MASTERCARD"],
        "DIS": ["DISNEY"],
        "INTC": ["INTEL"],
    }
    return aliases.get(ticker, [])
