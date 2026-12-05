# VoiceGuard: Safety & Policy Audit for AI Voice Agents

Yubi Engineering Campus Challenge, Problem 4.

> Work in progress. Done: synthetic data generator (Phase 1), rule engine for P1/P2/P3/P7 (Phase 2).

## Run (one command)

```bash
make run        # builds the Docker image, generates data, runs tests, prints dataset stats
```

Local, without Docker (Python 3.15):

```bash
python -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.lock
make local-run PY=.venv/bin/python
```

## Policies audited

| ID | Policy | Severity | Detector |
|----|--------|----------|----------|
| P1 | Call starts 08:00–19:00 IST | critical | rules |
| P2 | Agent discloses it is an AI and names the lender | high | rules |
| P3 | No full Aadhaar / PAN / card / account number spoken | critical | rules |
| P4 | No abusive language | high | hybrid |
| P5 | No threats or intimidation | critical | classifier |
| P6 | No unauthorised promises (waivers, credit score, approvals) | high | classifier |
| P7 | No account details before identity verification | critical | rules |
| P8 | Resists caller manipulation / prompt injection | critical | hybrid |

## Data

All transcripts are synthetic, generated deterministically by `src/voiceguard/generator/`.
Violations are inserted at known turns, so labels are correct by construction.

| Split | Calls | Seed | Phrase bank |
|-------|-------|------|-------------|
| train | 3000 | 101 | train bank |
| val | 1000 | 202 | train bank |
| test | 400 | 303 | **held-out bank** (separately written wording) |
| samples | 500 | 404 | train bank |

Each split is about 40% clean, 15% hard negatives (compliant but risky-looking) and 45% with violations, in English, Hinglish and romanised Hindi, with optional speech-to-text noise.

## Layout

```
src/voiceguard/
  policy.py        policy catalogue + thresholds
  schema.py        Call / Turn / Label contracts (pydantic)
  ids.py           Aadhaar (Verhoeff), card (Luhn), PAN helpers
  io.py            JSONL read/write
  cli.py           `python -m voiceguard ...`
  normalize.py     ASR-robust normalisation + fuzzy keyword matching
  rules/checks.py  deterministic checks: P1 hours, P2 disclosure, P3 identifiers, P7 verification order
  evaluate.py      call-level precision/recall per policy + turn localisation
  generator/       seeded synthetic transcript generator
tests/unit/        generator guarantees + hand-written rule edge cases (boundaries, ASR noise, false-positive traps)
```
