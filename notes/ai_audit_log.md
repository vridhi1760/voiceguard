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

## Bug 2: keyword-based verification detection broke on speech-to-text noise
- What the AI wrote: the P7 rule treated an agent turn as "verification question" only if it
  contained birth/janam/dob, and as "verification done" if it contained verified/verification.
- Symptom: 12 false alarms on train (precision 0.946). In each one, "birth" was garbled to "bith"/"brth",
  so the question was never recognised, verification was never marked done, and normal
  post-verification account details were flagged.
- Fix: detect the SEQUENCE (agent asks about identity -> customer answers -> agent confirms),
  with a wider vocabulary for the question. P7 precision went to 1.000 with recall unchanged.
  Added a test that the agent cannot "self-verify" without a customer answer in between.

## Bug 3 (caught in review): toll-free numbers would be flagged as account-number leaks
- The P3 rule treated any 9+ digit run in an agent turn as a full account number.
- An agent legitimately reading "1800 123 4567" (a helpline) would be flagged.
- Fix: exclude 10/11-digit runs starting with 1800/1860. Covered by unit tests.
