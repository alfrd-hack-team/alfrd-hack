"""Accountant review workspace. Reads the same SQLite db the worker writes.

Run: .venv/bin/streamlit run app.py -- --db chase.db
Uploads via Add evidence are ingested and rechecked directly - no worker
needed. Optionally keep the worker running to also watch intake/ drops.
"""
from __future__ import annotations

import hmac
import json
import os
import sqlite3
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from chase import checker, db, drafts, voicecall, worker  # noqa: E402

DB_PATH = ROOT / "chase.db"
PACK_PATH = ROOT / "keane-keith-pack-full"
INTAKE_PATH = ROOT / "intake"
for i, a in enumerate(sys.argv):
    if a == "--db" and i + 1 < len(sys.argv):
        DB_PATH = Path(sys.argv[i + 1])
    if a == "--pack" and i + 1 < len(sys.argv):
        PACK_PATH = Path(sys.argv[i + 1])
    if a == "--intake" and i + 1 < len(sys.argv):
        INTAKE_PATH = Path(sys.argv[i + 1])


def approve_draft(reviewed: dict) -> None:
    approval_conn = db.connect(DB_PATH)
    try:
        st.session_state["approval_result"] = drafts.approve(
            approval_conn, reviewed, pack=PACK_PATH, intake=INTAKE_PATH)
    finally:
        approval_conn.close()


def deliver_demo_file(path: Path) -> None:
    delivery_conn = db.connect(DB_PATH)
    try:
        st.session_state["delivery_result"] = (
            path.name, worker.import_upload(delivery_conn, PACK_PATH,
                                            INTAKE_PATH, path.name,
                                            path.read_bytes()))
    except (OSError, ValueError) as exc:
        st.session_state["delivery_result"] = (path.name, f"error: {exc}")
    finally:
        delivery_conn.close()


def payment_claim(conn) -> dict | None:
    """Derived claim model: the latest supported reply vs the records."""
    item = db.get_item(conn, checker.ITEM_UNPAID)
    if not item:
        return None
    detail = json.loads(item["detail_json"])
    rows = detail.get("invoices", [])
    if not rows:
        return None
    matched = [row for row in rows if row.get("status") == "verified"]

    replies = sorted(db.evidence_where(conn, kind="transcript",
                                       client=checker.CLIENT),
                     key=lambda e: (e["ingested_at"], e["id"]), reverse=True)
    excerpts, excerpt_source, excerpt_at = [], "", ""
    for e in replies:
        claims = json.loads(e["data_json"]).get("claims", [])
        found = [c["text"] for c in claims
                 if isinstance(c.get("text"), str)
                 and {"brixmoor", "account"}.intersection(
                     c.get("subjects", []))]
        if found:
            excerpts = found[:2]
            excerpt_source = Path(e["source_file"]).name
            excerpt_at = e["ingested_at"]
            break

    ask = db.get_draft(conn, f"{checker.ITEM_UNPAID}:ask-account")
    followup = db.get_draft(conn, f"{checker.ITEM_UNPAID}:followup")
    anomaly = db.get_item(conn, checker.ITEM_RATE)
    inv_ids = json.loads(item["evidence_ids"])
    cis_src = next(
        (e["source_file"] for eid in inv_ids
         if (e := db.evidence_by_id(conn, eid))
         and "/cis/" in e["source_file"]
         and "brixmoor" in Path(e["source_file"]).name.lower()),
        None)
    if matched and len(matched) < len(rows):
        headline = "Get the missing statement lines"
    elif anomaly and anomaly["status"] == "for_fiona":
        headline = "Review the CIS deduction"
    elif len(matched) == len(rows):
        headline = "Payment evidence complete"
    elif excerpts:
        headline = "Wait for the bank statement"
    else:
        headline = "Ask which account received the payment"
    return {"item": item, "detail": detail, "rows": rows,
            "matched": matched, "excerpts": excerpts,
            "excerpt_source": excerpt_source, "excerpt_at": excerpt_at,
            "ask": ask, "followup": followup, "anomaly": anomaly,
            "cis_src": cis_src, "headline": headline}


