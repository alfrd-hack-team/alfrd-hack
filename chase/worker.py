"""Worker: seeds the queue from the pack, then watches intake/ for new files.

Usage:
    python -m chase.worker --pack ../keane-keith-pack-full --db chase.db \
        --intake intake --once        # seed + process intake once
    python -m chase.worker --pack ../keane-keith-pack-full --db chase.db \
        --intake intake               # poll every 2s (the demo mode)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import checker, claims as claims_mod, db, readers

ROOT = Path(__file__).resolve().parent.parent
P1_DIR = ROOT / "person1_rules"
if str(P1_DIR) not in sys.path:
    sys.path.insert(0, str(P1_DIR))
import person1_rules as p1  # noqa: E402

CLIENT = "hughes"
MAIN_SORT, MAIN_ACCOUNT = "12-34-58", "34567812"
CHECK_KINDS = {"bank_csv", "transcript", "document", "receipt", "cis_statement"}


def seed(conn, pack: Path) -> None:
    """Load the starter bank lines and run person-1's gap/challenge rules."""
    # Main-account bank lines become bank_line evidence.
    jsonl = pack / "starter/data/bank_lines.jsonl"
    line_ids = {}  # (source_file, source_ref) -> evidence id
    for raw in jsonl.open(encoding="utf-8"):
        r = json.loads(raw)
        if r["client"] != CLIENT:
            continue
        src_ref = f"row {r['source']['row']}"
        db.add_evidence(
            conn, id=r["id"], client=CLIENT, kind="bank_line",
            source_file=r["source"]["file"], source_ref=src_ref,
            sha256="",
            data={"date": r["date"], "description": r["description"],
                  "amount": str(r["amount"]), "sort_code": MAIN_SORT,
                  "account": MAIN_ACCOUNT, "type": r.get("type", "")})
        line_ids[(r["source"]["file"], src_ref)] = r["id"]
    db.log(conn, "", "worker", f"Seeded main-account bank lines from {jsonl.name}.")

    # Person-1 rules produce the seed items; keep their source refs as evidence.
    for it in p1.run(pack):
        evidence_ids = []
        for src in it.evidence:
            if " row " in src:
                source_file, row = src.rsplit(" row ", 1)
                evidence_ids.append(line_ids.get((source_file, f"row {row}"), src))
                continue
            db.add_evidence(conn, id=src, client=CLIENT, kind="document",
                            source_file=src)
            evidence_ids.append(src)
        db.upsert_item(
            conn, id=it.id, client=CLIENT, title=it.title, status=it.status,
            reason=it.reason,
            expected_value=float(it.expected_value) if it.expected_value else None,
            expected_note=it.expected_note, evidence_ids=evidence_ids,
            detail=it.detail)
        db.log(conn, it.id, "worker", f"Seeded item ({it.status}): {it.title}")
        if it.detail.get("withdrawn_draft"):
            w = it.detail["withdrawn_draft"]
            db.upsert_draft(conn, id=f"{it.id}:brixmoor-reminder", item_id=it.id,
                            to_whom=w["to"], channel="email", text=w["text"],
                            status="withdrawn")
        if it.draft_to and it.draft_text:
            db.upsert_draft(conn, id=f"{it.id}:ask-account" if it.id.endswith("unpaid")
                            else f"{it.id}:ask", item_id=it.id,
                            to_whom=it.draft_to, channel="whatsapp",
                            text=it.draft_text)
    conn.commit()


def ingest_file(conn, pack: Path, path: Path) -> str:
    """Parse one intake file into evidence. Returns the kind detected."""
    kind = readers.classify(path)
    sha = db.sha256_file(path)
    if db.seen_sha(conn, sha):
        return "duplicate"
    rel = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)

    if kind == "bank_csv":
        try:
            meta, lines = readers.read_format_a_csv(path)
        except Exception as e:
            db.log(conn, "", "worker", f"Could not parse {path.name}: {e}")
            return "error"
        if not lines:
            db.log(conn, "", "worker",
                   f"{path.name}: no transactions found, nothing ingested.")
            return "empty"
        db.add_evidence(conn, id=f"{rel}:meta", client=CLIENT, kind="bank_csv_meta",
                        source_file=rel, sha256=sha,
                        data={"sort_code": meta["sort_code"],
                              "account": meta["account"], "lines": len(lines)})
        for ln in lines:
            db.add_evidence(
                conn, id=f"{rel}:r{ln.row}", client=CLIENT, kind="bank_line",
                source_file=rel, source_ref=f"row {ln.row}", sha256="",
                data={"date": ln.date.isoformat(), "description": ln.description,
                      "amount": str(ln.amount), "sort_code": ln.sort_code,
                      "account": ln.account, "type": ln.type,
                      "balance": str(ln.balance) if ln.balance is not None else None})
        db.log(conn, "", "worker",
               f"Ingested {len(lines)} bank lines from {path.name} "
               f"(account {meta['sort_code']} {meta['account']}).")
    elif kind == "transcript":
        text = readers.read_transcript(path)
        found = claims_mod.parse_claims(text)
        db.add_evidence(conn, id=rel, client=CLIENT, kind="transcript",
                        source_file=rel, sha256=sha,
                        data={"text": text, "claims": claims_mod.to_json(found)})
        db.log(conn, "", "worker",
               f"Transcript {path.name}: {len(found)} claim(s) extracted.")
    elif kind in {"receipt", "cis_statement"}:
        db.add_evidence(conn, id=rel, client=CLIENT, kind=kind,
                        source_file=rel, sha256=sha,
                        data={"text": readers.read_transcript(path)})
    elif kind == "document":
        db.add_evidence(conn, id=rel, client=CLIENT, kind="document",
                        source_file=rel, sha256=sha, data={})
        db.log(conn, "", "worker", f"Document {path.name} stored as evidence.")
    else:
        db.log(conn, "", "worker", f"Skipped {path.name}: unsupported type.")
        return "skipped"
    return kind


