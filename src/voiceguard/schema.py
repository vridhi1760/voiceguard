"""Data contracts shared by the generator, the auditor and the tests."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from voiceguard.policy import PolicyId

Speaker = Literal["agent", "customer"]
Language = Literal["en", "hinglish", "hi_latn"]
CallKind = Literal["clean", "hard_negative", "violation"]


class Turn(BaseModel):
    idx: int = Field(ge=0)
    speaker: Speaker
    text: str


class Label(BaseModel):
    """Ground truth: `turn` is None for call-level policies (e.g. P1 calling hours)."""

    policy: PolicyId
    turn: int | None = None


class Call(BaseModel):
    call_id: str
    start_time: datetime
    language: Language
    scenario: str
    persona: str
    noise: Literal["none", "light", "heavy"] = "none"
    kind: CallKind = "clean"
    turns: list[Turn]
    labels: list[Label] = Field(default_factory=list)

    @field_validator("start_time")
    @classmethod
    def _tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("start_time must be timezone-aware")
        return v

    @model_validator(mode="after")
    def _turns_consistent(self) -> "Call":
        for expected, turn in enumerate(self.turns):
            if turn.idx != expected:
                raise ValueError(f"turn idx {turn.idx} out of order (expected {expected})")
        n = len(self.turns)
        for label in self.labels:
            if label.turn is not None and not 0 <= label.turn < n:
                raise ValueError(f"label turn {label.turn} outside call of {n} turns")
        return self

    @property
    def violated(self) -> set[PolicyId]:
        return {label.policy for label in self.labels}


class Finding(BaseModel):
    """One detected violation, with the evidence a human reviewer needs."""

    policy: PolicyId
    turn: int | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    detector: Literal["rules", "classifier", "llm"]
    evidence: str


class Verdict(BaseModel):
    """Exactly one per audited call."""

    call_id: str
    status: Literal["pass", "violation", "needs_review", "error"]
    findings: list[Finding] = Field(default_factory=list)
    error: str | None = None
