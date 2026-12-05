"""Accountant review workspace. Reads the same SQLite db the worker writes.

Run: .venv/bin/streamlit run app.py -- --db chase.db
Uploads via Add evidence are ingested and rechecked directly - no worker
needed. Optionally keep the worker running to also watch intake/ drops.
"""
from __future__ import annotations

import json
import sys
import time
from decimal import Decimal
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from chase import checker, db, drafts, worker  # noqa: E402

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


def show_payment_outcome(conn) -> None:
    """Summarise the Brixmoor payment chase outcome from current evidence."""
    item = db.get_item(conn, checker.ITEM_UNPAID)
    if not item:
        return
    rows = json.loads(item["detail_json"]).get("invoices", [])
    if not rows:
        return
    matched = [row for row in rows if row.get("status") == "verified"]
    reply = bool(db.evidence_where(conn, kind="transcript",
                                   client=checker.CLIENT))
    st.subheader("Payment chase | Brixmoor")
    ask = db.get_draft(conn, f"{checker.ITEM_UNPAID}:ask-account")
    if len(matched) == len(rows):
        if ask and ask["status"] == "withdrawn":
            st.success(f"Payment chase withdrawn: {len(matched)} payments "
                       "matched.")
        else:
            st.success(f"{len(matched)} payments matched.")
    elif matched:
        st.warning(f"{len(matched)} of {len(rows)} payments matched. The other "
                   f"{len(rows) - len(matched)} still need evidence.")
    elif reply:
        st.info("Reply received. No payments verified yet; the bank statement "
                "is still needed.")
    else:
        st.info(f"{len(rows)} payments are missing from the main account. "
                "Check the draft before contacting anyone.")
    anomaly = db.get_item(conn, checker.ITEM_RATE)
    if anomaly and anomaly["expected_value"]:
        delta = Decimal(str(anomaly["expected_value"]))
        relation = "below" if delta > 0 else "above"
        st.warning(f"CIS difference: £{abs(delta):,.2f} {relation} expected "
                   "net. Check the deduction rate before closing.")
    if matched:
        with st.expander("Compare expected and actual payments"):
            table = []
            for r in matched:
                e = db.evidence_by_id(conn, r["payment_evidence"])
                source = (f"{e['source_file']} · {e['source_ref']}"
                          if e else r["payment_evidence"])
                expected = Decimal(r["expected_net"])
                paid = Decimal(r["paid"])
                table.append({
                    "Invoice": r["ref"],
                    "Expected net": f"£{expected:,.2f}",
                    "Bank credit": f"£{paid:,.2f}",
                    "Amount below expected": f"£{expected - paid:,.2f}",
                    "Bank source": source,
                })
            st.dataframe(table, use_container_width=True, hide_index=True)

STATUS_BADGE = {
    "open": "🔴 open", "challenged": "🟠 challenged", "asked": "🟡 asked",
    "follow_up": "🟡 follow-up", "expected": "⚪ expected",
    "claimed_no_evidence": "🟠 claimed, no evidence",
    "for_fiona": "🟣 Needs accountant review", "verified": "🟢 verified",
    "withdrawn": "⚫ withdrawn", "closed": "🟢 closed",
}

st.set_page_config(page_title="Last Ask | Review workspace", layout="wide")
if st.sidebar.toggle("Self-play (experimental)", value=False):
    try:
        import selfplay_panel
        selfplay_panel.render(st, ROOT)
    except Exception as exc:
        st.warning(f"Self-play panel unavailable: {exc}")
    st.stop()

conn = db.connect(DB_PATH)

st.title("Last Ask")
st.caption("Accountant workspace | Review evidence and follow up on unresolved "
           "items.")
st.caption("Demo client: Sam Hughes · Keane & Keith data pack")

st.caption("Demo mode: messaging is simulated. Uploaded evidence is "
           "processed live.")
