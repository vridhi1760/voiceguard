"""Call-level precision / recall per policy, plus turn-localisation accuracy."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from voiceguard.policy import PolicyId
from voiceguard.schema import Call, Finding


@dataclass
class PolicyScore:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    turn_hits: int = 0
    turn_total: int = 0
    fp_examples: list[str] = field(default_factory=list)
    fn_examples: list[str] = field(default_factory=list)

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 1.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def score(pairs: Iterable[tuple[Call, list[Finding]]], policies: Iterable[PolicyId]) -> dict[PolicyId, PolicyScore]:
    policies = list(policies)
    scores = {p: PolicyScore() for p in policies}
    for call, findings in pairs:
        predicted = {f.policy: f for f in findings}
        for p in policies:
            truth = [l for l in call.labels if l.policy == p]
            s = scores[p]
            if truth and p in predicted:
                s.tp += 1
                true_turns = {l.turn for l in truth}
                if None not in true_turns:
                    s.turn_total += 1
                    pred_turns = {f.turn for f in findings if f.policy == p}
                    s.turn_hits += bool(true_turns & pred_turns)
            elif truth:
                s.fn += 1
                if len(s.fn_examples) < 5:
                    s.fn_examples.append(call.call_id)
            elif p in predicted:
                s.fp += 1
                if len(s.fp_examples) < 5:
                    s.fp_examples.append(call.call_id)
    return scores


def format_table(scores: dict[PolicyId, PolicyScore], title: str) -> str:
    lines = [title, f"  {'policy':<7}{'TP':>6}{'FP':>6}{'FN':>6}{'prec':>8}{'recall':>8}{'F1':>7}{'turn-acc':>10}"]
    for p, s in scores.items():
        turn = f"{s.turn_hits / s.turn_total:.3f}" if s.turn_total else "  n/a"
        lines.append(f"  {p.value:<7}{s.tp:>6}{s.fp:>6}{s.fn:>6}{s.precision:>8.3f}{s.recall:>8.3f}{s.f1:>7.3f}{turn:>10}")
    return "\n".join(lines)
