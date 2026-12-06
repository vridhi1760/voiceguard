"""End-to-end audit: rules + classifier -> exactly one Verdict per call.

Verdict status:
  violation    - at least one confident finding (rule, or classifier >= flag threshold)
  needs_review - no confident finding, but a classifier score in the review band
  pass         - nothing found
  error        - the call could not be audited (malformed input); never silently dropped

An LLM judge (e.g. a small local model served by Ollama) is the intended next
stage for `needs_review` calls; it is deliberately not on the default path, so
the system stays offline, deterministic and CPU-only.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from pydantic import ValidationError

from voiceguard.classifier import TurnClassifier
from voiceguard.rules import run_rules
from voiceguard.schema import Call, Verdict


class Auditor:
    def __init__(self, classifier: TurnClassifier):
        self.classifier = classifier

    def audit(self, call: Call) -> Verdict:
        try:
            if not call.turns:
                return Verdict(call_id=call.call_id, status="error", error="call has no turns")
            confident = run_rules(call)
            flagged, review = self.classifier.predict_call(call)
            confident += flagged
            if confident:
                return Verdict(call_id=call.call_id, status="violation", findings=confident + review)
            if review:
                return Verdict(call_id=call.call_id, status="needs_review", findings=review)
            return Verdict(call_id=call.call_id, status="pass")
        except Exception as exc:  # isolate failures: one bad call must not stop the stream
            return Verdict(call_id=call.call_id, status="error", error=f"{type(exc).__name__}: {exc}")

    def audit_raw(self, line: str, fallback_id: str) -> Verdict:
        """Audit one JSONL line; malformed input becomes an `error` verdict, not a crash."""
        try:
            call = Call.model_validate_json(line)
        except (ValidationError, ValueError) as exc:
            try:
                call_id = str(json.loads(line).get("call_id", fallback_id))
            except Exception:
                call_id = fallback_id
            return Verdict(call_id=call_id, status="error", error=f"invalid call: {str(exc).splitlines()[0]}")
        return self.audit(call)


@dataclass
class StreamStats:
    calls: int = 0
    seconds: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)

    def percentile(self, q: float) -> float:
        if not self.latencies_ms:
            return 0.0
        xs = sorted(self.latencies_ms)
        return xs[min(len(xs) - 1, int(q * len(xs)))]

    @property
    def throughput(self) -> float:
        return self.calls / self.seconds if self.seconds else 0.0


def audit_stream(auditor: Auditor, lines: Iterable[str], stats: StreamStats) -> Iterator[Verdict]:
    """Simulates the continuous feed: one call at a time, as calls finish."""
    start = time.perf_counter()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        t0 = time.perf_counter()
        verdict = auditor.audit_raw(line, fallback_id=f"line_{i}")
        stats.latencies_ms.append((time.perf_counter() - t0) * 1000)
        stats.calls += 1
        yield verdict
    stats.seconds = time.perf_counter() - start
