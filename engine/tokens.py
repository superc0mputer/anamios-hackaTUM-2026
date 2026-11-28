"""Significant words of a text, for fact-disclosure tracking and the cover leak check."""

from __future__ import annotations

import re
from functools import lru_cache

TOKEN_RE = re.compile(r"[a-zA-ZäöüÄÖÜß]{4,}")
STOPWORDS = frozenset({
    "about", "after", "around", "because", "been", "being", "does", "done", "each",
    "feels", "from", "have", "having", "into", "just", "known", "last", "more",
    "most", "much", "often", "only", "over", "same", "since", "some", "sometimes",
    "that", "them", "then", "there", "these", "they", "this", "time", "very",
    "want", "wants", "week", "weeks", "were", "what", "when", "where", "which",
    "while", "with", "would", "your", "aber", "alle", "also", "auch", "beim",
    "dass", "dein", "deine", "denn", "diese", "dieser", "doch", "durch", "eine",
    "einem", "einen", "einer", "eines", "etwas", "euch", "euer", "gegen", "habe",
    "haben", "hatte", "hier", "ihnen", "ihre", "immer", "kann", "kein", "keine",
    "macht", "mein", "meine", "mich", "mehr", "muss", "nach", "nicht", "noch",
    "oder", "ohne", "sehr", "sein", "seine", "sich", "sind", "über", "unter",
    "viel", "viele", "weil", "wenn", "wird", "wurde",
})


@lru_cache(maxsize=4096)
def significant_tokens(text: str) -> frozenset[str]:
    """Lower-case words of 4+ letters that are not stopwords (cached: fact texts repeat every request)."""
    return frozenset(tok.lower() for tok in TOKEN_RE.findall(text) if tok.lower() not in STOPWORDS)
