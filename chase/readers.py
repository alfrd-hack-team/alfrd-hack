"""Readers for files dropped into intake/.

Format A CSV columns are mapped by header name, never by position, so a new
bank export in the same layout parses with no code change.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, DecimalException
from pathlib import Path

from .claims import injection_markers

# Header aliases -> canonical field. First alias present in the file wins.
FORMAT_A_COLUMNS = {
    "date": ["transaction date", "date", "posting date", "value date"],
    "type": ["transaction type", "type"],
    "sort_code": ["sort code", "sortcode"],
    "account": ["account number", "account", "acct no"],
    "description": ["transaction description", "description", "details", "narrative", "reference"],
    "debit": ["debit amount", "debit", "paid out", "money out"],
    "credit": ["credit amount", "credit", "paid in", "money in"],
    "amount": ["amount", "signed amount"],
    "balance": ["balance"],
}

FORMAT_A_REQUIRED = {"date", "description"}
LOG = logging.getLogger(__name__)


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
    return all(cols.intersection(FORMAT_A_COLUMNS[field]) for field in FORMAT_A_REQUIRED)


def _bank_date(value: str) -> date:
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError("invalid transaction date")


def read_format_a_csv(path: str | Path) -> tuple[dict, list[CsvLine]]:
    """Parse a Lloyds-style (Format A) bank CSV. Returns (account_meta, lines)."""
    raw_bytes = Path(path).read_bytes()
    try:
        raw = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw = raw_bytes.decode("cp1252")
    reader = csv.reader(io.StringIO(raw))
    header = [_canon(h) for h in next(reader, [])]
    col = {}
    for field, aliases in FORMAT_A_COLUMNS.items():
        col[field] = next((header.index(a) for a in aliases if a in header), None)
    missing = FORMAT_A_REQUIRED - {f for f, i in col.items() if i is not None}
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")

    def num(v: str) -> Decimal | None:
        v = v.strip().replace(",", "").replace("£", "")
        amount = Decimal(v) if v else None
        if amount is not None and not amount.is_finite():
            raise ValueError(f"{path}: non-finite bank amount")
        return amount

    lines: list[CsvLine] = []
    invalid_rows = False
    for n, row in enumerate(reader, start=1):
        if not row or all(not c.strip() for c in row):
            continue
        get = lambda f: row[col[f]].strip() if col[f] is not None and col[f] < len(row) else ""
        try:
            debit, credit = num(get("debit")), num(get("credit"))
            # Split columns take precedence when populated. Debit exports can be signed.
            if debit is not None or credit is not None:
                amount = (credit or Decimal(0)) - abs(debit or Decimal(0))
            else:
                amount = num(get("amount")) or Decimal(0)
            lines.append(CsvLine(
                date=_bank_date(get("date")),
                type=get("type"), sort_code=get("sort_code"), account=get("account"),
                description=get("description"), amount=amount,
                balance=num(get("balance")), row=n))
        except (ValueError, DecimalException) as exc:
            invalid_rows = True
            LOG.warning("%s: skipping bank data row %d (%s)", path, n, exc)
    # Preserve intake's error status for an entirely invalid export.
    if invalid_rows and not lines:
        raise ValueError(f"{path}: no valid bank transactions")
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


DATE_TOKEN = r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b"
TAX_MONTH = re.compile(rf"\b(?:tax\s+)?month\s+end(?:ed|ing)?\s*:?\s*({DATE_TOKEN})", re.I)
RECEIPT_AMOUNT = re.compile(r"(?<![\w.,+−-])(?:£\s*)?(\d+(?:,\d{3})*\.\d{2})(?!\w|[.,]\d)")


def _single_date(tokens: list[str]) -> date | None:
    dates = set()
    for token in tokens:
        try:
            dates.add(datetime.strptime(token, "%d/%m/%Y").date()
                      if "/" in token else date.fromisoformat(token))
        except ValueError:
            return None
    return next(iter(dates)) if len(dates) == 1 else None


def cis_month_end(text: str) -> date | None:
    day = _single_date(TAX_MONTH.findall(text))
    return day if day and day.day == 5 else None


def receipt_fields(text: str) -> tuple[set[Decimal], date | None]:
    amounts = {Decimal(value.replace(",", "")) for value in RECEIPT_AMOUNT.findall(text)}
    return amounts, _single_date(re.findall(DATE_TOKEN, text))


def classify(path: Path) -> str:
    """Detect a dropped file's evidence kind."""
    name = path.name.lower()
    if path.suffix.lower() == ".csv":
        try:
            with path.open(encoding="utf-8-sig", errors="replace") as stream:
                header = next(csv.reader(stream), [])
        except OSError:
            return "other"
        return "bank_csv" if looks_like_format_a(header) else "other"
    if path.suffix.lower() == ".txt":
        if "audio" in name or "transcript" in name or "conversation" in name \
                or "whatsapp" in name or path.parent.name.lower() == "transcripts":
            return "transcript"
        text = read_transcript(path)
        if injection_markers(text):
            return "transcript"
        if re.search(r"\btrademill\b", text, re.I) and re.search(
                r"\breceipt\b", f"{name} {text}", re.I):
            return "receipt"
        if (re.search(r"\bCIS\b", text, re.I) and TAX_MONTH.search(text)
                or re.search(r"\bpayment\s+and\s+deduction\s+statement\b", text, re.I)):
            return "cis_statement"
        return "transcript"
    if path.suffix.lower() == ".pdf":
        return "document"
    return "other"