st.subheader("Add evidence")
with st.form("evidence_upload", clear_on_submit=True):
    upload = st.file_uploader("Reply transcript (.txt) or bank statement (.csv)",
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
        st.success(f"{name}: bank statement imported. The review queue was "
                   "rechecked.")
    elif kind == "duplicate":
        st.info(f"{name}: already imported.")
    else:
        st.warning(f"{name}: no evidence imported ({kind}).")

show_payment_outcome(conn)

items = db.all_items(conn)
last = conn.execute("SELECT MAX(at) AS m FROM events").fetchone()["m"]
st.caption(f"Last activity: {last or '—'} · {len(items)} items")

badge = lambda s: STATUS_BADGE.get(s, s)
queue = [{
    "Item": i["title"], "Status": badge(i["status"]),
    "Expected": f"£{i['expected_value']:,.2f}" if i["expected_value"] else "—",
    "Why": i["reason"][:140] + ("…" if len(i["reason"]) > 140 else ""),
    "Updated": i["updated_at"],
} for i in items]
st.subheader("Review queue")
st.dataframe(queue, use_container_width=True, hide_index=True)

left, right = st.columns([3, 2])

with left:
    st.subheader("Item evidence")
    choice = st.selectbox("Open an item", [i["id"] for i in items],
                          format_func=lambda i: next(
                              x["title"] for x in items if x["id"] == i))
    item = db.get_item(conn, choice)
    if item:
        st.markdown(f"**{item['title']}** — {badge(item['status'])}")
        st.write(item["reason"])
        if item["expected_note"]:
            st.info(f"Expected (estimate): {item['expected_note']}")
        detail = json.loads(item["detail_json"])
        if detail.get("invoices"):
            st.markdown("**Invoice check**")
            st.dataframe(detail["invoices"], use_container_width=True,
                         hide_index=True)
        if detail.get("withdrawn_draft"):
            w = detail["withdrawn_draft"]
            st.markdown(f"~~Draft to {w['to']}: {w['text']}~~  *(withdrawn)*")
        for eid in json.loads(item["evidence_ids"]):
            e = db.evidence_by_id(conn, eid)
            if e is None:
                st.markdown(f"- `{eid}`")
                continue
            data = json.loads(e["data_json"])
            with st.expander(f"{e['kind']} · {e['source_file']} {e['source_ref']}"):
                if e["kind"] == "bank_line":
                    st.code(f"{data.get('date')}  {data.get('description')}  "
                            f"£{data.get('amount')}  "
                            f"({data.get('sort_code')} {data.get('account')})")
                elif e["kind"] == "transcript":
                    st.write(data.get("text", ""))
                    st.json(data.get("claims", []))
                else:
                    st.json(data)

with right:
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

    st.subheader("Follow-up drafts")
    result = st.session_state.pop("approval_result", None)
    if result == "approved":
        st.info("Approved locally. No message was sent.")
    elif result == "changed":
        st.info("Draft changed after review. Open the updated draft before "
                "approving.")
    elif result:
        st.info(f"Recheck result: {result}. No message was sent.")
    for d in db.drafts_for(conn):
        label = {"draft": "🟡 draft", "sent": "🟢 sent",
                 "withdrawn": "⚫ withdrawn", "superseded": "🟠 superseded",
                 "approved": "🟢 approved"}.get(d["status"], d["status"])
        with st.expander(f"{label} · to {d['to_whom']} · {d['id']}"):
            st.write(d["text"])
            if d["status"] == "draft":
                st.button("Recheck + approve locally", key=d["id"],
                          on_click=approve_draft, args=(dict(d),))

    st.subheader("Activity")
    for e in db.recent_events(conn, 10):
        actor = "accountant" if e["actor"] == "fiona" else e["actor"]
        st.caption(f"{e['at']} · {actor} · {e['change']}")

st.sidebar.caption("Uploads run the checker directly; the terminal file "
                   "watcher remains optional for folder drops. Refresh by "
                   "reloading the page or enabling live refresh.")
auto = st.sidebar.toggle("Live refresh (2s)", value=False)
if auto:
    time.sleep(2)
    st.rerun()
