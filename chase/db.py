"""SQLite store for the chase agent. Schema follows the build plan section 5.1."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS evidence (
  id TEXT PRIMARY KEY,
  client TEXT, kind TEXT,
  source_file TEXT, source_ref TEXT,
  sha256 TEXT,
  data_json TEXT, ingested_at TEXT
);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  client TEXT, title TEXT,
  status TEXT,
  expected_value REAL, expected_note TEXT,
  evidence_ids TEXT,
  reason TEXT, updated_at TEXT,
  detail_json TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  item_id TEXT, at TEXT, actor TEXT,
  change TEXT, source_ref TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  id TEXT PRIMARY KEY, item_id TEXT, to_whom TEXT, channel TEXT,
  text TEXT, status TEXT,
  based_on_event INTEGER
);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  item_id TEXT, decision TEXT, note TEXT, at TEXT
);
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def seen_sha(conn: sqlite3.Connection, sha: str) -> bool:
    return conn.execute("SELECT 1 FROM evidence WHERE sha256=? LIMIT 1", (sha,)).fetchone() is not None


def add_evidence(conn: sqlite3.Connection, *, id: str, client: str, kind: str,
                 source_file: str, source_ref: str = "", sha256: str = "",
                 data: dict | None = None) -> bool:
    """Insert an evidence row. Returns False if the sha or id is already held."""
    if sha256 and seen_sha(conn, sha256):
        return False
    try:
        conn.execute(
            "INSERT INTO evidence VALUES (?,?,?,?,?,?,?,?)",
            (id, client, kind, source_file, source_ref, sha256,
             json.dumps(data or {}), now()))
        return True
    except sqlite3.IntegrityError:
        return False


def evidence_by_id(conn: sqlite3.Connection, id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM evidence WHERE id=?", (id,)).fetchone()


def evidence_where(conn: sqlite3.Connection, kind: str | None = None,
                   client: str | None = None) -> list[sqlite3.Row]:
    q, args = "SELECT * FROM evidence WHERE 1=1", []
    if kind:
        q += " AND kind=?"
        args.append(kind)
    if client:
        q += " AND client=?"
        args.append(client)
    return conn.execute(q, args).fetchall()


def upsert_item(conn: sqlite3.Connection, *, id: str, client: str, title: str,
                status: str, reason: str, expected_value=None,
                expected_note: str | None = None, evidence_ids=None,
                detail=None) -> None:
    old = get_item(conn, id)
    detail_json = json.dumps(detail if detail is not None
                             else (json.loads(old["detail_json"]) if old else {}))
    if old:
        conn.execute(
            "UPDATE items SET title=?, status=?, reason=?, expected_value=?,"
            " expected_note=?, evidence_ids=?, detail_json=?, updated_at=? WHERE id=?",
            (title, status, reason, expected_value, expected_note,
             json.dumps(evidence_ids or []), detail_json, now(), id))
    else:
        conn.execute(
            "INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?)",
            (id, client, title, status, expected_value, expected_note,
             json.dumps(evidence_ids or []), reason, now(), detail_json))


def get_item(conn: sqlite3.Connection, id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM items WHERE id=?", (id,)).fetchone()


def all_items(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM items ORDER BY updated_at DESC, id").fetchall()


def set_status(conn: sqlite3.Connection, item_id: str, status: str, reason: str,
               actor: str = "checker", source_ref: str = "") -> bool:
    """Update status+reason and log an event. Returns True if anything changed."""
    item = get_item(conn, item_id)
    if item is None:
        return False
    if item["status"] == status and item["reason"] == reason:
        return False
    conn.execute("UPDATE items SET status=?, reason=?, updated_at=? WHERE id=?",
                 (status, reason, now(), item_id))
    log(conn, item_id, actor, f"{item['status']} -> {status}: {reason}", source_ref)
    return True


def merge_detail(conn: sqlite3.Connection, item_id: str, patch: dict) -> None:
    item = get_item(conn, item_id)
    detail = json.loads(item["detail_json"]) if item else {}
    detail.update(patch)
    conn.execute("UPDATE items SET detail_json=?, updated_at=? WHERE id=?",
                 (json.dumps(detail), now(), item_id))


def add_evidence_ids(conn: sqlite3.Connection, item_id: str, ids: list[str]) -> None:
    item = get_item(conn, item_id)
    cur = json.loads(item["evidence_ids"]) if item else []
    conn.execute("UPDATE items SET evidence_ids=? WHERE id=?",
                 (json.dumps(cur + [i for i in dict.fromkeys(ids)
                                    if i not in cur]), item_id))


def log(conn: sqlite3.Connection, item_id: str, actor: str, change: str,
        source_ref: str = "") -> int:
    cur = conn.execute("INSERT INTO events (item_id, at, actor, change, source_ref)"
                       " VALUES (?,?,?,?,?)", (item_id, now(), actor, change, source_ref))
    return cur.lastrowid


def last_event_id(conn: sqlite3.Connection, item_id: str) -> int:
    row = conn.execute("SELECT MAX(id) AS m FROM events WHERE item_id=?",
                       (item_id,)).fetchone()
    return row["m"] or 0


def upsert_draft(conn: sqlite3.Connection, *, id: str, item_id: str, to_whom: str,
                 channel: str, text: str, status: str = "draft") -> None:
    event_id = last_event_id(conn, item_id)
    old = get_draft(conn, id)
    if old is None:
        conn.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?,?)",
                     (id, item_id, to_whom, channel, text, status, event_id))
    elif (old["to_whom"], old["channel"], old["text"], old["based_on_event"]) != (
            to_whom, channel, text, event_id):
        conn.execute("UPDATE drafts SET to_whom=?, channel=?, text=?, status=?, "
                     "based_on_event=? WHERE id=?",
                     (to_whom, channel, text, status, event_id, id))


def get_draft(conn: sqlite3.Connection, id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM drafts WHERE id=?", (id,)).fetchone()


def drafts_for(conn: sqlite3.Connection, item_id: str | None = None) -> list[sqlite3.Row]:
    if item_id:
        return conn.execute("SELECT * FROM drafts WHERE item_id=? ORDER BY id",
                            (item_id,)).fetchall()
    return conn.execute("SELECT * FROM drafts ORDER BY id").fetchall()


def decide(conn: sqlite3.Connection, item_id: str, decision: str, note: str,
           new_status: str) -> None:
    conn.execute("INSERT INTO decisions (item_id, decision, note, at) VALUES (?,?,?,?)",
                 (item_id, decision, note, now()))
    item = get_item(conn, item_id)
    conn.execute("UPDATE items SET status=?, updated_at=? WHERE id=?",
                 (new_status, now(), item_id))
    log(conn, item_id, "fiona", f"{item['status']} -> {new_status}: "
        f"{decision}. {note}".strip())


def recent_events(conn: sqlite3.Connection, n: int = 10) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (n,)).fetchall()


def counts(conn: sqlite3.Connection) -> dict:
    return {t: conn.execute(f"SELECT COUNT(*) c FROM {t}").fetchone()["c"]
            for t in ("evidence", "items", "events", "drafts", "decisions")}
