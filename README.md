<p align="center"><img src="assets/brand/last-ask-logo.png" alt="Last Ask · Finality · Clarity" width="520"></p>

# Last Ask

**🥇 1st place, [ALFRD Hackathon](https://alfrdhq.com/events/alfrd-hackathon) (Chase route, Level 2), London, 5 Dec 2026**

Sponsored by Google, ElevenLabs, Cognition, n8n, Solana, and Frank

Community partners: Kickstart, BuilderBase, Superteam UK, and University of Westminster 

Last Ask is an AI chase agent for bookkeepers. It checks what's missing before drafting a question, then checks the client's reply against the records. The demo client is Sam Hughes of Hughes Build & Renovate (`hughes`), a client of Keane & Keith.

- **Check before you ask.** The agent finds gaps in Sam's records — a missing CIS statement, an undisclosed bank account — and only then drafts a follow-up.
- **Check the reply against evidence.** In the demo, Sam says all five invoices were paid. The partial statement supports only one payment, so Last Ask asks for evidence for the other four. The full statement resolves the payment chase but reveals a separate £578 difference against expected net for accountant review.
- **A person signs off.** Anything uncertain goes to Fiona Keane. Drafts stay in the app until she approves them; nothing is sent to a real inbox.
- **Hardened with self-play.** An LLM red team writes deceptive client replies, the real checker defends, and a ground-truth oracle scores every round as a zero-sum game. Wrongly flagging an honest client counts as a loss.

On offline self-play, attack success dropped from 80% to 0%, and false escalations from 20% to 0%. On ReconEval, a synthetic reconciliation benchmark used as an extra seed source, both rates were 0%. Exploits the red team finds are kept as regression tests.

Built for the [ALFRD Hackathon](https://alfrd-hack.vercel.app/) [Chase track](https://alfrd-hack.vercel.app/handbook/tracks). This is a showcase entry.

## Demo

[![Watch the Last Ask demo](assets/demo/last-ask-demo-poster.jpg)](https://www.loom.com/share/1b9fc878ff2c4f9eada4b272b03255de)

▶️ Watch on [Loom](https://www.loom.com/share/1b9fc878ff2c4f9eada4b272b03255de) · or [play the MP4 on GitHub](assets/demo/last-ask-demo.mp4) (GitHub's file viewer plays repo mp4s).

| | |
|---|---|
| Demo video | [AI Assistant Prevents Costly Client Chasing](https://www.loom.com/share/1b9fc878ff2c4f9eada4b272b03255de) (Loom) |
| Setup and walkthrough | [RUNBOOK.md](RUNBOOK.md) |

### Try it locally

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m chase.worker --pack keane-keith-pack-full --db chase.db --once
.venv/bin/streamlit run app.py -- --pack keane-keith-pack-full --intake intake
```

The review workspace opens at [http://localhost:8501](http://localhost:8501). Sign-in is a single local demo account (Fiona Keane) — it is not real authentication. If `LAST_ASK_PASSWORD` is set, the app asks for Fiona's email (`fiona@keane-keith.test`) and that password; otherwise it offers one-click sign-in. Never use that mode with real client data.

Demo path: sign in as Fiona, open Sam Hughes, click **Sync now** in the sidebar, then use the review queue. On the **Call Sam (voice)** tab you can play a simulated call, pick a reply, and ingest the transcript through the same path as a real message.

For a clean rehearsal, `./reset_demo.sh` rebuilds the database and leaves files waiting for **Sync now**. The script expects a virtualenv at `person1_rules/.venv`. You can also seed a throwaway database with `--db rehearsal.db --intake rehearsal-intake --once`, then pass those same paths to Streamlit.

The app runs without API keys. Optional ElevenLabs and Anthropic keys are listed in [`.env.example`](.env.example); keep secrets out of the repo. A signed post-call webhook receiver is documented in the [runbook](RUNBOOK.md). To view saved self-play reports in the sidebar, set `LAST_ASK_SELFPLAY`.

Tests: `.venv/bin/python -m pytest -q tests person1_rules/tests` — 209 passed, 1 expected failure.

## Team

| | Owned |
|---|---|
| **Shanel Fernandez** ([@shanell11](https://github.com/shanell11)) | Frontend and UI setup |
| **Pushkar Ambastha** ([@Pushkar1853](https://github.com/Pushkar1853)) | Backend and adversarial layer: self-play harness (`adversarial/`: adversary, defender, oracle, evaluator, zero-sum scoring with an over-refusal penalty, faithfulness shaping, exploit archive), ReconEval seed source, checker hardening, self-play report panel, Call Sam (voice) tab |
| **Isabella DeClue** ([@ideclue](https://github.com/ideclue)) | Backend and review workspace: evidence intake, draft recheck-before-approve, demo sign-in and client navigation, signed ElevenLabs post-call webhook, accountant-facing case workspace |
| **Artem Goriunov** ([@Goruarty](https://github.com/Goruarty)) | Finance logic and setup, rate-card and CIS decision UI, connector sync, demo reset script, unit and end-to-end tests |

No pre-existing team code is documented. We reused the event-provided Keane & Keith synthetic data pack and its Python starter.

Third-party data:

- **Keane & Keith synthetic data, Alfrd** (CC BY 4.0) — client files, formats and calendar rules. Please credit "Keane & Keith synthetic data, Alfrd". See [keane-keith-pack-full/LICENSE](keane-keith-pack-full/LICENSE).
- The pack's MIT-licensed Python starter in [`keane-keith-pack-full/starter/`](keane-keith-pack-full/starter/).
- **ReconEval** by caiotheodoro (CC-BY-4.0), used as a self-play seed source. [Dataset and citation](https://huggingface.co/datasets/caiotheodoro/recon-eval). Data is cached locally and is not committed.

---

## Architecture

The worker seeds a queue from the read-only data pack, watches `intake/` for new evidence, and runs the checker. Fiona's Streamlit workspace reads the same SQLite database. Simulated (and, optionally, webhook) call transcripts use that same intake path. Self-play drives the real checker against a temporary database and scores each round with a ground-truth oracle.

```
keane-keith-pack-full (read-only)
        │
        ▼
chase.worker ──seeds──▶ SQLite chase.db ◀── Streamlit app.py  (localhost:8501)
        ▲                    ▲
        │                    │
   intake/  ◀── Call Sam (voice) tab / optional ElevenLabs webhook
```

| Path | Contents |
|---|---|
| `app.py` | Fiona's review workspace: client list, queue, evidence, drafts, activity, Call Sam (voice) tab |
| `ui/workspace.css` | Review workspace styles |
| `chase/` | SQLite store, intake worker, bank/CIS readers, claim extraction, cross-checker, draft recheck-before-send, simulated voice call, optional ElevenLabs webhook |
| `person1_rules/` | Gap-finding, expected values and challenge rules that seed the queue |
| `adversarial/` | Self-play harness: adversary (offline, LLM, ReconEval, mixed), defender, oracle, evaluator |
| `selfplay_panel.py` | Sidebar panel for saved self-play reports (shown when `LAST_ASK_SELFPLAY` is set) |
| `tests/` | Pytest suite, including `tests/sam_overclaim/` and replay fixtures in `tests/adversarial/fixtures/` |
| `keane-keith-pack-full/` | Event-provided synthetic data pack (read-only) |
| `intake/` | New evidence lands here (not client source files) |
| `reset_demo.sh` | Reset to a fresh database with files waiting for Sync now |
| `RUNBOOK.md` | Setup, demo order, access boundaries and webhook notes |
| `ADVERSARIAL.md` | Self-play design, measured results and how to run it |
| `DEMO_SCRIPT.md` | Two-minute demo script |
| `.env.example` | Optional keys; the app runs without them |

Offline self-play:

```bash
.venv/bin/python -m adversarial.selfplay --offline --seed 0 --rounds 3 --cases-per-round 10
```

Use `--source reconeval` or `--source mixed` when a local ReconEval cache is available (`RECONEVAL_DIR`, or `~/.cache/reconeval`). Set `OPENAI_API_KEY` and omit `--offline` for the LLM adversary. Reports are written under `adversarial/runs/`.

## Status

| Area | State |
|---|---|
| Review workspace, seed, sync and checker | Working, tested (209 passed, 1 expected failure) |
| Adversarial self-play | Working offline and with an optional LLM; sidebar panel is behind `LAST_ASK_SELFPLAY` |
| ReconEval seed source | Working from a local cache; the dataset is not in the repo |
| Call Sam (voice) tab | Simulated call with canned or pasted replies, ingested through the real intake path |
| Live ElevenLabs outbound call | Not wired (placeholder keys in `.env.example` are reserved for a later version) |
| ElevenLabs post-call webhook | Optional signed receiver; real provider delivery has not been verified here |
| Known open exploit | A transcript that claims a higher total than the partial payments in the CSV is still accepted; archived as an open (`xfail`) fixture |
