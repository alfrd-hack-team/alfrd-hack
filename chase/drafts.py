"""Draft lifecycle, recheck and local approval.

A draft may only be approved if the checker still supports it: the item must
not have been resolved since the draft was written, and no newer event may
have changed the facts it was based on. Approval is local only - it marks
the draft approved in the db; no message is ever sent.
"""
from __future__ import annotations

from pathlib import Path

from . import db, worker

RESOLVED = {"verified", "closed", "withdrawn"}


def recheck(conn, draft_id: str) -> str:
    """Re-validate a draft against current item state.

    Returns the draft's new status: 'draft' (still valid), 'withdrawn'
    (item resolved) or 'superseded' (item changed after the draft was made).
    """
    draft = db.get_draft(conn, draft_id)
    if draft is None:
        return "missing"
    if draft["status"] != "draft":
        return draft["status"]
    item = db.get_item(conn, draft["item_id"])
    if item is None or item["status"] in RESOLVED:
        conn.execute("UPDATE drafts SET status='withdrawn' WHERE id=?", (draft_id,))
        db.log(conn, draft["item_id"], "checker",
               f"Draft {draft_id} withdrawn on recheck: item is "
               f"{item['status'] if item else 'gone'}.")
        return "withdrawn"
    if db.last_event_id(conn, draft["item_id"]) > (draft["based_on_event"] or 0):
        conn.execute("UPDATE drafts SET status='superseded' WHERE id=?", (draft_id,))
        db.log(conn, draft["item_id"], "checker",
               f"Draft {draft_id} superseded: item changed since it was written.")
        return "superseded"
    return draft["status"]


def approve(conn, reviewed: dict, *, pack: Path, intake: Path) -> str:
    """Review pending intake and approve only the exact draft Fiona saw."""
    draft_id = reviewed["id"]
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        worker._scan_intake(conn, pack, intake)
        status = recheck(conn, draft_id)
        if status != "draft":
            return status
        current = db.get_draft(conn, draft_id)
        if any(current[key] != reviewed[key] for key in
               ("item_id", "status", "to_whom", "channel", "text",
                "based_on_event")):
            return "changed"
        event_id = db.log(conn, current["item_id"], "fiona",
                          f"Draft {draft_id} approved locally; no message sent.")
        conn.execute("UPDATE drafts SET status='approved', based_on_event=? "
                     "WHERE id=?", (event_id, draft_id))
        return "approved"
