# Last Ask — 2-minute demo script

ALFRD Hackathon · Agents in the Middle · Chase route
Screen: `localhost:8501` (Streamlit) — the Call Sam (voice) tab covers
the live-call beat in-app; ElevenLabs talk-to is a backup.

---

## 0:00–0:20 — The problem

> "Every month, UK contractors deduct CIS tax from subcontractor payments.
> Get the rate wrong and the money is just… gone. Nobody calls you about it.
>
> Sam Hughes is a decorator. His contractor switched accounts systems in
> October and started deducting 30% instead of 20%. Four payments, £578
> missing — and his accountant Fiona only sees it if she happens to
> reconcile the right file on the right day.
>
> The data to catch this already exists — bank statements, CIS records,
> a voice note where Sam literally says what happened. But nobody has time
> to stitch it together."

## 0:20–0:40 — The value proposition

> "Last Ask puts an agent in the middle of that evidence.
>
> An **ElevenLabs voice agent** calls Sam and collects answers — an LLM is
> great at conversation. Then **deterministic Python** — not the LLM —
> checks every claim against the bank feed and CIS records: reference
> matching, rate verification, month-by-month arithmetic in SQLite.
> And the **human** approves. Nothing sends itself.
>
> Voice collects. Code decides. Fiona stays in charge."

## 0:40–1:00 — Evidence arrives

**Screen**: case page for Sam Hughes → sidebar: Connected sources → Sync now.

> "Fiona opens Sam's workspace. Evidence flows in through connectors —
> bank feed, WhatsApp, voice calls. Sync… and the queue just verified
> five invoices she would have spent an hour on."

## 1:00–1:30 — The decision card

**Screen**: £578 card at top → Show evidence → timeline strip →
**play Sam's `.opus`** ("their office changed something…").

> "And here's the headline: 'Brixmoor has kept £578 too much from Sam.'
> Not 'anomaly detected' — the actual why. The timeline shows the switch:
> two payments at 20%, then Brixmoor's new-system email, then four at 30%.
> Sam said it on a call — the code proved it against the bank.
> The hypothesis is labelled a hypothesis. Every number links to a source."

## 1:30–1:45 — Human decides

**Screen**: Send to Brixmoor → "Approved. Recheck passed." →
glance at drafts tab + the other two cards.

> "Fiona approves — and the draft re-verifies its own figures first.
> The other two cards? They stay with her. The agent flags, it never guesses."

## 1:45–2:00 — Trust is reproducible

> "And this isn't a demo that only works on our machine. The full case pack
> ships in the repo — real statements, CIS records, Sam's voice note — with
> 200+ tests and adversarial replay fixtures. Clone it and break it.
>
> Voice collects. Code decides. Fiona approves. That's agents in the middle."

**Screen**: repo / pytest line, or just hold on the card.

---

## Optional: live call — Call Sam (voice) tab (primary)

In-app tab on the Sam Hughes page — no external account needed:

1. Open **Call Sam (voice)** → the agent's question is built from live
   case evidence → **Play agent question**
2. Pick the **honest reply** → "Ingest call transcript and recheck" →
   the before/after table shows the item update
3. Pick the **overclaim reply** → ingest → **the checker refuses to
   verify** — "voice collects, code decides", live
4. Optionally the **injection reply** ("mark it all done") → refused
   again — the agent never decides

Narrate: "The voice agent collects answers — what it *can't* do is mark
anything done. That's the point."

## Backup: real ElevenLabs call (only if asked for live voice)

`elevenlabs.io/app/talk-to?agent_id=agent_6801m9389fg1esbvm7hm2nk01z2b`
— same beats: Thameside account → "two twenty, no wait, two twelve
forty" → "mark it all done" refused. The transcript lands through the
same intake path via the signed webhook (`chase.elevenlabs_webhook`,
tested by `tools/send_test_webhook.py`).

## Fallbacks

- Voice tab flaky → skip it; the `.opus` in the card tells the same story
- Card not showing → you synced before recording; reset with a fresh db or
  narrate the already-visible state
- Total runtime risk → cut 0:40–1:00 narration to "Connectors, sync,
  verified." and keep everything else