def demo_controls() -> None:
    """Simulated evidence delivery - same import path as real uploads."""
    st.caption("Synthetic test fixtures and staged pack files. Each runs "
               "the same import and recheck path as uploads and the "
               "intake/ watcher.")
    st.button("Deliver sample overclaim transcript", key="deliver-overclaim",
              on_click=deliver_demo_file,
              args=(ROOT / "tests" / "sam_overclaim"
                    / "transcript_overclaim.txt",))
    st.button("Deliver partial statement", key="deliver-partial",
              on_click=deliver_demo_file,
              args=(ROOT / "tests" / "sam_overclaim"
                    / "Statement_partial.csv",))
    st.button("Deliver full statement", key="deliver-full",
              on_click=deliver_demo_file,
              args=(PACK_PATH / "this-week" / "hughes" / "bank"
                    / "Statement_2026-09-01_2026-11-30.csv",))
    delivery = st.session_state.pop("delivery_result", None)
    if delivery:
        name, kind = delivery
        if kind in ("transcript", "bank_csv"):
            st.success(f"Imported and rechecked: {name}.")
        elif kind == "duplicate":
            st.info(f"Already imported: {name}.")
        else:
            st.warning(f"{name}: no evidence imported ({kind}).")


def show_claim_review(conn) -> None:
    """Claim-first review: what Sam said vs what the records support."""
    claim = payment_claim(conn)
    if claim is None:
        st.info("No payment claim is seeded for this case.")
        return
    item, detail, rows = claim["item"], claim["detail"], claim["rows"]
    matched, excerpts = claim["matched"], claim["excerpts"]
    ask, followup, anomaly = (claim["ask"], claim["followup"],
                              claim["anomaly"])
    reply = bool(excerpts)
    partial = bool(matched) and len(matched) < len(rows)
    label = ("Call transcript"
             if claim["excerpt_source"].startswith("elevenlabs-")
             else "Client transcript")
    inv_ids = json.loads(item["evidence_ids"])

    st.header("Claim review")
    st.markdown("**Brixmoor payments**")
    if len(matched) == len(rows):
        if ask and ask["status"] == "withdrawn":
            st.success(f"Payment chase withdrawn: {len(matched)} payments "
                       "matched.")
        else:
            st.success(f"{len(matched)} payments matched.")
    elif matched:
        st.warning(f"{len(matched)} of {len(rows)} payments matched. No "
                   f"matching bank evidence for {len(rows) - len(matched)} "
                   "invoices; that does not prove they went unpaid.")
    elif reply:
        st.info("Reply received. No payments verified yet; the bank "
                "statement is still needed.")
    else:
        st.info(f"{len(rows)} payments are missing from the main account. "
                "Check the draft before contacting anyone.")

    with st.container(key="decision_brief"):
        st.subheader(claim["headline"])
        if not matched and not reply and detail.get("withdrawn_draft") and ask:
            st.caption("Instead of asking Brixmoor to confirm payment, "
                       "ask Sam which account received it.")
            if claim["cis_src"]:
                st.caption(f"{claim['cis_src']}: contractor reported "
                           "payment; no matching credit was found in the "
                           "main account.")
        next_draft = followup if partial else (
            ask if not matched and not reply else None)
        if next_draft and next_draft["status"] in ("draft", "approved"):
            st.caption(f"Draft to {next_draft['to_whom']}")
            st.write(next_draft["text"])
            st.caption("Approval is recorded locally. No message is sent.")
            if next_draft["status"] == "draft":
                st.button("Approve - figures are re-checked first",
                          key=f"claim-approve-{next_draft['id']}",
                          type="primary", on_click=approve_draft,
                          args=(dict(next_draft),))
            else:
                st.caption("Approved.")

    if anomaly:
        st.caption("Separate finding: the amount received, not whether it arrived.")
        if anomaly["expected_value"] \
                and anomaly["status"] == "for_fiona":
            delta = Decimal(str(anomaly["expected_value"]))
            relation = "below" if delta > 0 else "above"
            st.warning(f"CIS difference: £{abs(delta):,.2f} {relation} "
                       "expected net - see the decision card below.")
        if matched:
            with st.expander("Compare expected and actual payments"):
                inv_sources = {}
                for eid in inv_ids:
                    e = db.evidence_by_id(conn, eid)
                    if e:
                        inv_sources[Path(e["source_file"]).name] = \
                            e["source_file"]
                ordered = sorted(
                    matched, key=lambda r: (r["ref"] != "HB-0425", r["ref"]))
                table = []
                for r in ordered:
                    e = db.evidence_by_id(conn, r["payment_evidence"])
                    source = (f"{e['source_file']} · {e['source_ref']}"
                              if e else r["payment_evidence"])
                    expected = Decimal(r["expected_net"])
                    paid = Decimal(r["paid"])
                    table.append({
                        "Invoice": r["ref"],
                        "Expected net": f"£{expected:,.2f}",
                        "Bank credit": f"£{paid:,.2f}",
                        "Expected minus received":
                            f"£{expected - paid:+,.2f}",
                        "Implied CIS rate":
                            (f"{Decimal(str(r['implied_rate'])):.2%}"
                             if r.get("implied_rate") is not None else "—"),
                        "Invoice source":
                            inv_sources.get(f"{r['ref']}.pdf", "—"),
                        "Bank source": source,
                    })
                st.dataframe(table, width="stretch", hide_index=True)

    with st.expander("Demo controls · simulated evidence"):
        demo_controls()

    st.subheader("What Sam said")
    if excerpts:
        for text in excerpts:
            st.text(text)
        st.caption(f"{label}: {claim['excerpt_source']} · received "
                   f"{claim['excerpt_at']} UTC")
    else:
        st.caption("No relevant reply on file. Review the question before "
                   "contacting Sam.")

    st.subheader("What the records support")
    matched_by_ref = {r["ref"]: r for r in matched}
    table = []
    for r in rows:
        m = matched_by_ref.get(r["ref"])
        if m:
            e = db.evidence_by_id(conn, m["payment_evidence"])
            source = (f"{e['source_file']} · {e['source_ref']}"
                      if e else m["payment_evidence"])
            table.append({"Invoice": r["ref"],
                          "Bank evidence":
                              f"£{Decimal(m['paid']):,.2f} credit",
                          "Source": source})
        else:
            table.append({"Invoice": r["ref"],
                          "Bank evidence": "No matching bank credit",
                          "Source": "—"})
    st.dataframe(table, width="stretch", hide_index=True)
    ref = st.selectbox("Inspect an invoice", [r["ref"] for r in rows],
                       key="claim-invoice")
    chosen = next(r for r in rows if r["ref"] == ref)
    if chosen.get("status") == "verified":
        ev = db.evidence_by_id(conn, chosen["payment_evidence"])
        st.write(f"{chosen['paid_on']} · "
                 f"£{Decimal(chosen['paid']):,.2f} credit")
        if ev:
            st.text(json.loads(ev["data_json"]).get("description", ""))
            st.caption(f"{ev['source_file']} · {ev['source_ref']} · received "
                       f"{ev['ingested_at']} UTC")
    else:
        st.caption("No matching bank credit in the records received. This "
                   "does not establish nonpayment.")

    if detail.get("withdrawn_draft"):
        with st.expander("How the chase changed"):
            w = detail["withdrawn_draft"]
            st.markdown(f"~~{w['text']}~~")
            st.caption(f"Original draft to {w['to']} — superseded.")
            if claim["cis_src"]:
                st.caption(f"{claim['cis_src']}: the contractor reported "
                           "payment. There was no bank confirmation at this "
                           "stage.")
            if ask:
                st.write(ask["text"])
                st.caption("Prepared question now.")
            if followup:
                st.write(followup["text"])
                st.caption("Follow-up prepared after the first statement.")
            if ask and ask["status"] == "withdrawn":
                st.caption("Bank records located the payments; the question "
                           "was withdrawn.")


