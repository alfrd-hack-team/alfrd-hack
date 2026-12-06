# How we used Devin

## What we asked it to do

1. Explore the Keane & Keith data pack and the hackathon guidebook; confirm the
   Chase route on `hughes` was viable and find the planted edge cases
   (phishing email, injected invoice text, undisclosed second account,
   Jordan's assistant contradicting him, the Steamline 60-day deal).
2. Review the build plan and verify every ground-truth figure in section 4
   against the raw files (invoices, Thameside CSV, CIS statements, query list).
3. Review `person1_rules/` — it was drafted elsewhere and crashed on the real
   PDFs. Devin identified the extraction-layout mismatches, fixed three
   regexes, and got the six-test suite passing.
4. Build the rest of the backend (`chase/`): SQLite store with sha256
   deduplication, the intake worker, a Format A CSV reader that maps columns
   by header name, keyword-based claim extraction, the cross-checker that
   produces the plan's section-4.4 final state, and recheck-before-send for
   drafts. Plus `app.py`, the Streamlit review page, and the pytest suite
   including the `sam_overclaim` fixture.

## What we kept or changed

- Kept: the deterministic-rules-first design, the challenge-the-chase step,
  hash-based duplicate detection, recheck-before-send.
- Changed: the plan flags both Brixmoor CIS months (05/11 and 05/12) as
  follow-ups, but the 05/12 statement is not due until 19 December. The build
  marks it `expected` instead of chasing it early — only the genuinely
  overdue 05/11 statement is followed up.
- Changed: the plan's card-payment rule said "over £100"; the code uses £150,
  which is what isolates the £212.40 Trademill line alone. (£118.80 on 26/11
  also has no receipt but sits under the materiality threshold.)

## How we verified it

- `tests/` — 209 pytest tests + 1 xfailed at submission, covering the seed gaps, second-account ingest
  (5 Brixmoor credits totalling £5,346.00), implied CIS rates (20% on HB-0420,
  30% on the other four), the £578.00 over-deduction, the section-4.4 final
  state, idempotent re-import, the overclaim fixture and draft withdrawal.
- Manual end-to-end run: seeded the queue, dropped Sam's real transcript and
  the Thameside CSV into `intake/`, and watched every status transition in
  the event log.

PR/session links: [add if shareable]


## After submission (6 Dec)

Devin also built, on top of the above: the Why30 Part-A evidence pack and
decision-card backend in `checker.py`, the Part-B rate card UI, the
ElevenLabs agent provisioning + signed-webhook simulator
(`tools/send_test_webhook.py`), the regression suite (36 -> 209 tests),
merges of the `ideclue` and `pushkar` branches into `main`, the
connectors-style sync sidebar, `reset_demo.sh`, and `DEMO_SCRIPT.md`.
The team's entry won 1st place.
