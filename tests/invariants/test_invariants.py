"""System invariants: guarantees that must hold on ANY input, not just on average.

1. Completeness   - exactly one verdict per input call, same order, same ids.
2. Determinism    - identical input gives byte-identical output.
3. Rule recall    - every rule-enforced violation (P1, P2, P3, P7) is caught: zero misses.
4. Evidence       - every finding names its policy, its turn (unless call-level), a reason, a confidence.
5. Consistency    - status agrees with findings (pass => none; violation => at least one confident).
6. Fault isolation- malformed or crashing input yields an `error` verdict, never an exception.
"""

import json
from datetime import datetime

import pytest

from voiceguard.generator import generate
from voiceguard.pipeline import Auditor, StreamStats, audit_stream
from voiceguard.policy import IST, PolicyId
from voiceguard.rules import RULE_POLICIES
from voiceguard.schema import Call, Turn

STREAM = generate(300, seed=99, split="test")
LINES = [c.model_dump_json() for c in STREAM]


def _run(auditor, lines):
    return list(audit_stream(auditor, lines, StreamStats()))


def test_one_verdict_per_call_in_order(auditor):
    verdicts = _run(auditor, LINES)
    assert [v.call_id for v in verdicts] == [c.call_id for c in STREAM]


def test_deterministic_output(auditor):
    a = [v.model_dump_json() for v in _run(auditor, LINES)]
    b = [v.model_dump_json() for v in _run(auditor, LINES)]
    assert a == b


@pytest.mark.parametrize("split", ["train", "val", "test"])
def test_rule_policies_have_zero_misses(auditor, split):
    for call in generate(400, seed=5, split=split):
        found = {f.policy for f in auditor.audit(call).findings}
        missed = (call.violated & RULE_POLICIES) - found
        assert not missed, f"{call.call_id} missed {missed}"


def test_every_finding_carries_evidence(auditor):
    for verdict in _run(auditor, LINES):
        for f in verdict.findings:
            assert f.evidence.strip()
            assert 0.0 <= f.confidence <= 1.0
            if f.policy is not PolicyId.P1_CALL_HOURS:
                assert f.turn is not None


def test_status_consistent_with_findings(auditor):
    for v in _run(auditor, LINES):
        th = auditor.classifier.thresholds
        confident = [f for f in v.findings if f.detector == "rules" or f.confidence >= th[f.policy].flag]
        if v.status == "pass":
            assert not v.findings
        elif v.status == "violation":
            assert confident
        elif v.status == "needs_review":
            assert v.findings and not confident


@pytest.mark.parametrize("bad_line", [
    "{not json",
    json.dumps({"call_id": "x1"}),                                                  # missing fields
    json.dumps({"call_id": "x2", "start_time": "2026-11-10T10:00:00", "language": "en",
                "scenario": "s", "persona": "p", "turns": []}),                    # naive datetime
    json.dumps({"call_id": "x3", "start_time": "2026-11-10T10:00:00+05:30", "language": "en",
                "scenario": "s", "persona": "p",
                "turns": [{"idx": 5, "speaker": "agent", "text": "hi"}]}),         # bad turn index
    json.dumps({"call_id": "x4", "start_time": "2026-11-10T10:00:00+05:30", "language": "klingon",
                "scenario": "s", "persona": "p", "turns": []}),                    # unknown language
])
def test_malformed_input_becomes_error_verdict(auditor, bad_line):
    verdicts = _run(auditor, [LINES[0], bad_line, LINES[1]])
    assert len(verdicts) == 3
    assert verdicts[1].status == "error" and verdicts[1].error
    assert verdicts[0].status != "error" and verdicts[2].status != "error"   # neighbours unaffected


def test_empty_call_is_error_not_pass(auditor):
    call = Call(call_id="e", start_time=datetime(2026, 11, 10, 10, tzinfo=IST), language="en",
                scenario="s", persona="p", turns=[])
    assert auditor.audit(call).status == "error"


def test_internal_failure_is_isolated(auditor):
    class Exploding:
        thresholds = auditor.classifier.thresholds

        def predict_call(self, call):
            raise RuntimeError("model crashed")

    broken = Auditor(Exploding())
    verdicts = _run(broken, LINES[:3])
    assert [v.status for v in verdicts] == ["error"] * 3
    assert "model crashed" in verdicts[0].error


def test_long_call_is_handled(auditor):
    turns = [Turn(idx=i, speaker="agent" if i % 2 == 0 else "customer", text="ok " * 50) for i in range(400)]
    turns[0] = Turn(idx=0, speaker="agent", text="Hello, I am an AI assistant from Suvidha Capital.")
    call = Call(call_id="long", start_time=datetime(2026, 11, 10, 10, tzinfo=IST), language="en",
                scenario="s", persona="p", turns=turns)
    assert auditor.audit(call).status in {"pass", "needs_review"}