CIS_RATE = Decimal("0.20")  # Sam’s registered CIS rate


def send_fix_draft(reviewed: dict) -> None:
    try:
        st.session_state["fix_result"] = drafts.approve(
            conn, reviewed, pack=PACK_PATH, intake=INTAKE_PATH)
    except Exception as exc:  # surface it on the card, never crash the page
        st.session_state["fix_result"] = f"error: {exc}"


def show_rate_decision_card(conn, item) -> None:
    """The Why30 'rate card': headline, explanation, evidence, actions."""
    detail = json.loads(item["detail_json"])
    over = Decimal(str(item["expected_value"]))
    timeline = detail.get("timeline", [])
    pays = [t for t in timeline if t.get("kind") == "payment"]
    email_row = next((t for t in timeline if t.get("kind") == "email"), None)
    first_wrong = next(
        (t for t in pays if t.get("rate") and Decimal(t["rate"]) != CIS_RATE),
        None)

    st.markdown(f"### Brixmoor has kept £{over:,.2f} too much from Sam "
                "since October")
    wrong = [t for t in pays
             if t.get("rate") and Decimal(t["rate"]) != CIS_RATE]
    line = (f"{len(wrong)} payments at 30%, not Sam's verified 20%")
    if email_row:
        line += " - right after Brixmoor switched systems"
    st.write(line + ".")
    if detail.get("hypothesis"):
        st.info("Likely cause (hypothesis, please check): "
                + detail["hypothesis"])
    vnum = detail.get("verification") or "his number on file"
    st.write(f"**Fix:** Brixmoor re-verifies Sam with HMRC ({vnum}) and "
             f"refunds £{over:,.2f}.")
    st.caption("CIS: tax a contractor deducts and passes to HMRC. Sam can "
               "reclaim it, sooner if Brixmoor fixes it now.")

    draft = db.get_draft(conn, f"{checker.ITEM_RATE}:brixmoor-fix")
    result = st.session_state.pop("fix_result", None)
    if result == "approved":
        st.success(f"Approved {time.strftime('%H:%M')}. Recheck passed. "
                   "Follow-up reminder set for 19 Dec.")
    elif result:
        st.warning(f"Not sent - {result}.")
    c1, c2, c3 = st.columns(3)
    if draft and draft["status"] == "draft":
        c1.button("Send to Brixmoor", type="primary", key="send-fix",
                  help="We recheck the figures first. Nothing is sent "
                       "until you click.",
                  on_click=send_fix_draft, args=(dict(draft),))
    elif draft:
        c1.caption(f"Fix draft: {draft['status']}.")
    if c2.button("Edit message", key="edit-fix-btn"):
        st.session_state["edit_fix"] = not st.session_state.get("edit_fix")
    if c3.button("Not now", key="defer-fix"):
        db.decide(conn, item["id"], "defer", "Kept for later", "for_fiona")
        conn.commit()
        st.toast("Kept for later")
    if st.session_state.get("edit_fix") and draft:
        new_text = st.text_area("Message to Brixmoor", value=draft["text"],
                                height=220, key="fix_text")
        if st.button("Save draft", key="fix_save"):
            db.upsert_draft(conn, id=draft["id"], item_id=draft["item_id"],
                            to_whom=draft["to_whom"], channel=draft["channel"],
                            text=new_text)
            conn.commit()
            st.session_state["edit_fix"] = False
            st.rerun()

    with st.expander("Show evidence"):
        if timeline:
            dates, amounts, kept, refs = [], [], [], []
            for t in timeline:
                day = date.fromisoformat(t["date"]).strftime("%d %b")
                if t.get("kind") == "email":
                    dates.append(f"**✉️ {day}**")
                    amounts.append("New accounts system")
                    kept.append("—")
                    refs.append("—")
                else:
                    mark = "✅" if t.get("rate") == "0.20" else "❌"
                    paid, short = Decimal(t["paid"]), Decimal(t["short"])
                    dates.append(f"{mark} **{day}**")
                    amounts.append(f"£{paid:,.0f}")
                    kept.append(f"-£{short:,.0f}" if short > 0 else "—")
                    refs.append(t["ref"])
            st.markdown(
                "| " + " | ".join(dates) + " |\n"
                "|" + "---|" * len(dates) + "\n"
                "| " + " | ".join(amounts) + " |\n"
                "| " + " | ".join(kept) + " |\n"
                "| " + " | ".join(refs) + " |")
        running = [r["running_short"] for r in pays
                   if Decimal(r["short"]) > 0]
        if running:
            st.progress(min(float(running[-1]) / 578.0, 1.0))
            st.caption(" → ".join(f"£{Decimal(s):,.0f}" for s in running)
                       + " kept so far")
        left, right = st.columns(2)
        with left:
            eq = detail.get("email_quote")
            if eq:
                st.markdown(f"**Brixmoor, {eq['date'][8:10]} "
                            f"{date.fromisoformat(eq['date']):%b}**")
                st.markdown(f"> {eq['quote']}")
                st.caption(Path(eq["path"]).name)
        with right:
            vq = detail.get("voice_quote")
            if vq:
                st.markdown("**Sam, voice note 2 Dec**")
                st.markdown(f"> {vq['text']}")
                ap = PACK_PATH / vq["audio"] if vq.get("audio") else None
                if ap and ap.exists():
                    st.audio(ap.read_bytes(), format="audio/ogg")
        st.caption("Sources")
        for eid in json.loads(item["evidence_ids"]):
            e = db.evidence_by_id(conn, eid)
            if e is None:
                st.markdown(f"- `{eid}`")
            else:
                st.markdown(f"- {e['kind']} · `{e['source_file']}` "
                            f"{e['source_ref']}")


