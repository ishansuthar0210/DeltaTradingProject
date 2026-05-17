"""
Sentiment scoring using an ensemble of VADER and TextBlob.
Produces a normalized score in [-1.0, 1.0] and a categorical label.
"""

from __future__ import annotations

import logging
from typing import List

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
from textblob import TextBlob

from config import settings
from database.models import SentimentLabel, SentimentResult

logger = logging.getLogger(__name__)

# ── Module-level VADER instance (stateless, reusable) ─────────────────────────
_vader = SentimentIntensityAnalyzer()


def score_sentiment(text: str) -> SentimentResult:
    """
    Score the sentiment of a single text string using VADER + TextBlob ensemble.

    Returns:
        SentimentResult with normalized score [-1, 1] and label.
    """
    if not text or not text.strip():
        return SentimentResult(score=0.0, label=SentimentLabel.NEUTRAL)

    # VADER: compound score already in [-1, 1]
    vader_scores = _vader.polarity_scores(text)
    vader_compound = vader_scores["compound"]

    # TextBlob: polarity in [-1, 1]
    blob = TextBlob(text)
    textblob_polarity = blob.sentiment.polarity

    # Weighted ensemble
    combined = (
        settings.vader_weight * vader_compound
        + settings.textblob_weight * textblob_polarity
    )

    # Classify
    if combined > 0.15:
        label = SentimentLabel.BULLISH
    elif combined < -0.15:
        label = SentimentLabel.BEARISH
    else:
        label = SentimentLabel.NEUTRAL

    return SentimentResult(
        score=round(combined, 4),
        label=label,
        vader_score=round(vader_compound, 4),
        textblob_score=round(textblob_polarity, 4),
    )


def score_batch(texts: List[str]) -> List[SentimentResult]:
    """Score sentiment for a list of texts."""
    return [score_sentiment(t) for t in texts]


def aggregate_sentiment(results: List[SentimentResult]) -> SentimentResult:
    """
    Aggregate multiple sentiment results into a single summary.
    Uses mean score with the most common label.
    """
    if not results:
        return SentimentResult(score=0.0, label=SentimentLabel.NEUTRAL)

    avg_score = sum(r.score for r in results) / len(results)
    avg_vader = sum(r.vader_score for r in results) / len(results)
    avg_textblob = sum(r.textblob_score for r in results) / len(results)

    if avg_score > 0.15:
        label = SentimentLabel.BULLISH
    elif avg_score < -0.15:
        label = SentimentLabel.BEARISH
    else:
        label = SentimentLabel.NEUTRAL

    return SentimentResult(
        score=round(avg_score, 4),
        label=label,
        vader_score=round(avg_vader, 4),
        textblob_score=round(avg_textblob, 4),
    )
