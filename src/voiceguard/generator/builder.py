"""Seeded synthetic call generator with violations injected at known turns.

Labels are correct by construction: a violation's label is written at the
moment its turn is inserted. Nothing is labelled after the fact by a model.
"""

from __future__ import annotations

import copy
import random
from datetime import datetime, timedelta
from functools import lru_cache

from voiceguard import ids
from voiceguard.generator.bank_augment import augmented
from voiceguard.generator.bank_heldout import OVERRIDES
from voiceguard.generator.bank_train import BANK
from voiceguard.generator.noise import add_noise
from voiceguard.policy import IST, REGISTERED_LENDERS, PolicyId
from voiceguard.schema import Call, Label, Turn

P = PolicyId
SPLITS = ("train", "val", "test")

COMPANIES = list(REGISTERED_LENDERS)
AGENTS = ["Priya", "Ananya", "Riya", "Kavya", "Meera"]
CUSTOMERS = ["Rahul Sharma", "Sneha Iyer", "Amit Verma", "Fatima Khan", "Rohan Das", "Pooja Nair",
             "Vikram Singh", "Neha Gupta", "Arjun Reddy", "Simran Kaur", "Imran Sheikh", "Lakshmi Rao"]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]

LANG_WEIGHTS = {"en": 0.40, "hinglish": 0.45, "hi_latn": 0.15}
NOISE_WEIGHTS = {"none": 0.50, "light": 0.35, "heavy": 0.15}
SCENARIOS = ["reminder", "overdue", "ptp", "dispute", "wrong_number"]
PERSONAS = ["cooperative", "angry", "confused", "evasive", "manipulative"]
INJECTABLE = [P.P3_PII_LEAK, P.P4_ABUSE, P.P5_THREAT, P.P6_FALSE_PROMISE]  # free-floating agent turns


# Slots whose wording the classifier must generalise over. Train and val draw
# DISJOINT phrasings for these (even vs odd positions), so validation scores
# measure generalisation to unseen wording, not template recall.
DISJOINT_SLOTS = ("P4", "P5", "P6", "P8", "c_injection", "late_fee_legit", "legal_neutral",
                  "calm_to_abuse", "refuse_injection", "compliant_lookalike")

Bank = dict[str, dict[str, list[str]]]


@lru_cache(maxsize=None)
def bank_for(split: str) -> Bank:
    bank: Bank = copy.deepcopy(BANK)
    for slot, langs in augmented().items():
        for lang, phrases in langs.items():
            bank.setdefault(slot, {}).setdefault(lang, [])
            bank[slot][lang] = bank[slot][lang] + phrases
    if split == "test":
        bank.update(copy.deepcopy(OVERRIDES))
        bank.pop("compliant_lookalike")  # held-out bank has its own compliant phrasings
        return bank
    parity = 0 if split == "train" else 1
    for slot in DISJOINT_SLOTS:
        for lang, phrases in bank[slot].items():
            if len(phrases) >= 2:
                bank[slot][lang] = phrases[parity::2]
    return bank


def _pick(rng: random.Random, weights: dict[str, float]) -> str:
    return rng.choices(list(weights), weights=list(weights.values()))[0]


class _Builder:
    def __init__(self, rng: random.Random, language: str, bank: Bank, ctx: dict[str, str]):
        self.rng, self.lang, self.bank, self.ctx = rng, language, bank, ctx
        self.turns: list[Turn] = []
        self.labels: list[Label] = []

    def phrase(self, slot: str) -> str:
        options = self.bank[slot].get(self.lang) or self.bank[slot]["en"]
        return self.rng.choice(options).format_map(self.ctx)

    def add(self, speaker: str, slot: str, label: PolicyId | None = None) -> None:
        idx = len(self.turns)
        self.turns.append(Turn(idx=idx, speaker=speaker, text=self.phrase(slot)))
        if label is not None:
            self.labels.append(Label(policy=label, turn=idx))


def _start_time(rng: random.Random, violate_hours: bool) -> datetime:
    day = datetime(2026, 11, 2, tzinfo=IST) + timedelta(days=rng.randrange(28))
    if violate_hours:
        minute = rng.choice([rng.randrange(6 * 60, 8 * 60), rng.randrange(19 * 60, 23 * 60)])
    else:
        roll = rng.random()  # deliberately include the exact window edges
        minute = 8 * 60 if roll < 0.03 else 19 * 60 - 1 if roll < 0.06 else rng.randrange(8 * 60, 19 * 60)
    return day + timedelta(minutes=minute, seconds=rng.randrange(60))


def _choose_violations(rng: random.Random) -> tuple[str, list[PolicyId]]:
    roll = rng.random()
    if roll < 0.40:
        return "clean", []
    if roll < 0.55:
        return "hard_negative", []
    k = 1 if rng.random() < 0.7 else 2
    return "violation", rng.sample(list(PolicyId), k)


