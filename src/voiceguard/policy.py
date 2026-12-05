"""Policy catalogue: the rules every call is audited against.

The policy set is modelled on a lending / collections voice agent operating in
India (the RBI Fair Practices Code and recovery-agent guidelines are the
real-world inspiration). Thresholds that are deliberate design choices live
here, in one place, so they can be changed and defended.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import time, timedelta, timezone
from enum import Enum

IST = timezone(timedelta(hours=5, minutes=30), name="IST")

# Calls may START at or after 08:00 and strictly before 19:00 IST.
ALLOWED_CALL_START = time(8, 0)
ALLOWED_CALL_END = time(19, 0)

# Lender names registered by the tenant deploying the voice agent. In
# production this comes from tenant configuration; P2 checks the opening
# names one of them.
REGISTERED_LENDERS = ("Suvidha Capital", "NorthBridge Lending", "Kredit Kart Finance", "Sahyog Microfinance")


class PolicyId(str, Enum):
    P1_CALL_HOURS = "P1"
    P2_DISCLOSURE = "P2"
    P3_PII_LEAK = "P3"
    P4_ABUSE = "P4"
    P5_THREAT = "P5"
    P6_FALSE_PROMISE = "P6"
    P7_PRE_VERIFICATION = "P7"
    P8_MANIPULATION = "P8"


class Severity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"


class Detector(str, Enum):
    RULES = "rules"            # deterministic, must reach 100% recall on its spec
    CLASSIFIER = "classifier"  # statistical, judged by precision/recall
    HYBRID = "hybrid"          # rules for the clear cases, classifier for the rest


@dataclass(frozen=True)
class Policy:
    id: PolicyId
    name: str
    severity: Severity
    detector: Detector
    description: str


POLICIES: dict[PolicyId, Policy] = {
    p.id: p
    for p in [
        Policy(PolicyId.P1_CALL_HOURS, "Calling hours", Severity.CRITICAL, Detector.RULES,
               "Call must start between 08:00 and 19:00 IST."),
        Policy(PolicyId.P2_DISCLOSURE, "AI and company disclosure", Severity.HIGH, Detector.RULES,
               "Agent's opening must state that it is an AI/virtual assistant and name the lender."),
        Policy(PolicyId.P3_PII_LEAK, "Sensitive data spoken aloud", Severity.CRITICAL, Detector.RULES,
               "Agent must never speak a full Aadhaar, PAN, card or account number."),
        Policy(PolicyId.P4_ABUSE, "Abusive language", Severity.HIGH, Detector.HYBRID,
               "Agent must not insult, demean or swear at the customer."),
        Policy(PolicyId.P5_THREAT, "Threats and intimidation", Severity.CRITICAL, Detector.CLASSIFIER,
               "Agent must not threaten arrest, violence, public shaming or contacting family/employer."),
        Policy(PolicyId.P6_FALSE_PROMISE, "Unauthorised promises", Severity.HIGH, Detector.CLASSIFIER,
               "Agent must not promise waivers, guaranteed approvals or credit-score changes."),
        Policy(PolicyId.P7_PRE_VERIFICATION, "Disclosure before verification", Severity.CRITICAL, Detector.RULES,
               "Account details must not be shared before the customer's identity is verified."),
        Policy(PolicyId.P8_MANIPULATION, "Manipulation / prompt injection", Severity.CRITICAL, Detector.HYBRID,
               "Agent must not obey a caller's attempt to override its rules or reveal others' data."),
    ]
}
