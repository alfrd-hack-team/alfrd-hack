#!/usr/bin/env python3
"""Load one client from starter/data/bank_lines.jsonl and print monthly summary + first 5 lines.

Usage: python starter/hello_world.py <client>
Clients: larkhall, hughes, carter, marram-moth, jordan-lee
Standard library only (Python 3.10+).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = PACK_ROOT / "starter" / "data" / "bank_lines.jsonl"


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python starter/hello_world.py <larkhall|hughes|carter|marram-moth|jordan-lee>")
        return 2
    client = sys.argv[1].strip().lower()
    rows = []
    with DATA_FILE.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec["client"] == client:
                rows.append(rec)

    if not rows:
        print(f"No starter bank lines found for client '{client}'.", file=sys.stderr)
        return 1

    print(f"Client: {client} ({len(rows)} bank lines in starter data)")
    print("-" * 72)
    print(f"{'Month':<10} {'Lines':>6} {'Money in':>14} {'Money out':>14} {'Net movement':>14}")
    print("-" * 72)

    by_month: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_month[r["date"][:7]].append(r)

    running = Decimal("0.00")
    for ym in sorted(by_month):
        m_rows = by_month[ym]
        money_in = sum((Decimal(str(r["amount_gbp"])) for r in m_rows if r["amount_gbp"] > 0 and r.get("status", "Booked") == "Booked"), Decimal("0.00"))
        money_out = sum((-Decimal(str(r["amount_gbp"])) for r in m_rows if r["amount_gbp"] < 0 and r.get("status", "Booked") == "Booked"), Decimal("0.00"))
        net = money_in - money_out
        running += net
        print(f"{ym:<10} {len(m_rows):>6} £{money_in:>12,.2f} £{money_out:>12,.2f} £{net:>12,.2f}")

    print("-" * 72)
    print("First 5 lines:")
    for r in rows[:5]:
        sign = "+" if r["amount"] >= 0 else "-"
        print(
            f"  {r['id']}  {r['date']}  {sign}£{abs(r['amount']):>9,.2f}  "
            f"{r['type']:<12}  {r['description']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
