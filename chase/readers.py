"""Readers for files dropped into intake/.

Format A CSV columns are mapped by header name, never by position, so a new
bank export in the same layout parses with no code change.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

# Header aliases -> canonical field. First alias present in the file wins.
FORMAT_A_COLUMNS = {
    "date": ["transaction date", "date"],
    "type": ["transaction type", "type"],
    "sort_code": ["sort code", "sortcode"],
    "account": ["account number", "account"],
    "description": ["transaction description", "description", "narrative"],
    "debit": ["debit amount", "debit", "paid out"],
    "credit": ["credit amount", "credit", "paid in"],
    "balance": ["balance"],
}

FORMAT_A_REQUIRED = {"date", "description"}


@dataclass
class CsvLine:
    date: date
    type: str
    sort_code: str
    account: str
    description: str
    amount: Decimal          # signed: credit positive, debit negative
    balance: Decimal | None
    row: int                 # 1-based data row (header excluded, matching the existing backend)


def _canon(h: str) -> str:
    return re.sub(r"\s+", " ", h.strip().lower())


def looks_like_format_a(header: list[str]) -> bool:
    cols = {_canon(h) for h in header}
    return "transaction date" in cols and "transaction description" in cols


def read_format_a_csv(path: str | Path) -> tuple[dict, list[CsvLine]]:
    """Parse a Lloyds-style (Format A) bank CSV. Returns (account_meta, lines)."""
    raw_bytes = Path(path).read_bytes()
    try:
        raw = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw = raw_bytes.decode("cp1252")
    reader = csv.reader(io.StringIO(raw))
    header = [_canon(h) for h in next(reader)]
    if not looks_like_format_a(header):
        raise ValueError(f"{path}: not a Format A bank CSV")
    col = {}
    for field, aliases in FORMAT_A_COLUMNS.items():
        col[field] = next((header.index(a) for a in aliases if a in header), None)
    missing = FORMAT_A_REQUIRED - {f for f, i in col.items() if i is not None}
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")

    def num(v: str) -> Decimal | None:
        v = v.strip().replace(",", "").replace("£", "")
        return Decimal(v) if v else None

    lines: list[CsvLine] = []
    for n, row in enumerate(reader, start=1):
        if not row or all(not c.strip() for c in row):
            continue
        get = lambda f: row[col[f]].strip() if col[f] is not None and col[f] < len(row) else ""
        debit, credit = num(get("debit")), num(get("credit"))
        lines.append(CsvLine(
            date=datetime.strptime(get("date"), "%d/%m/%Y").date(),
            type=get("type"), sort_code=get("sort_code"), account=get("account"),
            description=get("description"),
            amount=(credit or Decimal(0)) - (debit or Decimal(0)),
            balance=num(get("balance")), row=n))
    meta = {"sort_code": lines[0].sort_code if lines else "",
            "account": lines[0].account if lines else ""}
    return meta, lines


def known_accounts(pack: Path, client: str) -> set[str]:
    """OBIE identifications (sortcode+accountnumber, no dashes) the firm knows."""
    acc_file = pack / f"clients/{client}/bank/accounts.json"
    out = set()
    if acc_file.exists():
        data = json.loads(acc_file.read_text())
        for acc in data.get("Data", {}).get("Account", []):
            for sub in acc.get("Account", []):
                ident = sub.get("Identification", "")
                if ident:
                    out.add(ident)
    return out


def account_id(sort_code: str, account: str) -> str:
    return sort_code.replace("-", "") + account


def read_transcript(path: str | Path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace").strip()


def classify(path: Path) -> str:
    """Detect a dropped file's kind: bank_csv, transcript, document, other."""
    name = path.name.lower()
    if path.suffix.lower() == ".csv":
        try:
            first = path.open(encoding="utf-8-sig", errors="replace").readline()
        except OSError:
            return "other"
        return "bank_csv" if looks_like_format_a(next(csv.reader([first]))) else "other"
    if path.suffix.lower() == ".txt":
        if "audio" in name or "transcript" in name or "conversation" in name \
                or "transcripts" in str(path.parent).lower():
            return "transcript"
        return "transcript"  # intake .txt files are treated as message text
    if path.suffix.lower() == ".pdf":
        return "document"
    return "other"
