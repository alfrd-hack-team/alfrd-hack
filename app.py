"""Accountant review workspace. Reads the same SQLite db the worker writes.

Run: .venv/bin/streamlit run app.py -- --db chase.db
Keep the worker running in another terminal; drop files into intake/ to see
the queue update live.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from chase import db, drafts  # noqa: E402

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

STATUS_BADGE = {
    "open": "🔴 open", "challenged": "🟠 challenged", "asked": "🟡 asked",
    "follow_up": "🟡 follow-up", "expected": "⚪ expected",
    "claimed_no_evidence": "🟠 claimed, no evidence",
    "for_fiona": "🟣 Needs accountant review", "verified": "🟢 verified",
    "withdrawn": "⚫ withdrawn", "closed": "🟢 closed",
}

st.set_page_config(page_title="Last Ask | Review workspace", layout="wide")
conn = db.connect(DB_PATH)

st.title("Last Ask")
st.caption("Accountant workspace | Review evidence and follow up on unresolved "
           "items.")
st.caption("Demo client: Sam Hughes · Keane & Keith data pack")

items = sorted(db.all_items(conn),
               key=lambda i: (i["expected_value"] or 0), reverse=True)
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

st.sidebar.subheader("Deliver client files")
st.sidebar.caption("Simulates Sam's reply arriving. Files go into intake/ and "
                   "the running worker ingests them - same path as a real drop.")
staging = PACK_PATH / "this-week" / "hughes"
candidates = sorted(p for p in staging.rglob("*") if p.is_file()) \
    if staging.exists() else []
pending = [p for p in candidates if not (INTAKE_PATH / p.name).exists()]
choices = {p.name: p for p in pending}
picked = st.sidebar.multiselect("Pending client files", list(choices))
if st.sidebar.button("Deliver to intake", disabled=not picked):
    INTAKE_PATH.mkdir(exist_ok=True)
    for name in picked:
        shutil.copy(choices[name], INTAKE_PATH / name)
    st.sidebar.success(f"Delivered {len(picked)} file(s) - watch the queue.")

auto = st.sidebar.toggle("Live refresh (2s)", value=True)
if auto:
    time.sleep(2)
    st.rerun()
