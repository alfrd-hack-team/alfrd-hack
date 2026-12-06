# PROGRESS — Last Ask (LA), ALFRD Hackathon

Internal working document for review. Written 2026-12-05, ~13:30 London.
Branch: `Artem` on github.com/alfrd-hack-team/alfrd-hack. All code is
committed and pushed there; `main` is intentionally just the stub.

## Scope

Team Last Ask (LA). Track: Agents in the Middle, **Chase** route.
Client: **Sam Hughes (`hughes`)** only. Build plan:
`Chase_agent_build_plan.md` in repo root.

One agent workflow: find gaps in Sam's Sep–Nov records, compute expected
values, challenge its own chase before asking anyone, ingest his reply
(voice-note transcript) plus a surprise bank CSV, re-check every item
against evidence, and escalate unprovable items to Fiona via a review UI.

## What is built and verified

| Component | File(s) | State |
|---|---|---|
| Steps 1–3 rules: readers, gaps, expected values, challenge | `person1_rules/person1_rules.py` | done, tested |
| Person-1 tests | `person1_rules/tests/test_person1.py` | 10 tests pass |
| SQLite store: schema, sha256 dedup, events log, drafts, decisions | `chase/db.py` | done (WAL mode) |
| Intake readers: Format A CSV (header-name mapped), transcripts, accounts.json | `chase/readers.py` | done |
| Claim extraction from transcripts (keyword rules) | `chase/claims.py` | done, deliberately simple |
| Cross-checker: re-evaluates all items after new evidence | `chase/checker.py` | done |
| Drafts incl. withdraw + recheck-before-send | `chase/drafts.py` + checker logic | done |
| Worker: seeds queue via person1_rules, polls `intake/` every 2s | `chase/worker.py` | done |
| Fiona's review page (Streamlit): queue sorted by expected value, evidence panel, decisions, drafts, activity log | `app.py` | done, smoke-tested live |
| E2E tests incl. hostile-input and overclaim fixtures | `tests/test_chase.py`, `tests/sam_overclaim/` | 9 tests pass |

**19/19 tests pass as of ~13:30; 209 + 1 xfailed at submission.** Run: `person1_rules/.venv/bin/python -m pytest -q tests person1_rules/tests`
(venv has pypdf 7.2.0, pytest 9.2.0, streamlit 1.68.0; Homebrew Python 3.14,
PEP 668 — system pip unusable).

## Verified ground truth (checked against the pack data, not assumed)

- 5 Brixmoor invoices HB-0420→HB-0440 unpaid in main Foundry account;
  expected **£5,924.00** net at 20% CIS on labour.
- Surprise Thameside CSV (sort 12-34-59, acct 45678123): all 5 paid,
  total **£5,346.00** → implied 30% deduction on 4 of them
  → **£578.00 over-deducted** since October.
- `accounts.json` lists only the Foundry account → second account is
  genuinely undisclosed → flagged for Fiona.
- `Brixmoor_CIS_2026-10-05.pdf` proves HB-0420 paid 02/10/2026 at
  **£1,120.00 — exactly the 20% net** (invoice, statement, bank all agree).
- The 20% rate itself is parsed from
  `clients/hughes/hmrc/HMRC_CIS_Registration_2022-03-14.pdf` and attached
  as evidence — not hardcoded in output.
- Fiona's real query list (xlsx, parsed via stdlib zipfile) asks exactly
  the 3 questions the agent derives — pinned by
  `test_items_match_fionas_query_list`.
- £212.40 Trademill card payment = `hug-bank-202610-0034`;
  £2,660 Calloway credit = `hug-bank-202610-0053`.
- CIS tax months end on the 5th; statements due by the 19th. Deliberate:
  Brixmoor's 05/12 statement is `expected` (due 19 Dec, not yet late);
  only 05/11 is `follow_up`. If a judge asks, this is intentional.
- HB-0440 due 27/11 is correctly past-due as of AS_OF = 2026-12-04.

## Final state after real-file ingest (verified live)

`verified`: Brixmoor unpaid item (5 credits matched by payment ref).
`for_fiona`: deduction-rate £578, undisclosed account, £212.40 card
(Sam explained but no receipt). `follow_up`: both missing 05/11 CIS
statements. `expected`: both 05/12 statements. Drafts to Sam auto-withdrawn
when their question was answered.

## Bugs found by stress-testing and fixed

- One malformed CSV row (e.g. `£abc` amount) crashed the entire worker
  mid-batch → `ingest_file` now catches parse errors, logs an event,
  continues.
- Header-only CSV produced a phantom `hughes:account:-` undisclosed-account
  item → empty statements ingest nothing; checker skips blank account ids.
- `pypdf.PdfStreamError` escaped the reader except-clauses → now catch
  `Exception`, warn to stderr, skip file (run degrades gracefully:
  fewer invoices = lower expected total, missing statement surfaces as
  its own gap).
- person1 test PACK default pointed at a wrong dir name → self-locating now.

Also probed and confirmed safe: renamed duplicate file (sha256 dedup),
overlapping statement with same transactions (matching dedupes by invoice
ref — no double count), empty CSV / `.md` / `.pdf` / `.txt` classification,
idempotent re-import.

## Honest limitations (for the reviewer to scrutinize)

