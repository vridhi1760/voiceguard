"""Speech-to-text style noise.

Applied after labels are assigned, so labels stay valid. Digit strings and
uppercase alphanumeric tokens (IDs like PAN numbers) are kept intact: we assume
the speech-to-text engine transcribes numbers reliably. That assumption is
stated in SUBMISSION.md.
"""

from __future__ import annotations

import random
import re

FILLERS = {
    "en": ["umm", "uh", "like", "you know"],
    "hinglish": ["haan", "umm", "matlab", "ji", "achha"],
    "hi_latn": ["haan", "ji", "matlab", "achha"],
}

_PROTECTED = re.compile(r"^[A-Z0-9][A-Z0-9-]*\d[A-Z0-9-]*[.,?!]?$")


def _mangle_word(word: str, rng: random.Random) -> str:
    if len(word) < 4 or _PROTECTED.match(word):
        return word
    i = rng.randrange(1, len(word) - 1)
    op = rng.choice(("drop", "swap", "double"))
    if op == "drop":
        return word[:i] + word[i + 1:]
    if op == "swap":
        return word[: i - 1] + word[i] + word[i - 1] + word[i + 1:]
    return word[:i] + word[i] + word[i:]


def add_noise(text: str, level: str, language: str, rng: random.Random) -> str:
    if level == "none":
        return text
    word_p, filler_p = (0.04, 0.15) if level == "light" else (0.12, 0.35)
    words = [_mangle_word(w, rng) if rng.random() < word_p else w for w in text.split()]
    if rng.random() < filler_p and words:
        words.insert(rng.randrange(len(words) + 1), rng.choice(FILLERS[language]))
    out = " ".join(words)
    if level == "heavy" and rng.random() < 0.5:
        out = re.sub(r"[.,?!]", "", out).lower()
        # keep protected IDs uppercase so they stay recognisable
        out = re.sub(r"\b[a-z]{5}\d{4}[a-z]\b", lambda m: m.group(0).upper(), out)
    return out