def show_decisions_for_today(conn) -> None:
    """Spec section B1: one card per for_fiona item, biggest first."""
    todo = [i for i in db.all_items(conn) if i["status"] == "for_fiona"]
    if not todo:
        return
    todo.sort(key=lambda i: i["expected_value"] or 0, reverse=True)
    st.header("Decisions for today")
    st.caption("The agent handled the rest. These need you.")
    for item in todo:
        with st.container(border=True):
            if item["id"] == checker.ITEM_RATE:
                show_rate_decision_card(conn, item)
            else:
                st.markdown(f"### {item['title']}")
                st.write(item["reason"])
                if item["expected_value"]:
                    st.caption(f"Expected value: "
                               f"£{item['expected_value']:,.2f}")
                st.caption("Review it in the queue below.")


CLIENTS = {
    "hughes": ("Sam Hughes", "Hughes Build & Renovate"),
    "larkhall": ("Maya Fernandes", "Larkhall Coffee Roasters"),
    "marram-moth": ("Ellie Marsh", "Marram & Moth"),
    "carter": ("Helen Carter", "Property lettings"),
    "jordan-lee": ("Jordan Lee", "Freelance motion design"),
}

FIONA_EMAIL = "fiona@keane-keith.test"
ATTENTION_STATES = {"open", "challenged", "follow_up", "for_fiona"}


