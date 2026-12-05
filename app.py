"""Fiona's review page. Reads the same SQLite db the worker writes.

Run: .venv/bin/streamlit run app.py -- --db chase.db
Keep the worker running in another terminal; drop files into intake/ to see
the queue update live.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from chase import db, drafts  # noqa: E402

DB_PATH = ROOT / "chase.db"
for i, a in enumerate(sys.argv):
    if a == "--db" and i + 1 < len(sys.argv):
        DB_PATH = Path(sys.argv[i + 1])

STATUS_BADGE = {
    "open": "🔴 open", "challenged": "🟠 challenged", "asked": "🟡 asked",
    "follow_up": "🟡 follow-up", "expected": "⚪ expected",
    "claimed_no_evidence": "🟠 claimed, no evidence",
    "for_fiona": "🟣 for fiona", "verified": "🟢 verified",
    "withdrawn": "⚫ withdrawn", "closed": "🟢 closed",
}

st.set_page_config(page_title="Last Ask — Keane & Keith", layout="wide")
conn = db.connect(DB_PATH)

st.title("Last Ask — Sam Hughes")
st.caption("Chase agent · Keane & Keith. Every figure links to the file and row "
           "it came from. Fiona decides anything the agent can't prove.")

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
st.dataframe(queue, use_container_width=True, hide_index=True)

left, right = st.columns([3, 2])

with left:
    st.subheader("Evidence")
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
    st.subheader("Fiona decides")
    if item:
        note = st.text_input("Decision note", key=f"note-{item['id']}")
        c1, c2 = st.columns(2)
        if c1.button("Accept / close", key=f"acc-{item['id']}"):
            db.decide(conn, item["id"], "accept", note, "closed")
            conn.commit()
            st.rerun()
        if c2.button("Reject / reopen", key=f"rej-{item['id']}"):
            db.decide(conn, item["id"], "reject", note, "open")
            conn.commit()
            st.rerun()

    st.subheader("Drafts")
    for d in db.drafts_for(conn):
        label = {"draft": "🟡 draft", "sent": "🟢 sent",
                 "withdrawn": "⚫ withdrawn", "superseded": "🟠 superseded",
                 "approved": "🟢 approved"}.get(d["status"], d["status"])
        with st.expander(f"{label} · to {d['to_whom']} · {d['id']}"):
            st.write(d["text"])
            if d["status"] == "draft":
                if st.button("Recheck + approve", key=d["id"]):
                    result = drafts.approve_and_send(conn, d["id"])
                    st.write(f"recheck → **{result}**")
                    time.sleep(0.5)
                    st.rerun()

    st.subheader("Activity")
    for e in db.recent_events(conn, 10):
        st.caption(f"{e['at']} · {e['actor']} · {e['change']}")

auto = st.sidebar.toggle("Live refresh (2s)", value=True)
if auto:
    time.sleep(2)
    st.rerun()
