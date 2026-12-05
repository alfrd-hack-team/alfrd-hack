"""Draft lifecycle and the recheck-before-send rule.

A draft may only be sent if the checker still supports it: the item must not
have been resolved since the draft was written, and no newer event may have
changed the facts it was based on.
"""
from __future__ import annotations

from . import db

RESOLVED = {"verified", "closed", "withdrawn"}


def recheck(conn, draft_id: str) -> str:
    """Re-validate a draft against current item state.

    Returns the draft's new status: 'draft' (still valid), 'withdrawn'
    (item resolved) or 'superseded' (item changed after the draft was made).
    """
    draft = db.get_draft(conn, draft_id)
    if draft is None:
        return "missing"
    item = db.get_item(conn, draft["item_id"])
    if item is None or item["status"] in RESOLVED:
        conn.execute("UPDATE drafts SET status='withdrawn' WHERE id=?", (draft_id,))
        db.log(conn, draft["item_id"], "checker",
               f"Draft {draft_id} withdrawn on recheck: item is "
               f"{item['status'] if item else 'gone'}.")
        conn.commit()
        return "withdrawn"
    if db.last_event_id(conn, draft["item_id"]) > (draft["based_on_event"] or 0):
        conn.execute("UPDATE drafts SET status='superseded' WHERE id=?", (draft_id,))
        db.log(conn, draft["item_id"], "checker",
               f"Draft {draft_id} superseded: item changed since it was written.")
        conn.commit()
        return "superseded"
    return draft["status"]


def approve_and_send(conn, draft_id: str) -> str:
    """Recheck first; only then mark the draft sent."""
    status = recheck(conn, draft_id)
    if status != "draft":
        return status
    conn.execute("UPDATE drafts SET status='sent' WHERE id=?", (draft_id,))
    db.log(conn, db.get_draft(conn, draft_id)["item_id"], "fiona",
           f"Draft {draft_id} approved and sent.")
    conn.commit()
    return "sent"