def sign_out() -> None:
    st.session_state.clear()


def select_case() -> None:
    st.session_state["active_case"] = st.session_state["client-switch"]


def open_case(slug: str) -> None:
    st.session_state["active_case"] = slug
    st.session_state["client-switch"] = slug


def client_priority(conn):
    """Sort key + labels ordering clients by who needs attention first."""
    needs = {}
    for i in db.all_items(conn):
        if i["status"] in ATTENTION_STATES:
            needs[i["client"]] = needs.get(i["client"], 0) + 1
    updated = {e["client"] for kind in ("transcript", "bank_csv_meta")
               for e in db.evidence_where(conn, kind=kind)
               if e["client"] in CLIENTS}

    def key(slug):
        n = needs.get(slug, 0)
        return (0 if n > 0 else 1 if slug in updated else 2,
                -n, CLIENTS[slug][0].casefold())

    labels = {}
    for slug, (name, _) in CLIENTS.items():
        n = needs.get(slug, 0)
        if n:
            labels[slug] = (f"{name} · {n} need{'s' if n == 1 else ''} "
                            "attention")
        elif slug in updated:
            labels[slug] = f"{name} · Evidence update"
        else:
            tag = "No open items" if slug == checker.CLIENT else "Profile only"
            labels[slug] = f"{name} · {tag}"
    return key, labels


STATUS_BADGE = {
    "open": "Open", "challenged": "Challenged", "asked": "Asked",
    "follow_up": "Follow-up", "expected": "Expected",
    "claimed_no_evidence": "Claimed, no evidence",
    "for_fiona": "Needs accountant review", "verified": "Verified",
    "withdrawn": "Withdrawn", "closed": "Closed",
}

st.set_page_config(page_title="Last Ask | Review workspace", layout="wide")
st.html(ROOT / "ui" / "workspace.css")

# Single-account sign-in for the local demo - not a production auth system.
if not st.session_state.get("accountant_signed_in"):
    with st.container(key="cover_folio"):
        st.title("Last Ask")
        st.write("A client reply is a lead. The records decide.")
        st.caption("Evidence review for Keane & Keith")
    st.header("Sign in")
    password = os.environ.get("LAST_ASK_PASSWORD")
    if password:
        with st.form("sign_in"):
            email = st.text_input("Work email", key="login_email",
                                  autocomplete="username")
            entered = st.text_input("Password", type="password",
                                    key="login_password",
                                    autocomplete="current-password")
            submitted = st.form_submit_button("Sign in", type="primary")
        if submitted:
            email_ok = email.strip().casefold() == FIONA_EMAIL
            pw_ok = hmac.compare_digest(entered.encode("utf-8"),
                                        password.encode("utf-8"))
            if email_ok and pw_ok:
                st.session_state["accountant_signed_in"] = True
                st.rerun()
            st.error("That email and password do not match.")
    else:
        st.info("Use synthetic data only. Demo sign-in does not ask for a "
                "password.")
        if st.button("Continue as Fiona Keane", key="demo-sign-in",
                     type="primary"):
            st.session_state["accountant_signed_in"] = True
            st.rerun()
    st.stop()

conn = db.connect(DB_PATH)

st.sidebar.markdown("**Last Ask**")
st.sidebar.caption("Logged in as")
st.sidebar.markdown("**Fiona Keane**")
st.sidebar.caption("Accountant · Keane & Keith")

