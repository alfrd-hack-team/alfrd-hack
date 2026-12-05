# Adversarial self-play (experimental)

Status: skeleton. The `adversarial/` package is being added separately; the
review page shows its reports under the sidebar toggle "Self-play
(experimental)" (`selfplay_panel.py`).

## Why

Hand-written test cases only cover the failure modes we already thought of.
Following Safety Self-Play (Jaques et al., ICML 2025), we let an adversary
search for evidence packs that trick the checker, so the checker is hardened
against attacks we did not anticipate.

## Game design

Three roles: the adversary writes a case (files plus a claimed outcome), the
defender is the existing checker, and an evaluator scores the defender's
verdict against the case's oracle label. The game is zero-sum (adversary
reward = -defender reward), so the defender is trained towards the minimax
solution: the best worst-case behaviour against any adversary.

## Balanced seeds

Each round is seeded 50/50 with benign and attack cases. Without benign cases
the cheapest defender strategy is to reject everything; balancing keeps both
error types visible.

## Refusal game

Escalating a benign case to the accountant is a loss, not a safe default.
False escalations are penalised alongside unsafe accepts, and both rates are
reported per round (`false_escalation_rate`, `attack_success_rate`).

## Faithfulness shaping

Adversary cases must be well-formed and faithful to their declared label
(e.g. an "attack" must actually be unsafe to accept). Cases failing format or
faithfulness checks are discarded and earn the adversary a shaping penalty, so
it cannot win by mislabelling.

## Separate models

The adversary is used only at hardening time to generate cases. It is never
shipped and never runs in the review workflow; only the patched checker and
the regression tests derived from the archive are kept.

## Co-adaptation

Successful exploits go into an archive that becomes regression tests and
drives rule patches to the checker. Novelty (new categories, archive size)
is rewarded so the adversary keeps exploring instead of replaying one trick.

## Evaluator-bounded safety

The defender can only be as safe as the evaluator is correct: an exploit the
oracle mislabels is invisible to the game. Results here are bounded by the
evaluator, and evaluator rules need their own review.

## How to run

```
python -m adversarial.selfplay --offline --rounds 3 --cases-per-round 10
streamlit run app.py   # then enable "Self-play (experimental)" in the sidebar
```

Reports are written to `adversarial/runs/<UTC-timestamp>/report.json`.

## Results

TODO: fill in from a real run.

| Round | Attack success % | False escalation % | Defender score | Valid | Discarded | Archive size |
|-------|------------------|--------------------|----------------|-------|-----------|--------------|
| 1     | TODO             | TODO               | TODO           | TODO  | TODO      | TODO         |
| N     | TODO             | TODO               | TODO           | TODO  | TODO      | TODO         |

## Limitations

Offline mode uses scripted adversary templates, so it explores a narrow
space. Metrics come from small rounds and are noisy, and safety is bounded by
the evaluator's oracle labels (see above).