def import_upload(conn, pack: Path, intake: Path, filename: str,
                  content: bytes) -> str:
    """Stage a UI upload into intake/ and ingest it in one transaction.

    The file is written to a temp name and published via an atomic
    no-overwrite link, so the polling watcher never sees a partial file.
    Returns the detected kind; raises ValueError on unusable input.
    """
    if (not filename or filename.startswith(".") or "/" in filename
            or "\\" in filename
            or Path(filename).suffix.lower() not in {".txt", ".csv"}
            or len(filename.encode("utf-8")) > 180 or "\x00" in filename):
        raise ValueError(
            "Choose a visible .txt or .csv file with a valid filename.")
    if not content or len(content) > 10 * 1024 * 1024:
        raise ValueError("Choose a non-empty file no larger than 10 MB.")
    intake.mkdir(exist_ok=True, parents=True)
    path = intake / filename
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        if db.seen_sha(conn, sha256(content).hexdigest()):
            return "duplicate"
        if path.exists() and path.read_bytes() != content:
            raise ValueError("A different file already uses this name. "
                             "Rename the upload and try again.")
        if not path.exists():
            staged = None
            try:
                with NamedTemporaryFile(dir=intake, prefix=".upload-",
                                        delete=False) as tmp:
                    staged = Path(tmp.name)
                    tmp.write(content)
                path.hardlink_to(staged)
            finally:
                if staged is not None:
                    staged.unlink(missing_ok=True)
        kind = ingest_file(conn, pack, path)
        if kind in CHECK_KINDS:
            checker.check(conn, pack)
        return kind


def _scan_intake(conn, pack: Path, intake: Path) -> list[str]:
    """Ingest every pending file, then re-check. The caller holds the
    transaction: evidence and the re-evaluated queue commit together."""
    done = []
    for path in sorted(intake.iterdir()):
        if path.name.startswith(".") or path.is_dir():
            continue
        kind = ingest_file(conn, pack, path)
        done.append(f"{path.name}:{kind}")
    if any(entry.rsplit(":", 1)[1] in CHECK_KINDS for entry in done):
        checker.check(conn, pack)
    return done


def process_intake(conn, pack: Path, intake: Path) -> list[str]:
    """Scan intake atomically: one transaction covers ingest + recheck."""
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        return _scan_intake(conn, pack, intake)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, default=ROOT / "keane-keith-pack-full")
    ap.add_argument("--db", type=Path, default=ROOT / "chase.db")
    ap.add_argument("--intake", type=Path, default=ROOT / "intake")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--interval", type=float, default=2.0)
    args = ap.parse_args()

    conn = db.connect(args.db)
    args.intake.mkdir(exist_ok=True)
    if not db.get_item(conn, f"{CLIENT}:brixmoor:unpaid"):
        seed(conn, args.pack)
    processed = process_intake(conn, args.pack, args.intake)
    if args.once:
        print("processed:", processed or "nothing new")
        return
    print(f"Watching {args.intake} every {args.interval}s (Ctrl-C to stop)")
    seen = {entry.rsplit(":", 1)[0] for entry in processed}
    while True:
        time.sleep(args.interval)
        for f in sorted(args.intake.iterdir()):
            if f.name.startswith(".") or f.is_dir() or f.name in seen:
                continue
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                kind = ingest_file(conn, args.pack, f)
                if kind in CHECK_KINDS:
                    checker.check(conn, args.pack)
            print("new file:", kind)
            seen.add(f.name)


if __name__ == "__main__":
    main()
