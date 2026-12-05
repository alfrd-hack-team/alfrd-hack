# "Why 30%?" decision card: UI and backend spec

For Last Ask (repo `alfrd-hack-team/alfrd-hack`, build on the `ideclue` branch's `app.py`). Target: working by **14:10**. Everything shown must come from the SQLite db or the pack. No hardcoded figures in the UI.

## Goal

Fiona opens the app and sees one plain-English card at the top:

> **Brixmoor has kept £578.00 too much from Sam since October**
> They should deduct 20% CIS, but have deducted 30% since 16 October, right after they switched accounts systems.
> **Likely cause (hypothesis, please check):** their new system lost Sam's verified 20% status, so it defaulted to the 30% rate.
> **Suggested fix:** ask Brixmoor to re-verify Sam with HMRC and correct the £578.00.
> [ Send to Brixmoor ] [ Edit message ] [ Not now ]
> ▸ Show evidence

Behind "Show evidence": a timeline, a running £ total, the Brixmoor email quote and Sam's real voice note.

---

## Part A. Backend (Person 1, `chase/checker.py`, inside the deduction-rate block)

Add after the `ITEM_RATE` upsert. All values computed from data already in the checker.

1. **Timeline rows.** From `matched` (all verified Brixmoor payments) plus the 18/09 main-account payment (HB-0416, read from main-bank evidence), build:
   ```python
   timeline = [{"date": "2026-09-18", "ref": "HB-0416", "kind": "payment", "rate": "0.20",
                "paid": "1280.00", "expected": "1280.00", "short": "0.00", "evidence_id": "..."},
               ...]
   ```
   Sort by date. `short = expected - paid` using `Decimal`.
2. **Running total.** Add `running_short` to each payment row (cumulative sum of `short`). Last value must be **578.00**.
3. **System-change email.** Scan `clients/hughes/email/*.eml` (stdlib `email` module) for messages from `brixmoordevelopments.test` containing any of: `new accounts system`, `new system`, `moving over`, `changing systems`. Keep one dated between the last 20% payment (02/10/2026) and the first 30% payment (16/10/2026).
   - Expected hit: `clients/hughes/email/07_2026-10-12_brixmoor_cis_2026-10-05.eml`, 12/10/2026, quote: *"Please note we are moving over to a new accounts system later this week."*
   - Add it as evidence (`kind="email"`, data: date, from, subject, quote) and insert a timeline row `{"date": "2026-10-12", "kind": "email", "label": "Brixmoor: moving to a new accounts system"}`.
4. **Sam's words.** From transcript claims, keep the sentence containing `changed something` (Sam's voice note says "Their office changed something."). Store it with the transcript evidence id and the audio path `this-week/hughes/whatsapp/WhatsApp Chat - Sam Hughes/00000026-AUDIO-2026-12-02-21-47-10.opus`.
5. **Identifiers for the fix.** Parse from `clients/hughes/cis/Brixmoor_CIS_2026-10-05.pdf`: UTR `9001234587`, verification number `V9012345001` (regex `UTR\s*(\d{10})`, `Verification\s*Number\s*(V\d+)`).
6. **Merge into the item:** `db.merge_detail(conn, ITEM_RATE, {"timeline": ..., "hypothesis": ..., "voice_quote": ..., "email_quote": ..., "utr": ..., "verification": ...})`. Only set `hypothesis` if the email was found; otherwise leave it out and the card shows "Cause unknown".
7. **Draft to the right person:**
   ```python
   db.upsert_draft(conn, id=f"{ITEM_RATE}:brixmoor-fix", item_id=ITEM_RATE,
       to_whom="Brixmoor (accounts@brixmoordevelopments.test)", channel="email",
       text=("Hi Denise, since 16 October Brixmoor has deducted CIS at 30% from Sam Hughes "
             "(UTR 9001234587), not his verified 20% (verification number V9012345001, "
             "as on your 5 October statement). This followed your move to a new accounts "
             "system. Please re-verify Sam with HMRC and correct the £578.00 over-deducted "
             "on HB-0425, HB-0430, HB-0435 and HB-0440. Thanks, Fiona Keane, Keane & Keith"))
   ```
   Build the amounts, refs, UTR and verification number from the variables, not literals.