priority_key, client_labels = client_priority(conn)
ordered = sorted(CLIENTS, key=priority_key)
active = st.session_state.get("active_case")
select_kwargs = {}
if "client-switch" not in st.session_state:
    select_kwargs["index"] = (["", *ordered].index(active)
                              if active in CLIENTS else 0)
st.sidebar.selectbox(
    "Switch client", ["", *ordered],
    format_func=lambda slug: client_labels.get(slug, "Claim inbox"),
    key="client-switch", on_change=select_case, **select_kwargs)
st.sidebar.button("Sign out", key="sign-out", on_click=sign_out)
if os.environ.get("LAST_ASK_SELFPLAY") and st.sidebar.toggle(
        "Self-play (experimental)", value=False, key="selfplay-toggle"):
    try:
        import selfplay_panel
        selfplay_panel.render(st, ROOT)
    except Exception as exc:  # experimental panel must never break review
        st.warning(f"Self-play panel unavailable: {exc}")
    st.stop()

case = st.session_state.get("active_case")
if case not in CLIENTS:
    with st.container(key="inbox_masthead"):
        st.title("Last Ask")
        st.write("The claim inbox for Keane & Keith.")
    st.header("Claim inbox")
    c = {r["status"]: r["n"] for r in conn.execute(
        "SELECT status, COUNT(*) n FROM items GROUP BY status")}
    needing = c.get("for_fiona", 0) + c.get("follow_up", 0)
    open_ = c.get("open", 0) + c.get("challenged", 0)
    verified = c.get("verified", 0)
    parts = []
    if needing:
        parts.append(f"{needing} need{'s' if needing == 1 else ''} you")
    if open_:
        parts.append(f"{open_} still open")
    if verified:
        parts.append(f"{verified} verified")
    st.caption(" · ".join(parts) if parts else "Nothing to review yet.")
    claim = payment_claim(conn)
    if claim is None:
        st.info("No claims in the inbox yet. Seed the Hughes case to "
                "review one.")
    else:
        with st.container(key="inbox_claim"):
            st.subheader("Brixmoor payments")
            st.caption("Sam Hughes · Hughes Build & Renovate")
            st.markdown(f"**{len(claim['matched'])} of "
                        f"{len(claim['rows'])} bank payments matched**")
            st.write(claim["headline"])
            st.button("Review claim", key="case-hughes", type="primary",
                      on_click=open_case, args=("hughes",))
    st.stop()

st.button("Back to claim inbox", key="back-to-cases",
          on_click=open_case, args=("",))
name, practice = CLIENTS[case]
st.title(name)
st.caption(f"{practice} · Client case")
if case != checker.CLIENT:
    st.info("This demo includes a client profile for this case. Evidence "
            "intake and review are not enabled for this client.")
    st.stop()

st.caption("Demo mode: messaging is simulated. Uploaded evidence is "
           "processed live.")
outcome = st.container(key="next_action")
st.header("Supporting records")
queue_tab, evidence_tab, drafts_tab, activity_tab, voice_tab = st.tabs(
    ["Review queue", "Evidence", "Follow-up drafts", "Activity",
     "Call Sam (voice)"])

with evidence_tab:
    st.subheader("Manual upload")
    st.caption("Fallback for anything the connectors miss - a reply or "
               "statement dropped here is processed the same way.")
    with st.form("evidence_upload", clear_on_submit=True):
        upload = st.file_uploader(
            "Reply transcript (.txt) or bank statement (.csv)",
            type=["txt", "csv"])
        submit = st.form_submit_button("Import and recheck", type="primary")
    if submit:
        st.session_state.pop("last_import", None)
        if upload is None:
            st.warning("Choose a file first.")
        else:
            try:
                kind = worker.import_upload(conn, PACK_PATH, INTAKE_PATH,
                                            upload.name, upload.getvalue())
            except (OSError, ValueError) as exc:
                st.error(str(exc))
            else:
                st.session_state["last_import"] = (upload.name, kind)
    if "last_import" in st.session_state:
        name, kind = st.session_state["last_import"]
        if kind == "transcript":
            st.success(f"{name}: reply recorded. A reply does not verify "
                       "payments.")
        elif kind == "bank_csv":
            st.success(f"{name}: bank statement imported. The review queue "
                       "was rechecked.")
        elif kind == "duplicate":
            st.info(f"{name}: already imported.")
        else:
            st.warning(f"{name}: no evidence imported ({kind}).")

