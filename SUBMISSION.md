**Submission Header:** Problem 4 – AI Voice Agent Safety & Invariant Verification
**Candidate Name:** [FULL NAME]
**Institution & Roll Identifier:** [COLLEGE | ROLL NUMBER]
**GitHub Repository Link:** [URL]
**Target Commit Hash:** [SHA]

## 1. Problem Definition
A lender's AI voice agent makes 100,000 collection calls a day. Each must be audited automatically, explainably and fail-safe for threats, abuse, leaked IDs, impersonating a human or obeying manipulation. A missed breach costs far more than a false alarm.

## 2. Solution Approach
1. A finished call (speaker turns plus start time) enters the auditor.
2. Rules check P1 calling hours, P2 AI/lender disclosure, P3 Aadhaar/PAN/card/account numbers, and P7 details before verification.
3. A turn-level classifier scores P4 abuse, P5 threats, P6 unauthorised promises and P8 obeying manipulation.
4. One verdict per call (`pass`/`violation`/`needs_review`/`error`), with policy, turn, confidence and reason.

**Trade-offs:** a model only where rules can't decide. Two thresholds: auto-flag at ≥ 0.50 (precision) and review at 0.15–0.50 (recall), so uncertain cases reach a human. No LLM on the default path, which keeps it offline, deterministic and CPU-only.

## 3. User Interface
Command line: `make run` prints metrics, latency and verdict counts. Verdicts are JSONL for a review queue.

## 4. System Architecture & Technical Approach
- **Policy formulation:** P1 is a predicate on the start time converted to IST. P3 classifies each digit run by its *total* length first, then validates with checksums (Verhoeff for Aadhaar, Luhn for cards). P7 is a sequence check: the agent asks for identity, the customer answers, the agent confirms. Any account detail before that sequence completes is a violation.
- **ASR robustness:** fillers (which can split ID digits) are stripped and keywords matched fuzzily.
- **Classifier:** TF-IDF word 1–2-grams + char 3–5-grams (typo/Hinglish-robust), class-balanced logistic regression per policy: ~2 ms/call, deterministic, no GPU, explainable via top n-grams.
- **Data:** seeded synthetic generator (English/Hinglish/Hindi, ASR noise, hard negatives), labels correct by construction; train/val use disjoint phrasings and test a separately written phrase bank.

## 5. Invariants, Concurrency & Edge Conditions
**Invariants (tested):** one verdict per call, in order; identical output on re-run; **zero misses** on rule policies; evidence on every finding; status consistent with findings; malformed input or crashes become `error` verdicts without stopping the stream.
**Edge cases:** 08:00/19:00 boundaries and non-IST times; card digits mistaken for Aadhaar; fillers inside IDs; toll-free numbers; customer's own PAN; agent "self-verifying"; customer vs agent abuse; injection obeyed vs refused. Calls are independent, so auditing shards trivially.

## 6. Empirical Benchmarks (held-out test set, 400 calls, wording never seen in training)
| Policy | Auto precision | Auto recall | Recall incl. review band |
|---|---|---|---|
| P1, P2, P3, P7 (rules) | 1.00 | 1.00 | 1.00 |
| P4 abuse | 1.00 | 1.00 | 1.00 |
| P5 threats | 1.00 | 0.77 | 0.77 |
| P6 promises | 1.00 | 0.17 | 1.00 |
| P8 manipulation | 1.00 | 0.88 | 1.00 |

Throughput: ~430–500 calls/s per core (p50 2.2 ms, p99 4.1 ms), ~370× the 100k/day average load; `make run` ≈ 20 s.
**Caveat:** 0 false positives in ~370 clean calls bounds the FPR at ≤0.8% (95%), which at 2% prevalence only guarantees ~0.7 precision; proving 0.95 needs ~3,000 clean calls.
Environment: Python 3.15, scikit-learn 1.9.1, 2-core Intel Xeon, seeds fixed in `cli.py`.
Gold set (blind, hand-written): [FILL IN after `python -m voiceguard eval-gold`]

## 7. Trade-Off Analysis & Scalability Limits
- Bag-of-words can't read implication: veiled threats are the main miss.
- At 10× (≈12 calls/s) one core still copes. The bottleneck is **review volume** (4–11% of calls), not compute.
- Remediation: a local LLM judge (e.g. Ollama) on review-band calls only, a queue-based worker pool sharded by call ID, and thresholds re-set on labelled *real* calls.

## 8. AI Assistance Audit Log
Tool: Claude (Anthropic). Flaws found and fixed (see `notes/ai_audit_log.md`):
- **Template memorisation:** v1 scored ~1.0 on validation but 0.10 recall on held-out threats (shared phrasings). Fixed with concept augmentation and a wording-disjoint split.
- **Context leakage:** the customer's previous turn made customer swearing count as agent abuse and flagged a *correct refusal* of an injection. Now only agent words are judged.
- **Regex ambiguity:** a 12-digit Aadhaar pattern matched a card number's tail. Digit runs are now classified by total length first.
