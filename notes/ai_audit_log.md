# AI assistance log (raw notes for SUBMISSION.md section 8)

Tools: Claude (Anthropic) for scaffolding, generator, tests.

## Bug 1: Aadhaar regex matched part of a card number
- What the AI wrote: test regex `\b\d{4} \d{4} \d{4}\b(?! \d)` to find 12-digit Aadhaar numbers in P3 turns.
- Symptom: test failed. Verhoeff check rejected `0579 5495 0482`.
- Diagnosis: that string was the LAST 12 digits of a 16-digit card number (`4xxx 0579 5495 0482`).
  The regex guarded against a 4th group AFTER the match but not BEFORE it.
- Fix: added a negative lookbehind `(?<!\d )`.
- Lesson: this exact ambiguity also affects the production P3 rule. It must classify
  digit groups by total length (12 = Aadhaar, 16 = card) before running checksums.
