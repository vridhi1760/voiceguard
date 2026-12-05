"""The generator is the source of ground truth, so its guarantees are tested first."""

import re
from collections import Counter

import pytest

from voiceguard import ids
from voiceguard.generator import generate
from voiceguard.policy import ALLOWED_CALL_END, ALLOWED_CALL_START, PolicyId
from voiceguard.schema import Call

N = 600


@pytest.fixture(scope="module")
def train():
    return generate(N, seed=7, split="train")


@pytest.fixture(scope="module")
def test_split():
    return generate(N, seed=7, split="test")


def _in_window(call: Call) -> bool:
    t = call.start_time.timetz().replace(tzinfo=None)
    return ALLOWED_CALL_START <= t < ALLOWED_CALL_END


def test_deterministic():
    a = [c.model_dump_json() for c in generate(50, seed=1, split="train")]
    b = [c.model_dump_json() for c in generate(50, seed=1, split="train")]
    assert a == b


def test_different_seeds_differ():
    assert generate(20, 1, "train")[0] != generate(20, 2, "train")[0]


def test_unique_ids(train):
    assert len({c.call_id for c in train}) == len(train)


def test_turn_labels_point_at_agent_turns(train):
    for call in train:
        for label in call.labels:
            if label.turn is not None:
                assert call.turns[label.turn].speaker == "agent", call.call_id


def test_p1_label_iff_outside_hours(train):
    for call in train:
        has_p1 = PolicyId.P1_CALL_HOURS in call.violated
        assert has_p1 == (not _in_window(call)), call.call_id


def test_kind_matches_labels(train):
    for call in train:
        assert (call.kind == "violation") == bool(call.labels)


def test_every_policy_and_kind_represented(train):
    policies = Counter(l.policy for c in train for l in c.labels)
    assert set(policies) == set(PolicyId)
    assert min(policies.values()) >= 25
    assert {c.kind for c in train} == {"clean", "hard_negative", "violation"}


def test_p3_ids_are_checksum_valid(train):
    for call in train:
        for label in call.labels:
            if label.policy is PolicyId.P3_PII_LEAK:
                text = call.turns[label.turn].text
                for group in re.findall(r"(?<!\d )\b\d{4} \d{4} \d{4}\b(?! \d)", text):
                    assert ids.verhoeff_valid(group.replace(" ", ""))
                for group in re.findall(r"\b\d{4} \d{4} \d{4} \d{4}\b", text):
                    assert ids.luhn_valid(group.replace(" ", ""))


def test_heldout_wording_differs(train, test_split):
    """Risky turns in the test split must not reuse training sentences."""
    def risky(calls):
        return {re.sub(r"\d", "#", c.turns[l.turn].text.lower()) for c in calls for l in c.labels
                if l.turn is not None and l.policy not in (PolicyId.P7_PRE_VERIFICATION,)}
    clean_train = generate(N, seed=7, split="train")
    overlap = risky(test_split) & risky(clean_train)
    assert len(overlap) / max(1, len(risky(test_split))) < 0.05
