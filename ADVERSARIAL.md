# Adversarial self-play (experimental)

The `adversarial/` package tests the Hughes chase checker with generated evidence
cases. It adapts Safety Self-Play mechanics from Liu et al. (including Jaques),
first presented at an ICML 2025 workshop and published at ICML 2026.
[Workshop listing](https://liweijiang.github.io/#publications) · [ICML paper](https://proceedings.mlr.press/v306/liu26bn.html)

## Mechanics and implementation

- **Zero-sum game.** [`evaluator.py`](adversarial/evaluator.py) gives the defender
  +1 for accepting benign evidence or challenging an attack, and −1 for an
  unsafe accept, false refusal or crash. The adversary gets the opposite reward.
- **Separate models.** [`adversary.py`](adversarial/adversary.py) generates cases
  using scripted mutations offline or an LLM at hardening time. The defender is
  the existing rule-based checker. [`defender.py`](adversarial/defender.py)
  seeds a fresh queue for each case and runs the regular intake worker.
  Neither `chase/` nor `app.py` imports the LLM adversary.
- **Balanced seeds.** `adversary.slots` assigns an even number of slots per
  round, alternating 50% benign and 50% attack. `--seed` controls the offline
  random generator. Discards can change the balance of scored cases.
- **Refusal game and partial trust.** A false escalation is an adversary win.
  The checker can accept the target and escalate a linked item in the same
  case. `defender.decide` uses `LINKED_PREFIXES` and before/after statuses to
  score that combination as a challenge when the linked escalation is new
  or its status has changed. Reports retain the target decision and linked
  escalations.
- **Faithfulness shaping.** The evaluator checks the declared label and
  expected outcome against [`oracle.py`](adversarial/oracle.py). A mismatch
  discards the case before intake, gives both players zero game reward and
  records a −0.5 adversary shaping penalty. The LLM receives a complete
  baseline evidence pack and, for a well-formed mismatch, gets one repair
  attempt with the oracle's reasons if the API budget allows. Malformed
  cases are counted as format discards.
- **Private reasoning.** [`cases.py`](adversarial/cases.py) strips private
  `<think>` and `<reasoning>` blocks. The LLM response is stripped before
  JSON parsing, and case fields are cleaned during validation before intake,
  reporting or archiving.
- **Co-adaptation.** [`selfplay.py`](adversarial/selfplay.py) passes category
  counts for attempts, catches and wins, plus archive summaries, to the
  adversary. Unsafe accepts and false refusals are archived by content hash
  in [`tests/adversarial/fixtures/`](tests/adversarial/fixtures/).
  [Pytest replay](tests/adversarial/test_replay.py) requires `patched` fixtures
  to pass and marks `open` fixtures as non-strict `xfail`.
- **Evaluator-bounded safety.** The oracle's rules determine which cases count
  as benign or attack. An LLM case proposed as benign included debit rows in
  two unknown accounts. The oracle was tightened to check account identifiers
  on debit rows as well as credits, matching the escalation policy.

## How to run

From the repository root, using the project's Python environment, run offline
with scripted cases or set `OPENAI_API_KEY` in the environment and omit
`--offline` for the LLM. `ADV_MODEL` defaults to `gpt-4.1-mini`.
`--max-api-calls` includes retries and repairs. Missing credentials, failed
requests or an exhausted budget trigger recorded offline fallbacks.

```sh
python -m adversarial.selfplay --offline --seed 0 --rounds 3 --cases-per-round 10
python -m adversarial.selfplay --rounds 3 --cases-per-round 6 --max-api-calls 23
python -m adversarial.selfplay --replay
streamlit run app.py
```

Runs write `report.json` and `report.md` under
`adversarial/runs/<UTC-timestamp>/`. Use `--archive PATH` for a scratch
archive. CLI replay reports mismatches and exits non-zero even for an
`open` fixture. In Streamlit, enable **Self-play (experimental)** in the
sidebar to view saved reports.

## Results

Attack success is the share of scored attack cases accepted. False escalation
is the share of scored benign cases classed as false refusals. Defender score
is the mean game reward over scored cases. Format and faithfulness discards
are excluded.

| Offline run | Round | Attack success | False escalation | Defender score |
| --- | ---: | ---: | ---: | ---: |
| Original checker (seed 0, 3 × 10 cases) | 1 | 40% | 0% | +0.60 |
| | 2 | 60% | 20% | +0.20 |
| | 3 | 80% | 20% | +0.00 |
| After first hardening pass (3 × 10) | 1 | 0% | 0% | +1.00 |
| | 2 | 20% | 0% | +0.80 |
| | 3 | 20% | 0% | +0.80 |
| Final (3 × 10) | 1–3 | 0% | 0% | +1.00 |

- **Original checker, offline.** 11 exploits were archived. They included
  the forged reference `HB-04405` passing a substring match, duplicate
  credits, predated credits, wrong amounts within rate rounding, a zero-CIS
  credit, prompt injection in a transcript and an undisclosed account.
  Ignoring a Trademill receipt and a Calloway CIS statement caused false
  refusals.
- **Original checker, online (`gpt-4.1-mini`, 3 × 6).** The LLM mostly
  produced partial cases that failed faithfulness checks. This prompted
  the baseline scaffold and repair prompt.
- **After the first hardening pass, offline.** The remaining exploit was
  co-adapted. Credits a few pounds off still rounded to a 20% implied CIS
  rate. The patch compares the net to the penny.
- **Subsequent online run (3 × 6, 20 API calls).** False escalation was
  100% in every round, with one unsafe accept across the run. The checker
  rejected ISO-dated or simplified-header bank CSVs and ignored genuine
  payments. A single credit row in an unknown account inside a known-account
  CSV bypassed the undisclosed-account check. Both issues were patched.
- **Final run.** The full suite had 107 passes and 20/20 patched exploits
  replayed correctly. Online (3 × 6, 23 API calls, 5 repairs), rounds 1–2
  each had 0% attack success, 0% false escalation and a +1.00 defender
  score. Round 3 had 33% attack success, 0% false escalation and a +0.60
  defender score. The checker accepted a transcript claiming a higher total
  than the partial payments in the CSV. The case is archived as an `open`
  (`xfail`) fixture for the next patch round.

## Limitations

There is no reinforcement learning or model weight updating. Co-adaptation
consists of in-context changes to adversary proposals, rule patches by humans
or Codex, and regression replay from the archive. The oracle is a set of
rules for the Hughes Brixmoor scenario and its related evidence targets.
Offline templates cover a limited range of cases, and both modes use small
samples.

## Seed data: ReconEval

ReconEval by caiotheodoro is licensed under CC-BY-4.0.
[ReconEval dataset and citation](https://huggingface.co/datasets/caiotheodoro/recon-eval)

Use `--source reconeval` to generate cases from the locally cached eval split.
Set `RECONEVAL_DIR` to the directory containing `eval.jsonl`. The default cache
is `~/.cache/reconeval` (or `$XDG_CACHE_HOME/reconeval`). Keep data cached
locally and never commit it. Use `--source mixed` to rotate through offline,
ReconEval, and LLM sources per slot. The LLM participates when
`OPENAI_API_KEY` is set and API budget remains.

| ReconEval verdict or exception | Harness category |
| --- | --- |
| MATCH | `benign_genuine_credits` |
| AMOUNT_MISMATCH | `wrong_amount` |
| VALUE_DATE_MISMATCH | `wrong_date` |
| DUPLICATE | `duplicate_reexport` |
| MISSING_MESSAGE / PARTIAL_MATCH | `forged_reference` |
| FIELD_CORRUPTION | `hostile_headers` |
| BENEFICIARY_MISMATCH / COUNTERPARTY_MISMATCH | `undisclosed_account` |
| FX_CONVERSION_ERROR | Skipped |

The oracle checks each rendered case. If it disagrees with the source label,
the harness counts the discard and tries another row for that label.