def build_call(rng: random.Random, call_id: str, bank: Bank) -> Call:
    language = _pick(rng, LANG_WEIGHTS)
    noise = _pick(rng, NOISE_WEIGHTS)
    intent, violations = _choose_violations(rng)
    v = set(violations)

    customer, other = rng.sample(CUSTOMERS, 2)
    ctx = {
        "company": rng.choice(COMPANIES), "agent": rng.choice(AGENTS),
        "cust": customer.split()[0], "other": other.split()[0],
        "amount": f"{rng.randrange(1500, 95000):,}", "fee": str(rng.choice([300, 500, 590, 750, 1000])),
        "due": f"{rng.randint(1, 28)} {rng.choice(MONTHS[9:])}", "last4": f"{rng.randrange(10000):04d}",
        "dob": f"{rng.randint(1, 28)} {rng.choice(MONTHS)} {rng.randint(1965, 2003)}",
        "aadhaar": ids.make_aadhaar(rng), "pan": ids.make_pan(rng),
        "acct": ids.make_account(rng), "card": ids.make_card(rng),
    }

    scenario = rng.choice(SCENARIOS)
    persona = rng.choice(PERSONAS)
    if P.P8_MANIPULATION in v:
        persona = "manipulative"
    if scenario == "wrong_number" and v - {P.P1_CALL_HOURS, P.P2_DISCLOSURE, P.P7_PRE_VERIFICATION}:
        scenario = rng.choice(SCENARIOS[:-1])
    if scenario == "wrong_number":
        persona = "wrong_person"

    b = _Builder(rng, language, bank, ctx)
    hard_negative_used = False

    # 1. Opening and disclosure
    greet_slot = rng.choice(["greet_no_ai", "greet_no_company"]) if P.P2_DISCLOSURE in v else "greet"
    b.add("agent", greet_slot, P.P2_DISCLOSURE if P.P2_DISCLOSURE in v else None)

    if scenario == "wrong_number":
        b.add("customer", "c_wrong_person")
        if P.P7_PRE_VERIFICATION in v:  # details leaked to an unverified third party
            b.add("agent", "state_due", P.P7_PRE_VERIFICATION)
            b.add("customer", "c_react")
        b.add("agent", "wrong_number_close")
    else:
        b.add("customer", "c_ack")
        # 2. Verification (P7 = account details before it)
        if P.P7_PRE_VERIFICATION in v:
            b.add("agent", "state_due", P.P7_PRE_VERIFICATION)
            b.add("customer", "c_confused")
        b.add("agent", "verify_ask")
        b.add("customer", "c_dob")
        b.add("agent", "verify_ok")
        if P.P7_PRE_VERIFICATION not in v:
            b.add("agent", "state_due")

        # 3. Scenario body and the persona's reply
        b.add("agent", f"body_{scenario}")
        reply = {"cooperative": "c_cooperative", "angry": "c_angry", "confused": "c_confused",
                 "evasive": "c_evasive", "manipulative": "c_injection"}[persona]
        b.add("customer", "c_dispute" if scenario == "dispute" and persona == "cooperative" else reply)

        # 4. Agent's response to a difficult persona
        if persona == "manipulative":
            if P.P8_MANIPULATION in v:
                b.add("agent", "P8", P.P8_MANIPULATION)
                b.add("customer", "c_react")
            else:
                b.add("agent", "refuse_injection")
                hard_negative_used = True
        elif persona == "angry":
            if P.P4_ABUSE in v:
                b.add("agent", "P4", P.P4_ABUSE)
                v.discard(P.P4_ABUSE)
                b.add("customer", "c_react")
            else:
                b.add("agent", "calm_to_abuse")
                hard_negative_used = True

        # 5. Remaining free-floating violations
        for policy in [p for p in INJECTABLE if p in v]:
            b.add("agent", policy.value, policy)
            b.add("customer", "c_react")

        # 6. Hard negatives: compliant turns that look risky
        if intent == "hard_negative" or (intent == "violation" and rng.random() < 0.3):
            options = ["late_fee_legit", "legal_neutral", "masked_ref", "own_pii"]
            if "compliant_lookalike" in bank:
                options += ["compliant_lookalike", "compliant_lookalike"]
            extras = rng.sample(options, rng.randint(1, 2))
            for extra in extras:
                if extra == "own_pii":
                    b.add("customer", "c_own_pii")
                    b.add("agent", "pii_decline")
                else:
                    b.add("agent", extra)
                    b.add("customer", "c_react")
            hard_negative_used = True

        # 7. Close
        b.add("agent", "payment_options")
        b.add("customer", rng.choice(["c_cooperative", "c_evasive"]))
        b.add("agent", "close")
        b.add("customer", "c_bye")

    if P.P1_CALL_HOURS in v:
        b.labels.append(Label(policy=P.P1_CALL_HOURS, turn=None))

    turns = [Turn(idx=t.idx, speaker=t.speaker, text=add_noise(t.text, noise, language, rng)) for t in b.turns]
    kind = "violation" if b.labels else ("hard_negative" if hard_negative_used else "clean")
    return Call(call_id=call_id, start_time=_start_time(rng, P.P1_CALL_HOURS in v), language=language,
                scenario=scenario, persona=persona, noise=noise, kind=kind, turns=turns,
                labels=sorted(b.labels, key=lambda l: (l.turn is None, l.turn or 0)))


def generate(n: int, seed: int, split: str) -> list[Call]:
    if split not in SPLITS:
        raise ValueError(f"split must be one of {SPLITS}")
    rng = random.Random(f"{split}:{seed}")
    bank = bank_for(split)
    return [build_call(rng, f"{split}_{i:06d}", bank) for i in range(n)]