- **No LLM anywhere.** Regex PDF extraction, keyword claims, rule-based
  checks. Deliberate for determinism; brittle to unseen layouts.
- Hardcoded to Sam: `CLIENT = "hughes"` in worker/checker/person1_rules,
  `MAIN_SORT/MAIN_ACCOUNT` in worker.py, `CONTRACTORS` map in checker.py,
  subject keywords in claims.py (`brixmoor`, `trademill`, `calloway`),
  "Sam"/"Brixmoor" strings in reasons and draft texts, `AS_OF` fixed date.
  Generalization = new seed inputs, not new code paths — unproven claim.
- Receipt matching uses filename dates only (JPGs have no EXIF).
- Materiality threshold is £150, not £100 as early plan text said
  (at £100 the receiptless £118.80 Trademill debit also flags → 4 items).
- Checker's over-deduction expression uses `sum(...) * -1` + `abs()` —
  works, ugly.
- worker `--once` re-scans all of `intake/` each run; dedup by sha covers
  it, but error files re-log each pass.
- claims.py can't detect a reply that is partly wrong in novel ways —
  it only detects presence/absence of expected subjects.
- Seed check in worker.main() looks up the hardcoded hughes unpaid item id.

## Remaining work (not mine)

- Demo video ≤2 min: worker running + `streamlit run app.py`, live file
  drop is the 0:55–1:25 moment. Restart Streamlit before recording
  (it holds the old db connection).
- Person 4 ElevenLabs voice agent — optional; fallback TTS; the real
  transcript path already proves ingestion.
- README placeholders: `[LOOM/YOUTUBE LINK]`, `[Person 1–4]` names.
- BuilderBase submission by 15:00 (repo link: `Artem` branch until merged,
  or merge first then submit main).
- Optional pending: `--client` CLI flag (partial generality claim).

## Commands

```bash
cd "/Users/artemgoriunov/Desktop/Alfrd hack"
PY=person1_rules/.venv/bin/python
$PY -m chase.worker --pack keane-keith-pack-full --db chase.db --intake intake   # watch mode
person1_rules/.venv/bin/streamlit run app.py                                   # review UI
$PY -m pytest -q tests person1_rules/tests                                     # 19 tests
# demo input:
cp keane-keith-pack-full/this-week/hughes/transcripts/00000026-AUDIO-2026-12-02-21-47-10.txt intake/
cp keane-keith-pack-full/this-week/hughes/bank/Statement_2026-09-01_2026-11-30.csv intake/
```

## Review questions for the second LLM

1. Is any ground-truth figure above inconsistent with the pack?
2. Any correctness bug in checker.py's matching/rate/tax-month logic?
3. Does anything in README.md overclaim relative to this list?
4. Is the "deterministic beats LLM for the trust rubric" argument sound?
5. What is the single highest-value change still feasible before 15:00?


---

## Final state (post-submission update, 6 Dec)

**Result: 1st place, ALFRD Hackathon (Agents in the Middle, Chase route).**

Everything below landed between ~13:30 and the 15:00 deadline; `main` and
`Artem` are identical and fully merged (all teammate branches in).

### Added after the table above

- **Why30 rate card, Part A+B** (`checker.py` + `app.py`): the £578
  deduction-rate finding rendered as a decision card — timeline strip
  (2 payments @20% -> new-system email -> 4 @30%), running shortfall,
  hypothesis labelled as hypothesis, UTR V9012345001 pulled from
  Brixmoor's own CIS statement, recheck-gated Send to Brixmoor button.
- **ElevenLabs agent, real**: `agent_6801m9389fg1esbvm7hm2nk01z2b`
  ("Last Ask: Sam Hughes chase", Alice voice, `eleven_turbo_v2`,
  spec prompt, 3-min cap) created via API; key + id in `.env`
  (gitignored). Signed webhook receiver (`chase/elevenlabs_webhook.py`)
  + `tools/send_test_webhook.py` simulator verified end-to-end.
- **Call Sam (voice) tab** (pushkar): simulated call in-app — agent
  script built from live db evidence, canned honest/overclaim/injection
  replies ingested through the real intake path with before/after table.
  Became the primary demo call path.
- **Adversarial self-play** (pushkar): `adversarial/` package — oracle,
  zero-sum evaluator, 12 replay fixtures, sidebar panel
  (`LAST_ASK_SELFPLAY=1`). Attack success 80% -> 0% offline.
- **Claim inbox/review redesign** (ideclue): landing inbox, claim-first
  review (What Sam said / What the records support), per-invoice
  inspector, connected-sources sidebar with Sync now.
- **Regression suite**: 36 -> 209 tests + 1 xfailed
  (`test_readers/claims/units/demo_flow/voicecall/adversarial/`).
  CI green on both branches.
- **Demo tooling**: `DEMO_SCRIPT.md` (2-min script), `reset_demo.sh`
  (pre-sync reset per take), Loom video v2 embedded in README
  (`assets/demo/`).
- **UI polish**: bright blue theme, inbox status summary, friendlier
  approve buttons, self-play hidden by default.

### What the README claims now

Showcase-format README: logo, embedded MP4 + Loom link, sponsor credits,
self-play metrics (80% -> 0% attack success, 0% false escalation on
offline + ReconEval), 209-test suite. Still honest: no messages are
ever sent, voice agent only collects, demo sign-in is not real auth.
