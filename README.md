# Last Ask — a chase agent for Keane & Keith

Team: **Last Ask (LA)** · Track: **Agents in the Middle (Alfrd × Cognition)** · Route: **Chase**, reached Level 2 (replies are ingested and re-checked; one conflict goes to Fiona — a Level 3 behaviour) · Client: **Sam Hughes (`hughes`)**

**Demo video:** [LOOM/YOUTUBE LINK]

When Sam's records have gaps, Tom needs the right question asked and the answer checked, so Fiona can sign off knowing what is proven and what is not. The agent finds the gaps in Sam's quarter, works out what each missing figure should be, challenges its own chase before asking anyone, then processes his voice-note reply and the surprise bank file he sends — and leaves Fiona only the decisions that need a person.

## One result a judge can verify

`HB-0425`: invoice £1,600.00, CIS labour £1,500.00, so expected net £1,300.00 at Sam's registered 20% CIS rate. The payment found in the undisclosed Thameside account is **£1,150.00 on 16/10/2026** (`this-week/hughes/bank/Statement_2026-09-01_2026-11-30.csv`, row 15) — an implied deduction rate of **30%**. Across the four payments since October, Sam was over-deducted **£578.00**. The agent flags the rate anomaly, the undisclosed account, and the still-missing CIS statements to Fiona instead of booking them.

## The first incomplete case sent to a person

The Brixmoor deduction rate: the money was found, but 30% was deducted instead of Sam's verified 20% — a possible HMRC verification failure by the contractor. The agent can't confirm why, so it goes to Fiona with the invoice, payment and calculation side by side.

## How to run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m chase.worker --pack keane-keith-pack-full --db chase.db --once  # seeds the db; drop --once to also watch intake/
.venv/bin/streamlit run app.py -- --pack keane-keith-pack-full --intake intake  # accountant review workspace
```

Sign-in is a single local demo account (Fiona Keane) — it is not real authentication. If `LAST_ASK_PASSWORD` is set in the environment, the app asks for Fiona's email (`fiona@keane-keith.test`) and that password; otherwise it offers a one-click "Continue as Fiona Keane" demo sign-in — never use that mode with real client data. To enable the password prompt, pass it to the Streamlit process itself, e.g.:

```bash
read -s LAST_ASK_PASSWORD && export LAST_ASK_PASSWORD   # type the password, Enter
.venv/bin/streamlit run app.py -- --pack keane-keith-pack-full --intake intake
```

Demo order: open Fiona Keane's demo workspace, select **Open Sam Hughes**, then use **Add evidence** — uploads are ingested and the checker runs live, no watcher needed. First import `this-week/hughes/transcripts/00000026-AUDIO-2026-12-02-21-47-10.txt` (reply recorded, nothing verified yet), then `this-week/hughes/bank/Statement_2026-09-01_2026-11-30.csv` and watch the payment chase resolve and the CIS difference surface. Alternatively drop the same files into `intake/` while the worker runs. For a clean rehearsal without touching existing evidence, seed a new database with `--db rehearsal.db --intake rehearsal-intake --once`, then pass those same two paths to Streamlit. Use unused paths for each rehearsal.

Tests: `.venv/bin/python -m pytest -q tests person1_rules/tests`.

## Signed ElevenLabs post-call webhook (optional)

A small stdlib receiver imports the signed post-call transcript for the one trusted demo agent bound to Sam's case, via the normal intake path — the signature authenticates the provider, not the caller, and a reply alone never verifies payments. In the ElevenLabs dashboard configure a post-call webhook for `post_call_transcription` events pointing at your HTTPS-forwarded receiver URL (`/webhooks/elevenlabs`), set `ELEVENLABS_WEBHOOK_SECRET` and `ELEVENLABS_AGENT_ID` in the receiver's environment (secrets manager or shell, never Git), then:

```bash
.venv/bin/python -m chase.elevenlabs_webhook --db chase.db --pack keane-keith-pack-full --intake intake --port 8765
```

It binds to 127.0.0.1 — forward only this port over HTTPS, not the Streamlit port. Call the demo agent, then reload Sam's case (or enable Live refresh) to see the reply land. Do not hand the public agent link to real clients; real provider delivery needs your own HTTPS endpoint and hasn't been verified here.

## What we built today

- `person1_rules/` — gap-finding, expected values and challenge rules (steps 1–3)
- `chase/` — SQLite store with hash-based duplicate detection, intake worker, Format A CSV reader (maps columns by header name), keyword claim extraction, cross-checker, draft recheck-before-send
- `app.py` — Fiona's review page: queue, evidence panel (file + row), decisions, drafts, activity log
- `tests/` — pytest suite including `tests/sam_overclaim/`, a labelled fixture where Sam claims he was paid in full but only one of five payments exists

## What we reused

- **Keane & Keith synthetic data, Alfrd** (CC BY 4.0) — client files, starter bank lines (`starter/data/bank_lines.jsonl`), formats and calendar rules
- The pack's MIT-licensed Python starter for the common bank-line shape and source references

## What is mocked or role-played

- The voice conversation with "Sam" is a teammate role-playing him through an ElevenLabs agent — labelled as such in the video. The transcript it produces is processed for real by the same intake path as Sam's real voice note.
- `tests/sam_overclaim/` is a synthetic test fixture, not client data.
- No messages are sent to real accounts; drafts are approved in the UI only.

## Access boundaries

- Client files are read-only; new evidence lands only via `intake/`.
- Outgoing messages are drafts until a person approves, and every draft is re-checked against the evidence before it can be approved. Approval is local only — no message is ever sent.
- The voice agent is given only the open questions, never raw bank files.
- Keys live in `.env` (see `.env.example`), never in the repo or recordings.

## Team contributions

- [Person 1] — gap rules, expected values, challenge step and their tests (`person1_rules/`)
- [Person 2] — store, worker, intake readers, checker and e2e tests (`chase/`, `tests/`)
- [Person 3] — Fiona's review page and the demo path (`app.py`)
- [Person 4] — ElevenLabs voice agent, demo script and narration

## How we used Devin

We used Devin to explore the data pack and to build the chase backend (`chase/`), the review page and the end-to-end tests against person-1's rules. We reviewed each change against the plan's ground-truth figures and ran the test suite ourselves. See `DEVIN.md` for details.

Showcase: yes
