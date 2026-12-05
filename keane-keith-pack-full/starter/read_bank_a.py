#!/usr/bin/env python3
"""Read a Bank Format A (Lloyds-layout Windows-1252 CSV) file into the common shape.

Standard library only (Python 3.10+).
"""

from __future__ import annotations

import csv
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

CLIENT_PREFIX = {
    "larkhall": "lar",
    "hughes": "hug",
    "carter": "car",
    "marram-moth": "mam",
    "jordan-lee": "jor",
}

# Small visible lookup table: exact for fixed examples, plausible elsewhere.
COUNTERPARTY_RULES: list[tuple[str, str, str]] = [
    ("STRIPE PAYMENTS", "Stripe", "payout"),
    ("SHOPIFY", "Shopify", "payout"),
    ("ETSY", "Etsy", "payout"),
    ("TILLPOINT", "TillPoint", "payout"),
    ("HMRC VAT", "HMRC", "tax"),
    ("HMRC PAYE", "HMRC", "tax"),
    ("HMRC", "HMRC", "tax"),
    ("THAMESIDE CARD SERVICES", "Thameside Card Services", "card_payment"),
    ("ALDERWAY BUSINESS", "Alderway Business Finance Ltd", "loan"),
    ("STOCKWELL ARCHES", "Stockwell Arches Ltd", "rent"),
    ("HARBOURSIDE INS", "Harbourside Insurance", "insurance"),
    ("THORNMERE MORTGAGES", "Thornmere Mortgages Ltd", "mortgage"),
    ("HOLLYBUSH LETTINGS", "Hollybush Lettings", "payout"),
    ("BLUEBELL COFFEE", "Bluebell Coffee Imports Ltd", "purchase"),
    ("MERIDIAN GREEN", "Meridian Green Coffee", "purchase"),
    ("ALTIPLANO COFFEE", "Altiplano Coffee Traders", "purchase"),
    ("PRESSMARK", "Pressmark Packaging Ltd", "purchase"),
    ("NORTHFOLD", "Northfold Labels", "purchase"),
    ("BREWLINE", "Brewline Equipment Ltd", "purchase"),
    ("DASHLINE", "Dashline Couriers", "purchase"),
    ("VOLT & CO", "Volt & Co", "purchase"),
    ("SEABRIGHT FREIGHT", "Seabright Freight Ltd", "purchase"),
    ("OLARIA ATLANTICA", "Olaria Atlantica", "purchase"),
    ("LINO BALTIC", "Lino Baltic", "purchase"),
    ("JAIPUR BLOCK", "Jaipur Block Print Co", "purchase"),
    ("INKWELL PRINT", "Inkwell Print Studio", "purchase"),
    ("KRAFTBOX", "Kraftbox Supplies", "purchase"),
    ("PARCELWISE", "Parcelwise", "purchase"),
    ("KEANE & KEITH", "Keane & Keith", "purchase"),
    ("HALFMOON COFFEE", "Halfmoon Coffee Bar", "sale"),
    ("PILGRIM COFFEE", "Pilgrim Coffee House", "sale"),
    ("CORNER CUP", "Corner Cup", "sale"),
    ("LITTLE FERN", "Little Fern", "sale"),
    ("BRIXMOOR", "Brixmoor Developments Ltd", "sale"),
    ("CALLOWAY & PIKE", "Calloway & Pike Construction Ltd", "sale"),
    ("TRADEMILL", "Trademill Builders Merchants", "purchase"),
    ("WANDLE TIMBER", "Wandle Timber & Sheet Ltd", "purchase"),
    ("KESTREL VEHICLE", "Kestrel Vehicle Finance", "loan"),
    ("TOOLBOX HIRE", "Toolbox Hire", "purchase"),
    ("HARDHAT INS", "Hardhat Insurance", "insurance"),
    ("CASH DEPOSIT", "Cash Deposit", "cash"),
    ("CASH WITHDRAWAL", "Cash Withdrawal", "cash"),
    ("ATM ", "Cash Withdrawal", "cash"),
    ("INTL WIRE FEE", "Thameside Bank", "fee"),
    ("INTL PAY FEE", "Thameside Bank", "fee"),
    ("MONTHLY ACCOUNT FEE", "Thameside Bank", "fee"),
    ("BANK CHARGE", "Thameside Bank", "fee"),
]


def infer_counterparty_and_type(description: str, tx_type: str, amount: Decimal) -> tuple[str | None, str]:
    upper = description.upper()
    for needle, cp, rtype in COUNTERPARTY_RULES:
        if needle in upper:
            return cp, rtype
    if tx_type == "CHG" or tx_type == "FEE":
        return "Bank", "fee"
    if tx_type == "CPT" or "CASH" in upper:
        return "Cash", "cash"
    if upper.startswith("CARD "):
        parts = upper.split(maxsplit=2)
        cp = parts[2].title() if len(parts) >= 3 else description.title()
        return cp, "purchase" if amount < 0 else "other"
    if tx_type in ("FPI", "BGC") and amount > 0:
        return description.title(), "sale"
    if tx_type == "SO":
        return description.title(), "rent" if "RENT" in upper or "ARCHES" in upper else "purchase"
    if tx_type == "DD":
        return description.title(), "purchase"
    if tx_type == "FPO":
        return description.title(), "transfer" if "FERNANDES" in upper else "purchase"
    return description.title(), "other"


def parse_uk_date(s: str) -> str:
    dd, mm, yyyy = s.strip().split("/")
    return f"{yyyy}-{mm}-{dd}"


def read_bank_a(csv_path: Path, client: str, pack_root: Path | None = None) -> list[dict]:
    """Parse a Format A CSV file into common-shape transaction records."""
    rel = csv_path.relative_to(pack_root).as_posix() if pack_root else csv_path.as_posix()
    prefix = CLIENT_PREFIX.get(client, client[:3])
    m = re.search(r"(\d{4})-(\d{2})", csv_path.stem)
    file_key = f"{m.group(1)}{m.group(2)}" if m else re.sub(r"[^a-z0-9]+", "", csv_path.stem.lower())

    records: list[dict] = []
    with csv_path.open("r", encoding="cp1252", newline="") as f:
        reader = csv.DictReader(f)
        for row_num, row in enumerate(reader, start=2):
            debit_s = (row.get("Debit Amount") or "").strip()
            credit_s = (row.get("Credit Amount") or "").strip()
            if credit_s:
                amt = Decimal(credit_s)
            elif debit_s:
                amt = -Decimal(debit_s)
            else:
                continue
            desc = (row.get("Transaction Description") or "").strip()
            tx_type = (row.get("Transaction Type") or "").strip()
            cp, rtype = infer_counterparty_and_type(desc, tx_type, amt)
            amt_f = float(amt)
            records.append({
                "id": f"{prefix}-bank-{file_key}-{row_num:04d}",
                "client": client,
                "source": {"file": rel, "row": row_num},
                "date": parse_uk_date(row["Transaction Date"]),
                "description": desc,
                "counterparty": cp,
                "amount": amt_f,
                "currency": "GBP",
                "amount_gbp": amt_f,
                "type": rtype,
                "documents": [],
            })
    return records


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python starter/read_bank_a.py <path-to-csv> <client>", file=sys.stderr)
        return 2
    csv_path = Path(sys.argv[1]).resolve()
    client = sys.argv[2]
    pack_root = Path(__file__).resolve().parents[1]
    try:
        csv_path.relative_to(pack_root)
    except ValueError:
        pack_root = None
    for rec in read_bank_a(csv_path, client, pack_root):
        print(json.dumps(rec))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