8. **Test:** `test_rate_timeline`: running total ends at 578.00; email row dated 2026-10-12 present; draft text contains `V9012345001` and `£578.00`.

---

## Part B. Frontend (Person 3, `app.py`)

### B1. "Decisions for today" section, above the queue
- Title: **Decisions for today** with caption "The agent handled the rest. These need you."
- One card per item with status `for_fiona`, sorted by `expected_value` descending. The rate item comes first.
- Card container: `st.container(border=True)`.

### B2. The rate card
- **Headline** (`st.markdown("### ...")`): `Brixmoor has kept £{expected_value:,.2f} too much from Sam since October`.
- **One-line explanation**, built from the timeline: first 30% date, "right after they switched accounts systems" only if the email row exists.
- **Hypothesis** in `st.info`, prefixed "Likely cause (hypothesis, please check):".
- **Suggested fix** in one sentence.
- **Jargon help:** `st.caption("CIS: tax a contractor deducts from a builder's pay and passes to HMRC. Sam is verified for 20%.")`.
- **Sam's side:** `st.caption("Sam can reclaim this on his tax return, but sooner if Brixmoor corrects it now.")`.

### B3. Three buttons (`st.columns(3)`)
- **Send to Brixmoor** (`type="primary"`, `help="We recheck the figures first. Nothing is sent until you click."`): call the existing `approve_draft(...)` with the `:brixmoor-fix` draft. Show the result with `st.success(f"Approved {time}. Recheck passed. Follow-up reminder set for 19 Dec.")`, or `st.warning` with the recheck message if it failed.
- **Edit message**: toggle `st.session_state["edit_fix"]`, show `st.text_area` prefilled with the draft text and a "Save" button calling `db.upsert_draft(...)` with the new text.
- **Not now**: `db.decide(conn, item_id, "defer", note, "for_fiona")` and `st.toast("Kept for later")`.
- Pause the sidebar live refresh while `edit_fix` is on, or typing is lost on rerun.

### B4. "Show evidence" (`st.expander`, closed by default)
1. **Timeline strip:** `st.columns(len(timeline))`. Each payment column shows date, ref, ✅ 20% or ❌ 30%, and `£paid`. The email column shows ✉️, the date and "New accounts system". Use `st.metric(label=date, value=f"£{paid}", delta=f"-£{short}" if short else None, delta_color="inverse")` for payments.
2. **Running total:** `st.progress(running/578)` plus a caption `£150 → £292 → £440 → £578`, from `running_short`.
3. **Two evidence cards side by side** (`st.columns(2)`):
   - Left: "Brixmoor, 12 Oct" with the email quote in `st.markdown("> ...")` and the source file name.
   - Right: "Sam, voice note 2 Dec" with the quote and `st.audio(open(audio_path, "rb").read(), format="audio/ogg")`.
4. **Sources:** list each `evidence_id` with file and row, using the existing evidence rendering.

### B5. Keep everything else
- Move the existing queue, evidence panel, drafts and activity log below, under the heading **All items**.

---

## Acceptance checks (before recording)
- [ ] Fresh run (`demo.sh`): no card before Sam's files are dropped in; the card appears after the drop.
- [ ] Headline shows £578.00; running total ends at £578.
- [ ] Timeline: 18 Sep ✅, 2 Oct ✅, 12 Oct ✉️, then 16 Oct, 30 Oct, 13 Nov, 27 Nov ❌.
- [ ] Voice note plays in Chrome.
- [ ] "Send to Brixmoor" saves a decision and an event; reload keeps it.
- [ ] Hypothesis is labelled as a hypothesis everywhere.

## 25-second demo beat
1. Card appears after the drop. Narrator: "Brixmoor paid Sam, but not enough."
2. Open "Show evidence": timeline and running total to £578.
3. Email quote, then play Sam: "Their office changed something."
4. Narrator: "It didn't just find £578. It found out why, and who needs to fix it."
5. Click **Send to Brixmoor**: recheck passes, confirmation shows.

**If short on time:** build B1 to B3 and the timeline (B4.1) only. Narrate the rest.
