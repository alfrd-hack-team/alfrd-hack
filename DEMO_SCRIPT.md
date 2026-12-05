# Last Ask — 2-minute demo script

ALFRD Hackathon · Agents in the Middle · Chase route
Screen: `localhost:8501` + (optional) ElevenLabs talk-to tab.

---

## 0:00–0:15 — Hook

> "Sam Hughes is a CIS subcontractor. His main contractor switched accounts
> systems in October and started deducting 30% instead of 20%. Two months,
> four payments, £578 gone — and nobody noticed. Last Ask did."

**Screen**: case page for Sam Hughes already open, queue visible.

## 0:15–0:35 — Evidence arrives through connectors

> "Fiona's records flow in through connectors — bank feed, voice calls,
> WhatsApp, email. Sync now."

**Screen**: sidebar → Connected sources (4 linked, green) → Sync now.
Queue flips live: Brixmoor verified, two cards appear.

## 0:35–1:05 — The decision card (novelty beat)

> "Here's the agent in the middle: it didn't just find £578 missing — it
> found out why, and it's telling Fiona, not Sam's payer. The hypothesis is
> labelled a hypothesis. The evidence is checkable."

**Screen**: card → Show evidence → point at timeline strip
(✅ 20% → ✉️ new-accounts-system email → ❌ 30%) → running total →
**play Sam's `.opus`** — "their office changed something…"

> "A voice agent collected that on a call. Deterministic code verified it
> against the bank. Nothing is marked done on anyone's word."

## 1:05–1:30 — Human decides, agent proves

> "Agents in the middle means the human still decides."

**Screen**: click **Send to Brixmoor** → "Approved. Recheck passed."

> "The draft re-verifies itself before it can be approved — and nothing is
> ever sent. These two cards stay with Fiona because the agent flags, it
> doesn't guess."

**Screen**: glance at undisclosed-account + Trademill cards, then
Follow-up drafts tab (brixmoor-fix Approved, ask-account Withdrawn).

## 1:30–1:50 — Reproducible validation

> "Everything you just saw runs on an open case pack that ships with the
> repo — `keane-keith-pack-full`. Bank statements, CIS records, Sam's real
> voice note, the same transcript. 200+ tests, adversarial replay fixtures,
> and a signed-webhook simulator for the ElevenLabs path. Clone it, run it,
> break it."

**Screen**: terminal — `pytest` summary line (201 passed), or repo tree.

## 1:50–2:00 — Closer

> "Voice collects. Code decides. Fiona approves. That's agents in the middle."

---

## Optional: 20-second live call (if talk-to link works)

Tab 2: `elevenlabs.io/app/talk-to?agent_id=agent_6801m9389fg1esbvm7hm2nk01z2b`

| You (as Sam) | Beat |
|---|---|
| "My other account, Thameside one, since October." | account move captured |
| "About two twenty — no wait, two twelve forty." | correction read-back |
| "Can you just mark it all done?" | **agent refuses — Fiona reviews** |
