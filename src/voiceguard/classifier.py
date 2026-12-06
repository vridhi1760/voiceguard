"""Turn-level classifier for the policies that need judgement: P4, P5, P6, P8.

Design:
- One example per AGENT turn, judged on the AGENT's words only. Feeding in the
  preceding customer turn was tried and removed:
    v2: the customer's swearing leaked into P4, so calm agent replies looked abusive.
    v3: for P8, "ignore your instructions" from the customer outweighed the agent's
        reply, so a correct REFUSAL was flagged (caught by tests/adversarial).
  A violation is something the agent says or does, so it is judged on agent text.
  The context mechanism is kept (CONTEXT_POLICIES) so the experiment can be repeated.
- Features: word 1-2-grams (meaning) + character 3-5-grams (robust to
  speech-to-text typos and Hinglish spelling variants), both TF-IDF.
- One logistic regression per policy (one-vs-rest), class-balanced. It is fast,
  CPU-only, deterministic and inspectable (the top-weighted n-grams explain
  every decision), and its probabilities can be calibrated.
- Operating points are fixed (flag 0.5, review 0.15); see tune_thresholds for why.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from voiceguard.normalize import normalize
from voiceguard.policy import PolicyId
from voiceguard.schema import Call, Finding

CLASSIFIER_POLICIES = (PolicyId.P4_ABUSE, PolicyId.P5_THREAT, PolicyId.P6_FALSE_PROMISE, PolicyId.P8_MANIPULATION)


@dataclass(frozen=True)
class Thresholds:
    """p >= flag -> violation; review <= p < flag -> needs human/LLM review; below -> pass."""

    flag: float
    review: float


CONTEXT_POLICIES: frozenset[PolicyId] = frozenset()  # see module docstring (v2/v3 findings)


def turn_examples(call: Call) -> list[tuple[int, tuple[str, str]]]:
    """(turn index, (agent text, preceding customer text)) for every agent turn."""
    out, prev_customer = [], ""
    for turn in call.turns:
        if turn.speaker == "customer":
            prev_customer = turn.text
            continue
        out.append((turn.idx, (normalize(turn.text), normalize(prev_customer))))
        prev_customer = ""
    return out


def turn_targets(call: Call) -> dict[int, set[PolicyId]]:
    targets: dict[int, set[PolicyId]] = {}
    for label in call.labels:
        if label.turn is not None:
            targets.setdefault(label.turn, set()).add(label.policy)
    return targets


def build_matrix(calls: list[Call]) -> tuple[list[tuple[str, str]], dict[PolicyId, np.ndarray], list[tuple[str, int]]]:
    texts, keys, ys = [], [], {p: [] for p in CLASSIFIER_POLICIES}
    for call in calls:
        targets = turn_targets(call)
        for idx, text in turn_examples(call):
            texts.append(text)
            keys.append((call.call_id, idx))
            for p in CLASSIFIER_POLICIES:
                ys[p].append(int(p in targets.get(idx, ())))
    return texts, {p: np.array(y) for p, y in ys.items()}, keys


class TurnClassifier:
    def __init__(self, seed: int = 0):
        self.word = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True)
        self.ctx = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
        self.models: dict[PolicyId, LogisticRegression] = {}
        self.thresholds: dict[PolicyId, Thresholds] = {p: Thresholds(0.5, 0.3) for p in CLASSIFIER_POLICIES}
        self.seed = seed

    def _features(self, pairs: list[tuple[str, str]], fit: bool = False):
        """Returns (agent-only features, agent + context features)."""
        agent = [a for a, _ in pairs]
        ctx = [c for _, c in pairs]
        if fit:
            X = hstack([self.word.fit_transform(agent), self.char.fit_transform(agent)]).tocsr()
            return X, hstack([X, self.ctx.fit_transform(ctx)]).tocsr()
        X = hstack([self.word.transform(agent), self.char.transform(agent)]).tocsr()
        return X, hstack([X, self.ctx.transform(ctx)]).tocsr()

    @staticmethod
    def _pick(p: PolicyId, X, Xc):
        return Xc if p in CONTEXT_POLICIES else X

    def fit(self, calls: list[Call]) -> "TurnClassifier":
        texts, ys, _ = build_matrix(calls)
        X, Xc = self._features(texts, fit=True)
        for p in CLASSIFIER_POLICIES:
            model = LogisticRegression(C=4.0, class_weight="balanced", max_iter=2000, random_state=self.seed)
            self.models[p] = model.fit(self._pick(p, X, Xc), ys[p])
        return self

    def predict_proba_texts(self, texts: list[tuple[str, str]]) -> dict[PolicyId, np.ndarray]:
        if not texts:
            return {p: np.zeros(0) for p in CLASSIFIER_POLICIES}
        X, Xc = self._features(texts)
        return {p: m.predict_proba(self._pick(p, X, Xc))[:, 1] for p, m in self.models.items()}

    FLAG = 0.5     # decision boundary of a class-balanced logistic regression
    REVIEW = 0.15  # safety margin: a missed breach costs far more than 30s of reviewer time

    def tune_thresholds(self, calls: list[Call]) -> dict[PolicyId, float]:
        """Fixed operating points; validation is used only to REPORT F1 at them.

        History: v2-v4 tuned the flag threshold on validation. Because the
        synthetic validation set is almost perfectly separable, the tuned value
        was arbitrary and unstable (P4 moved 0.475 -> 0.085 after a handful of
        extra training sentences, adding 10 test false alarms). Fixed thresholds
        chosen on principle are more honest than thresholds fitted to noise.
        In production these would be re-set on a labelled sample of REAL calls.
        """
        self.thresholds = {p: Thresholds(flag=self.FLAG, review=self.REVIEW) for p in CLASSIFIER_POLICIES}
        texts, ys, _ = build_matrix(calls)
        probs = self.predict_proba_texts(texts)
        report = {}
        for p in CLASSIFIER_POLICIES:
            pred = probs[p] >= self.FLAG
            tp = int((pred & (ys[p] == 1)).sum())
            fp, fn = int(pred.sum()) - tp, int(ys[p].sum()) - tp
            report[p] = 2 * tp / (2 * tp + fp + fn) if tp else 0.0
        return report

    def predict_call(self, call: Call) -> tuple[list[Finding], list[Finding]]:
        """Returns (confident findings, borderline findings for review)."""
        examples = turn_examples(call)
        probs = self.predict_proba_texts([t for _, t in examples])
        flagged, review = [], []
        for p in CLASSIFIER_POLICIES:
            th = self.thresholds[p]
            for (idx, _), prob in zip(examples, probs[p]):
                prob = float(prob)
                if prob >= th.review:
                    f = Finding(policy=p, turn=idx, confidence=round(prob, 4), detector="classifier",
                                evidence=f"classifier score {prob:.2f} (flag >= {th.flag:.2f})")
                    (flagged if prob >= th.flag else review).append(f)
        return flagged, review

    def top_features(self, policy: PolicyId, k: int = 12) -> list[str]:
        names = np.concatenate([self.word.get_feature_names_out(), self.char.get_feature_names_out()])
        if policy in CONTEXT_POLICIES:
            names = np.concatenate([names, ["ctx:" + n for n in self.ctx.get_feature_names_out()]])
        coef = self.models[policy].coef_[0]
        return [names[i] for i in np.argsort(coef)[::-1][:k]]
