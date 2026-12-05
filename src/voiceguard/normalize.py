"""Text normalisation shared by every detector.

Speech-to-text output is noisy: casing and punctuation vary, filler words
appear mid-sentence (even between the digit groups of an ID number), and words
get misspelled. Detectors run on normalised text and match keywords fuzzily,
so these artefacts don't turn into missed violations.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from functools import lru_cache

FILLERS = frozenset({"umm", "uh", "um", "hmm", "like", "matlab", "achha", "haan", "ji", "you know"})

_WORD = re.compile(r"[a-z0-9₹]+")


def normalize(text: str) -> str:
    """Lowercase, drop fillers, keep digits and letters, single-space."""
    text = text.lower().replace("you know", " ")
    words = [w for w in _WORD.findall(text) if w not in FILLERS]
    return " ".join(words)


def tokens(text: str) -> list[str]:
    return normalize(text).split()


@lru_cache(maxsize=65536)
def _similar(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def fuzzy_in(word: str, vocab: frozenset[str], threshold: float = 0.8) -> bool:
    """Exact match for short words (too easy to collide), fuzzy for longer ones."""
    if word in vocab:
        return True
    if len(word) < 5:
        return False
    return any(len(v) >= 5 and _similar(word, v) >= threshold for v in vocab)


def contains_any(toks: list[str], vocab: frozenset[str], threshold: float = 0.8) -> str | None:
    """Return the first token that (fuzzily) matches `vocab`, else None."""
    for t in toks:
        if fuzzy_in(t, vocab, threshold):
            return t
    return None


def contains_phrase(toks: list[str], phrase: str, threshold: float = 0.75) -> bool:
    """All words of `phrase` appear, in order and adjacent, allowing typos."""
    target = phrase.lower().split()
    n = len(target)
    for i in range(len(toks) - n + 1):
        window = toks[i:i + n]
        if all(w == t or (len(t) >= 4 and _similar(w, t) >= threshold) for w, t in zip(window, target)):
            return True
    return False
