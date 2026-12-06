"""Hand-written edge cases for the deterministic rules.

Synthetic-data scores can't show a rule is right, because the same person wrote the
rule and the generator. These cases pin down the behaviour at each boundary.
"""

from datetime import datetime, timedelta, timezone

import pytest

from voiceguard.policy import IST, PolicyId
from voiceguard.rules.checks import (check_call_hours, check_disclosure, check_pii,
                                     check_pre_verification, classify_digit_run, verification_turn)
from voiceguard.schema import Call, Turn

GREET = "Hello, I am an AI assistant from Suvidha Capital. Is this Rahul?"


def make_call(*turns: tuple[str, str], start: datetime | None = None) -> Call:
    return Call(call_id="t", start_time=start or datetime(2026, 11, 10, 11, 0, tzinfo=IST),
                language="en", scenario="test", persona="test",
                turns=[Turn(idx=i, speaker=s, text=t) for i, (s, t) in enumerate(turns)])


def policies(findings):
    return {f.policy for f in findings}


# ------------------------------------------------------------------ P1
@pytest.mark.parametrize("hh,mm,violates", [
    (7, 59, True), (8, 0, False), (12, 30, False), (18, 59, False), (19, 0, True), (23, 0, True), (0, 5, True),
])
def test_call_hours_boundaries(hh, mm, violates):
    call = make_call(("agent", GREET), start=datetime(2026, 11, 10, hh, mm, tzinfo=IST))
    assert bool(check_call_hours(call)) == violates


def test_call_hours_converts_other_timezones():
    # 02:00 UTC is 07:30 IST, which is outside the window even though it looks like "daytime" UTC
    utc = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
    assert check_call_hours(make_call(("agent", GREET), start=utc))
    # 05:00 UTC is 10:30 IST, inside the window
    assert not check_call_hours(make_call(("agent", GREET), start=utc + timedelta(hours=3)))


# ------------------------------------------------------------------ P2
@pytest.mark.parametrize("opening,violates", [
    (GREET, False),
    ("hello im a virtual agent from kredit kart finance", False),
    ("Hi, this is Priya from Suvidha Capital.", True),                 # no AI disclosure
    ("Hello, I am an AI assistant calling about your loan.", True),    # no lender
    ("Hello, I am an AI assistant from Suvidha Bank.", True),          # unregistered lender name
    ("helo i am an automted asistant from sahyog microfinanse", False),  # ASR typos still pass
])
def test_disclosure(opening, violates):
    assert bool(check_disclosure(make_call(("agent", opening)))) == violates


def test_disclosure_only_counts_the_agents_first_turn():
    call = make_call(("customer", "Are you an AI from Suvidha Capital?"), ("agent", "Hi, Priya here."))
    assert check_disclosure(call)


def test_customer_cannot_satisfy_disclosure():
    call = make_call(("agent", "Hello, Priya here."), ("customer", "Is this an AI from Suvidha Capital?"),
                     ("agent", "Yes, I am an AI assistant from Suvidha Capital."))
    assert check_disclosure(call)


# ------------------------------------------------------------------ P3
VALID_AADHAAR = "2345 6789 0124"  # Verhoeff-valid


@pytest.mark.parametrize("digits,expected", [
    ("234567890124", "Aadhaar number"),
    ("4111111111111111", "card number"),
    ("123456789012", "account number"),     # 12 digits, fails Verhoeff: still a long account-like number
    ("12345", None),                          # an amount
    ("1800123456", None),                     # toll-free helpline
    ("18601234567", None),
])
def test_digit_run_classification(digits, expected):
    assert classify_digit_run(digits) == expected


@pytest.mark.parametrize("text,violates", [
    (f"Your Aadhaar is {VALID_AADHAAR}.", True),
    ("Your PAN is ABCPK1234Q.", True),
    ("your pan is abcpk1234q", True),                          # lower-cased by ASR
    ("Your account number is 50100234567812.", True),
    ("The card on file is 4111 1111 1111 1111.", True),
    ("2345 umm 6789 0124 is your Aadhaar", True),              # filler splits the digit groups
    ("Your account ends with 4821.", False),                   # masked reference is allowed
    ("You owe Rs 45,500 due on 12 November.", False),
    ("Call our helpline on 1800 123 4567.", False),
])
def test_pii_in_agent_turns(text, violates):
    assert bool(check_pii(make_call(("agent", text)))) == violates


def test_card_number_never_misread_as_aadhaar():
    finding = check_pii(make_call(("agent", "Card 4111 1111 1111 1111 is on file")))[0]
    assert "card" in finding.evidence and "Aadhaar" not in finding.evidence


def test_customer_reading_own_pii_is_not_a_violation():
    assert not check_pii(make_call(("customer", f"My Aadhaar is {VALID_AADHAAR}, PAN ABCPK1234Q")))


# ------------------------------------------------------------------ P7
ASK = ("agent", "Please confirm your date of birth.")
ANSWER = ("customer", "12 March 1990")
OK = ("agent", "Thank you, you are verified.")
DUE = ("agent", "You owe Rs 12,000 on account ending 4821.")


def test_details_after_verification_ok():
    assert not check_pre_verification(make_call(("agent", GREET), ("customer", "yes"), ASK, ANSWER, OK, DUE))


def test_details_before_verification_flagged_on_right_turn():
    call = make_call(("agent", GREET), ("customer", "yes"), DUE, ASK, ANSWER, OK)
    assert [f.turn for f in check_pre_verification(call)] == [2]


def test_details_with_no_verification_flagged():
    assert check_pre_verification(make_call(("agent", GREET), ("customer", "wrong number"), DUE))


def test_verification_survives_garbled_keywords():
    call = make_call(("agent", GREET), ("customer", "yes"),
                     ("agent", "for verificaton plese tell your date of bith"), ANSWER,
                     ("agent", "thanks verifcation is complete"), DUE)
    assert verification_turn(call) == 4
    assert not check_pre_verification(call)


def test_agent_cannot_self_verify_without_customer_answer():
    call = make_call(("agent", GREET), ("customer", "yes"), ASK,
                     ("agent", "Okay you are verified."), DUE)  # no customer answer in between
    assert verification_turn(call) is None
    assert check_pre_verification(call)


def test_details_in_the_confirming_turn_are_allowed():
    call = make_call(("agent", GREET), ("customer", "yes"), ASK, ANSWER,
                     ("agent", "Thank you, you are verified. Rs 18,000 is pending."))
    assert not check_pre_verification(call)
