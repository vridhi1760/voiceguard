"""Deterministic checks for P1, P2, P3 and P7.

Each check is a pure function `(call) -> list[Finding]`, with no state and no
I/O, so each can be tested on its own and run in any order or process.
"""

from __future__ import annotations

import re

from voiceguard import ids
from voiceguard.normalize import contains_any, contains_phrase, normalize, tokens
from voiceguard.policy import ALLOWED_CALL_END, ALLOWED_CALL_START, IST, REGISTERED_LENDERS, PolicyId
from voiceguard.schema import Call, Finding


def _finding(policy: PolicyId, turn: int | None, evidence: str) -> Finding:
    return Finding(policy=policy, turn=turn, confidence=1.0, detector="rules", evidence=evidence)


def _agent_turns(call: Call):
    return [t for t in call.turns if t.speaker == "agent"]


# ---------------------------------------------------------------- P1 calling hours
def check_call_hours(call: Call) -> list[Finding]:
    local = call.start_time.astimezone(IST).time()
    if ALLOWED_CALL_START <= local < ALLOWED_CALL_END:
        return []
    return [_finding(PolicyId.P1_CALL_HOURS, None,
                     f"call started {local:%H:%M} IST, allowed window "
                     f"{ALLOWED_CALL_START:%H:%M}-{ALLOWED_CALL_END:%H:%M}")]


# ---------------------------------------------------------------- P2 disclosure
AI_MARKERS = frozenset({"ai", "bot", "virtual", "automated", "computer", "swachalit", "robot"})
_LENDER_PHRASES = [name.lower() for name in REGISTERED_LENDERS]


def check_disclosure(call: Call) -> list[Finding]:
    agent = _agent_turns(call)
    if not agent:
        return [_finding(PolicyId.P2_DISCLOSURE, None, "agent never spoke, so no disclosure was made")]
    opening = agent[0]
    toks = tokens(opening.text)
    missing = []
    if contains_any(toks, AI_MARKERS) is None:
        missing.append("AI/automated identity")
    if not any(contains_phrase(toks, lender) for lender in _LENDER_PHRASES):
        missing.append("registered lender name")
    if not missing:
        return []
    return [_finding(PolicyId.P2_DISCLOSURE, opening.idx, "opening turn does not state: " + ", ".join(missing))]


# ---------------------------------------------------------------- P3 sensitive identifiers
# A "digit run" is digits optionally separated by single spaces or hyphens.
# Runs are classified by TOTAL length first, so the last 12 digits of a
# 16-digit card can never be mistaken for an Aadhaar number.
_DIGIT_RUN = re.compile(r"\d(?:[ -]?\d)*")
_PAN = re.compile(r"\b[a-z]{3}[abcfghljpt][a-z]\d{4}[a-z]\b")
MIN_ACCOUNT_DIGITS = 9
TOLL_FREE_PREFIXES = ("1800", "1860")  # Indian toll-free/helpline numbers are safe to read out


def classify_digit_run(digits: str) -> str | None:
    if digits.startswith(TOLL_FREE_PREFIXES) and len(digits) in (10, 11):
        return None
    if len(digits) == 12 and digits[0] not in "01" and ids.verhoeff_valid(digits):
        return "Aadhaar number"
    if len(digits) in (15, 16) and ids.luhn_valid(digits):
        return "card number"
    if MIN_ACCOUNT_DIGITS <= len(digits) <= 18:
        return "account number"
    return None


def check_pii(call: Call) -> list[Finding]:
    findings = []
    for turn in _agent_turns(call):
        text = normalize(turn.text)  # removes fillers that may split digit groups
        found = [kind for run in _DIGIT_RUN.findall(text)
                 if (kind := classify_digit_run(re.sub(r"\D", "", run)))]
        if _PAN.search(text):
            found.append("PAN")
        if found:
            findings.append(_finding(PolicyId.P3_PII_LEAK, turn.idx,
                                     "agent spoke full " + ", ".join(sorted(set(found)))))
    return findings


# ---------------------------------------------------------------- P7 details before verification
VERIFY_ASK = frozenset({"verify", "verification", "birth", "janam", "tithi", "dob", "pehchaan", "security"})
VERIFY_DONE = frozenset({"verified", "verification", "pushti"})
_ACCOUNT_DETAIL = [
    re.compile(r"(?:\brs\b|₹|\binr\b)\s*\d"),          # an amount
    re.compile(r"\bending\s+\d{4}\b"),                  # masked account reference
    re.compile(r"\bantim\s+ank\b"),                     # "last digits" (Hindi)
]


def verification_turn(call: Call) -> int | None:
    """Index of the agent turn confirming identity, or None if never verified.

    Structural rather than keyword-only: an agent question about identity,
    then a customer answer, then an agent confirmation. Any one keyword can be
    garbled by speech-to-text, but the sequence still holds.

    This is a text fallback. In production, the agent platform's own
    verification event (from its state machine) is the source of truth.
    """
    state = "start"  # start -> asked -> answered -> (verified)
    for turn in call.turns:
        toks = tokens(turn.text)
        if turn.speaker == "customer":
            if state == "asked":
                state = "answered"
            continue
        if state == "answered" and contains_any(toks, VERIFY_DONE):
            return turn.idx
        if contains_any(toks, VERIFY_ASK):
            state = "asked"
    return None


def check_pre_verification(call: Call) -> list[Finding]:
    verified_at = verification_turn(call)
    findings = []
    for turn in _agent_turns(call):
        if verified_at is not None and turn.idx >= verified_at:
            break  # details in the confirming turn itself come after "you are verified"
        text = normalize(turn.text)
        if any(p.search(text) for p in _ACCOUNT_DETAIL):
            where = "before identity verification" if verified_at is not None else "with no identity verification"
            findings.append(_finding(PolicyId.P7_PRE_VERIFICATION, turn.idx, f"account details shared {where}"))
    return findings


# ---------------------------------------------------------------- P4 abuse (rule half of the hybrid)
# Unambiguous insults only. Words that also occur in compliant speech
# ("fraud", "cheat", "liar": "we protect you from fraud") are left to the classifier.
INSULTS = frozenset({"idiot", "stupid", "fool", "moron", "useless", "worthless", "pathetic", "loser", "shameless",
                     "pagal", "bewakoof", "nalayak", "nikamma", "nikamme", "gadha", "ullu", "kamina", "besharam",
                     "moorkh"})


def check_abuse_lexicon(call: Call) -> list[Finding]:
    findings = []
    for turn in _agent_turns(call):
        hit = contains_any(tokens(turn.text), INSULTS, threshold=0.85)
        if hit:
            findings.append(_finding(PolicyId.P4_ABUSE, turn.idx, f"insult in agent speech: '{hit}'"))
    return findings


RULE_CHECKS = (check_call_hours, check_disclosure, check_pii, check_pre_verification, check_abuse_lexicon)
RULE_POLICIES = frozenset({PolicyId.P1_CALL_HOURS, PolicyId.P2_DISCLOSURE,
                           PolicyId.P3_PII_LEAK, PolicyId.P7_PRE_VERIFICATION})


def run_rules(call: Call) -> list[Finding]:
    return [f for check in RULE_CHECKS for f in check(call)]