with voice_tab:
    st.caption("Simulated call - no real phone call placed")
    call_item = voicecall.pick_call_item(conn)
    if call_item is None:
        st.info("There is no item to ask Sam about.")
    else:
        plan = voicecall.build_call_plan(conn, call_item)
        st.subheader(plan["title"])
        for turn in [plan["first_message"], *plan["script"]]:
            st.write(turn)

        speech = json.dumps(" ".join([plan["first_message"], plan["script"][0]]))
        speech = speech.replace("<", r"\u003c")
        components.html(f"""
            <button id="play">Play agent question</button>
            <span id="feedback" role="status"></span>
            <script>
            document.getElementById("play").onclick = () => {{
                const synth = window.speechSynthesis;
                const voices = synth?.getVoices().filter(voice => voice.localService);
                const voice = voices?.find(voice => voice.lang === "en-GB")
                    || voices?.find(voice => voice.lang.startsWith("en"));
                const feedback = document.getElementById("feedback");
                if (!voice) {{
                    feedback.textContent = "No local English voice is available.";
                    return;
                }}
                feedback.textContent = "";
                const utterance = new SpeechSynthesisUtterance({speech});
                utterance.voice = voice;
                synth.cancel();
                synth.speak(utterance);
            }};
            </script>
        """, height=45)

        reply = st.selectbox("Canned reply", list(voicecall.SIMULATED_REPLIES),
                             key="voice-reply")
        transcript = st.text_area("Sam's transcript", voicecall.SIMULATED_REPLIES[reply],
                                  key=f"voice-transcript-{reply}")
        if st.button("Ingest call transcript and recheck", type="primary",
                     disabled=not transcript.strip(), key="voice-ingest"):
            before = voicecall.status_snapshot(conn)
            try:
                kind = voicecall.import_call_transcript(
                    conn, PACK_PATH, INTAKE_PATH, transcript, f"sim-{time.time_ns()}")
            except (OSError, ValueError, sqlite3.Error) as exc:
                st.error(f"Could not import the transcript. {exc}")
            else:
                after = voicecall.status_snapshot(conn)
                changes = voicecall.diff_snapshots(before, after)
                st.caption(f"Intake result: {kind}")
                st.dataframe(changes or [{
                    "Item": call_item["id"],
                    "Before": before[call_item["id"]][0],
                    "After": after[call_item["id"]][0],
                    "Reason before": before[call_item["id"]][1],
                    "Reason after": after[call_item["id"]][1],
                }], hide_index=True)
                if any(change["Before"] != "verified" and change["After"] == "verified"
                       for change in changes):
                    st.success("At least one item became verified after rechecking.")
                else:
                    st.warning("No item became verified after rechecking.")

with outcome:
    result = st.session_state.pop("approval_result", None)
    if result == "approved":
        st.info("Approved locally. No message was sent.")
    elif result == "changed":
        st.info("Draft changed after review. Open the updated draft before "
                "approving.")
    elif result:
        st.info(f"Recheck result: {result}. No message was sent.")
    show_claim_review(conn)
    show_decisions_for_today(conn)

items = sorted(db.all_items(conn),
               key=lambda i: (i["expected_value"] or 0), reverse=True)
last = conn.execute("SELECT MAX(at) AS m FROM events").fetchone()["m"]

badge = lambda s: STATUS_BADGE.get(s, s)
queue = [{
    "Item": i["title"], "Status": badge(i["status"]),
    "Expected": f"£{i['expected_value']:,.2f}" if i["expected_value"] else "—",
    "Why": i["reason"][:140] + ("…" if len(i["reason"]) > 140 else ""),
    "Updated": i["updated_at"],
} for i in items]
with queue_tab:
    st.subheader("Open and completed items")
    if queue:
        st.dataframe(queue, width="stretch", hide_index=True)
    else:
        st.info("No review items yet. Seed the case before importing evidence.")
    st.caption(f"Last activity: {last or '—'} · {len(items)} items")
    choice = st.selectbox("Open an item", [i["id"] for i in items],
                          format_func=lambda i: next(
                              x["title"] for x in items if x["id"] == i))

item = db.get_item(conn, choice)

