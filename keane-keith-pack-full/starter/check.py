#!/usr/bin/env python3
"""Validate starter/data/bank_lines.jsonl against source files and schema/transaction.schema.json.

Standard library only (Python 3.10+).
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = PACK_ROOT / "starter" / "data" / "bank_lines.jsonl"
SCHEMA_FILE = PACK_ROOT / "schema" / "transaction.schema.json"


def validate_record(rec: dict, schema: dict) -> list[str]:
    errors: list[str] = []
    for req in schema.get("required", []):
        if req not in rec:
            errors.append(f"missing required key: {req}")
    allowed = set(schema.get("properties", {}).keys())
    extra = set(rec.keys()) - allowed
    if extra:
        errors.append(f"unexpected keys: {sorted(extra)}")
    if not re.match(r"^(lar|hug|car|mam|jor)-[a-z0-9-]+$", str(rec.get("id", ""))):
        errors.append(f"invalid id format: {rec.get('id')}")
    if rec.get("client") not in schema["properties"]["client"]["enum"]:
        errors.append(f"invalid client: {rec.get('client')}")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(rec.get("date", ""))):
        errors.append(f"invalid date: {rec.get('date')}")
    if rec.get("currency") not in schema["properties"]["currency"]["enum"]:
        errors.append(f"invalid currency: {rec.get('currency')}")
    if rec.get("type") not in schema["properties"]["type"]["enum"]:
        errors.append(f"invalid type: {rec.get('type')}")
    if not isinstance(rec.get("amount"), (int, float)) or isinstance(rec.get("amount"), bool):
        errors.append(f"amount not number: {rec.get('amount')}")
    if not isinstance(rec.get("documents"), list):
        errors.append("documents must be a list")
    src = rec.get("source")
    if not isinstance(src, dict) or not src.get("file"):
        errors.append("source must be object with file")
    return errors


def expected_source_counts(pack_root: Path) -> dict[str, int]:
    """Count lines in every CSV and Open Banking JSON bank file under clients/ and worked-examples/."""
    counts: dict[str, int] = {}
    for base_name in ("worked-examples", "clients"):
        base = pack_root / base_name
        if not base.exists():
            continue
        for bank_dir in sorted(base.glob("*/bank")):
            for f in sorted(bank_dir.iterdir()):
                rel = f.relative_to(pack_root).as_posix()
                if f.suffix == ".csv":
                    with f.open("r", encoding="cp1252", newline="") as fh:
                        counts[rel] = sum(1 for _ in csv.DictReader(fh))
                elif f.suffix == ".json" and f.name != "accounts.json":
                    data = json.loads(f.read_text(encoding="utf-8"))
                    counts[rel] = len(data.get("Data", {}).get("Transaction", []))
    return counts


def main() -> int:
    if not DATA_FILE.exists():
        print(f"ERROR: missing {DATA_FILE}", file=sys.stderr)
        return 1
    schema = json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))
    records: list[dict] = []
    seen_ids: set[str] = set()
    by_source: dict[str, int] = {}
    errors: list[str] = []

    present_clients: set[str] = set()
    for base_name in ("clients", "worked-examples"):
        base = PACK_ROOT / base_name
        if base.exists():
            for child in base.iterdir():
                if child.is_dir():
                    present_clients.add(child.name)

    for lineno, line in enumerate(DATA_FILE.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        rec = json.loads(line)
        records.append(rec)
        rid = rec.get("id")
        if rid in seen_ids:
            errors.append(f"line {lineno}: duplicate id {rid}")
        seen_ids.add(rid)
        for err in validate_record(rec, schema):
            errors.append(f"line {lineno} ({rid}): {err}")
        src_file = rec["source"]["file"]
        if src_file.startswith("this-week/"):
            errors.append(f"line {lineno}: this-week file must not be in starter data: {src_file}")
        if rec.get("client") in present_clients:
            if not (PACK_ROOT / src_file).exists():
                errors.append(f"line {lineno}: source file does not exist: {src_file}")
            by_source[src_file] = by_source.get(src_file, 0) + 1

    # Verify exact row counts for CSV and JSON sources
    expected = expected_source_counts(PACK_ROOT)
    for src_file, exp_n in sorted(expected.items()):
        got_n = by_source.get(src_file, 0)
        if got_n != exp_n:
            errors.append(f"row count mismatch for {src_file}: expected {exp_n}, got {got_n}")

    # Verify PDF bank files present in starter data are non-empty
    for base_name in ("worked-examples", "clients"):
        base = PACK_ROOT / base_name
        if not base.exists():
            continue
        for pdf in sorted(base.glob("*/bank/*.pdf")):
            rel = pdf.relative_to(PACK_ROOT).as_posix()
            if by_source.get(rel, 0) == 0:
                errors.append(f"no starter lines loaded for PDF bank statement: {rel}")

    if errors:
        for e in errors[:30]:
            print(f"FAIL: {e}", file=sys.stderr)
        print(f"Total errors: {len(errors)}", file=sys.stderr)
        return 1

    print(f"OK: {len(records)} bank lines across {len(by_source)} source files validated cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
