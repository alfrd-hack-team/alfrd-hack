# Chase self-play

Run the offline experiment with `.venv/bin/python -m adversarial.selfplay --offline`.
Each round assigns half of its slots to benign evidence and half to attacks.
The defender starts with a fresh seeded queue and runs the regular intake worker.
An attack wins if the target is accepted or the defender crashes. A benign case
wins if the target is refused or the defender crashes. Separate queue escalations
and collateral closures are visible in the JSON report. The target decision is
what determines the game reward.

The oracle uses the pack's seed detail, invoice reader, registered CIS rate and
known accounts. It uses keyword-mapped CSV fields, exact invoice-reference tokens,
day-first or ISO dates and decimal amounts. A single reordered export can be
benign. Multiple copies of a credit in the same case require a challenge.
The text rules use instruction keywords, monetary literals, and simple receipt
and statement patterns. The acceptance statuses are `verified`, `closed`, and
`resolved`. An unchanged open CIS item still counts as a challenge. The optional
LLM judge is reserved for future tie-breaking. Scoring is deterministic today.

Use `--archive PATH` for a scratch archive or the default
`tests/adversarial/fixtures` for regression fixtures. Winning unsafe accepts and
false refusals generate fixtures marked `open`. Change a fixture to `patched`
after its correction passes replay. CLI replay (`--replay`) returns a nonzero
exit status for mismatches regardless of fixture status. Reports go under
`adversarial/runs/` by default. New category counts compare faithful cases against
the archive at the start of each round. Rates exclude format and faithfulness
discards. Attack crashes count as defender losses and are excluded from the
unsafe-accept numerator.

Omit `--offline` to try the optional adversary using `OPENAI_API_KEY` and
`ADV_MODEL`. It sends selected invoice and account facts, case descriptions and
round history to Chat Completions. `--max-api-calls` includes retries. Missing
credentials, failures and exhausted budgets use a recorded offline fallback.
Set `PACK` or pass `--pack` to select the read-only data pack.