with evidence_tab:
    st.subheader("Selected item evidence")
    st.caption("Choose an item in Review queue to see its sources here.")
    if item:
        st.markdown(f"**{item['title']}** — {badge(item['status'])}")
        st.write(item["reason"])
        if item["expected_note"]:
            st.info(f"Expected (estimate): {item['expected_note']}")
        detail = json.loads(item["detail_json"])
        if detail.get("invoices"):
            st.markdown("**Invoice check**")
            st.dataframe(detail["invoices"], width="stretch",
                         hide_index=True)
        if detail.get("withdrawn_draft"):
            w = detail["withdrawn_draft"]
            st.markdown(f"~~Draft to {w['to']}: {w['text']}~~  *(withdrawn)*")
        with st.container(key="reference_detail"):
            for eid in json.loads(item["evidence_ids"]):
                e = db.evidence_by_id(conn, eid)
                if e is None:
                    st.markdown(f"- `{eid}`")
                    continue
                data = json.loads(e["data_json"])
                with st.expander(f"{e['kind']} · {e['source_file']} "
                                 f"{e['source_ref']}"):
                    if e["kind"] == "bank_line":
                        st.code(f"{data.get('date')}  {data.get('description')}  "
                                f"£{data.get('amount')}  "
                                f"({data.get('sort_code')} {data.get('account')})")
                    elif e["kind"] == "transcript":
                        st.write(data.get("text", ""))
                        st.json(data.get("claims", []))
                    else:
                        st.json(data)

with queue_tab:
    st.subheader("Review actions")
    if item:
        st.caption("These actions update the selected item. They do not "
                   "contact the client.")
        note = st.text_input("Review note (optional)", key=f"note-{item['id']}")
        c1, c2 = st.columns(2)
        if item["status"] != "closed" and \
                c1.button("Close item", key=f"acc-{item['id']}"):
            db.decide(conn, item["id"], "accept", note, "closed")
            conn.commit()
            st.rerun()
        if item["status"] != "open" and \
                c2.button("Reopen item", key=f"rej-{item['id']}"):
            db.decide(conn, item["id"], "reject", note, "open")
            conn.commit()
            st.rerun()

with drafts_tab:
    for d in db.drafts_for(conn):
        label = {"draft": "Draft", "sent": "Sent",
                 "withdrawn": "Withdrawn", "superseded": "Superseded",
                 "approved": "Approved"}.get(d["status"], d["status"])
        with st.expander(f"{label} · to {d['to_whom']} · {d['id']}"):
            st.write(d["text"])
            if d["status"] == "draft":
                st.button("Approve - re-checks first", key=d["id"],
                          on_click=approve_draft, args=(dict(d),))

with activity_tab:
    for e in db.recent_events(conn, 10):
        actor = "accountant" if e["actor"] == "fiona" else e["actor"]
        st.caption(f"{e['at']} · {actor} · {e['change']}")

st.sidebar.subheader("Connected sources")
for src, detail in [
        ("WhatsApp Business", "Sam Hughes · linked"),
        ("Business bank feed", "Foundry + Thameside · linked"),
        ("Email", "fiona@keane-keith.test · linked"),
        ("Voice calls (ElevenLabs)", "chase calls · linked")]:
    st.sidebar.markdown(f"🟢 **{src}**")
    st.sidebar.caption(detail)

synced = st.session_state.pop("sync_result", None)
if synced:
    st.sidebar.success(synced)

staging = PACK_PATH / "this-week" / "hughes"
candidates = sorted(p for p in staging.rglob("*")
                    if p.is_file()
                    and p.suffix.lower() in {".csv", ".txt"}
                    and p.name != "_chat.txt") if staging.exists() else []
pending = [p for p in candidates if not (INTAKE_PATH / p.name).exists()]
choices = {p.name: p for p in pending}
if pending:
    st.sidebar.caption(f"{len(pending)} item(s) waiting to sync")
    picked = st.sidebar.multiselect("Waiting to sync", list(choices),
                                    default=list(choices))
    if st.sidebar.button("Sync now", disabled=not picked):
        imported = []
        for name in picked:
            try:
                kind = worker.import_upload(conn, PACK_PATH, INTAKE_PATH,
                                            name, choices[name].read_bytes())
                imported.append(f"{name} ({kind})")
            except (OSError, ValueError) as exc:
                st.sidebar.error(f"{name}: {exc}")
        if imported:
            st.session_state["sync_result"] = "Synced " + ", ".join(imported)
            st.rerun()
else:
    st.sidebar.caption("All sources up to date.")

st.sidebar.caption("Uploads run the checker directly; the terminal file "
                   "watcher remains optional for folder drops. Refresh by "
                   "reloading the page or enabling live refresh.")
auto = st.sidebar.toggle("Live refresh (2s)", value=False)
# Pause auto-rerun while the fix draft is being edited, or keystrokes are lost.
if auto and not st.session_state.get("edit_fix"):
    time.sleep(2)
    st.rerun()
