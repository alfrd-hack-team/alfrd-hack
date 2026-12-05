"""Person 1: finance rules for the Chase agent (steps 1 to 3).

Finds gaps in Sam Hughes's records, calculates expected values and challenges
the chase before anyone is asked. Money maths is done in code with Decimal.

Data: Keane & Keith synthetic data, Alfrd (CC BY 4.0).

Usage:
    pip install pypdf
    python person1_rules.py /path/to/alfrd-keane-keith-pack > items.json
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from pypdf import PdfReader

CLIENT = "hughes"
AS_OF = date(2026, 12, 4)          # last day of the pack's this-week/ window
CIS_RATE = Decimal("0.20")         # Sam is registered for the standard 20% rate
CARD_MATERIALITY = Decimal("150")  # card payments at or above this need a receipt
CONTRACTORS = {"Brixmoor Developments Ltd": "Brixmoor", "Calloway & Pike Construction Ltd": "Calloway & Pike"}
PENNY = Decimal("0.01")


def money(text: str) -> Decimal:
    return Decimal(text.replace("£", "").replace(",", "").strip())


def d(text: str) -> date:
    return datetime.strptime(text.strip(), "%d/%m/%Y").date()


def pdf_text(path: Path) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


# ---------------------------------------------------------------- readers

@dataclass
class Invoice:
    ref: str
    date: date
    due: date | None
    customer: str
    total: Decimal
    cis_labour: Decimal | None
    source: str


@dataclass
class CisLine:
    ref: str
    pay_date: date | None
    net_paid: Decimal | None


@dataclass
class CisStatement:
    contractor: str
    tax_month_end: date
    lines: list[CisLine]
    source: str


@dataclass
class BankLine:
    id: str
    date: date
    description: str
    amount: Decimal
    source: str


def read_invoices(pack: Path) -> list[Invoice]:
    out = []
    for path in sorted((pack / f"clients/{CLIENT}/sales-invoices").glob("HB-*.pdf")):
        try:
            out.append(read_invoice(pack, path))
        except Exception as e:
            print(f"warning: could not parse {path.name}: {e}", file=sys.stderr)
    return out


def read_invoice(pack: Path, path: Path) -> Invoice:
    t = pdf_text(path)
    flat = " ".join(t.split())
    ref = re.search(r"Number\s+(HB-\d{4})", t).group(1)
    inv_date = d(re.search(r"\bDate\s+(\d\d/\d\d/\d{4})", t).group(1))
    due = re.search(r"Payment Due\s+(\d\d/\d\d/\d{4})", t)
    customer = re.search(r"PAYMENT DETAILS\s*\n(.+)", t)
    total = re.search(r"Total Due \(before CIS\)\s*£([\d,\.]+)", flat) or re.search(r"Total Due\s*£([\d,\.]+)", flat)
    labour = re.search(r"CIS applies to labour £([\d,\.]+)", flat)
    return Invoice(
        ref=ref, date=inv_date, due=d(due.group(1)) if due else None,
        customer=customer.group(1).strip() if customer else "",
        total=money(total.group(1)) if total else Decimal("0"),
        cis_labour=money(labour.group(1)) if labour else None,
        source=str(path.relative_to(pack)),
    )


def read_cis_statements(pack: Path) -> list[CisStatement]:
    out = []
    for path in sorted((pack / f"clients/{CLIENT}/cis").glob("*.pdf")):
        try:
            out.append(read_cis_statement(pack, path))
        except Exception as e:
            print(f"warning: could not parse {path.name}: {e}", file=sys.stderr)
    return out


def read_cis_statement(pack: Path, path: Path) -> CisStatement:
    t = pdf_text(path)
    contractor = "Brixmoor" if path.name.startswith("Brixmoor") else "Calloway & Pike"
    month_end = datetime.strptime(path.stem.split("_")[-1], "%Y-%m-%d").date()
    lines = []
    for m in re.finditer(r"(\d\d/\d\d/\d{4})\s+(HB-\d{4})\s+([^\n]+)", t):
        amounts = re.findall(r"£([\d,\.]+)", m.group(3))
        lines.append(CisLine(m.group(2), d(m.group(1)), money(amounts[-1]) if amounts else None))
    if not lines:  # Calloway layout: one invoice reference, no pay date column
        for ref in re.findall(r"HB-\d{4}", t):
            lines.append(CisLine(ref, None, None))
    return CisStatement(contractor, month_end, lines, str(path.relative_to(pack)))


def read_main_bank(pack: Path) -> list[BankLine]:
    out = []
    with open(pack / "starter/data/bank_lines.jsonl", encoding="utf-8") as f:
        for raw in f:
            r = json.loads(raw)
            if r["client"] != CLIENT:
                continue
            out.append(BankLine(
                id=r["id"], date=date.fromisoformat(r["date"]), description=r["description"],
                amount=Decimal(str(r["amount"])), source=f'{r["source"]["file"]} row {r["source"]["row"]}',
            ))
    return out


def receipt_dates(pack: Path) -> set[date]:
    """Dates carried in receipt file names (for example Trademill_TM-ORD-9241_2026-10-02.jpg)."""
    found = set()
    for p in (pack / f"clients/{CLIENT}/receipts").iterdir():
        m = re.search(r"(\d{4}-\d\d-\d\d)", p.name)
        if m:
            found.add(date.fromisoformat(m.group(1)))
    return found


def trade_statement_dates(pack: Path) -> set[date]:
    found = set()
    for p in (pack / f"clients/{CLIENT}/merchant-statements").glob("*.pdf"):
        found |= {d(x) for x in re.findall(r"(\d\d/\d\d/\d{4})\s+TM-ORD", pdf_text(p))}
    return found


# ---------------------------------------------------------------- rules

@dataclass
class Item:
    id: str
    client: str
    title: str
    status: str                       # open, challenged
    reason: str
    expected_value: str | None = None
    expected_note: str | None = None
    evidence: list[str] = field(default_factory=list)
    draft_to: str | None = None
    draft_text: str | None = None
    detail: dict = field(default_factory=dict)


def registered_cis_rate(pack: Path) -> tuple[Decimal, str | None]:
    """Read the client's CIS deduction rate from their HMRC registration letter.

    Returns (rate, source_path). Falls back to the standard 20% with no source
    if the letter is missing or unreadable.
    """
    hmrc_dir = pack / f"clients/{CLIENT}/hmrc"
    for p in sorted(hmrc_dir.glob("HMRC_CIS_Registration_*.pdf")) if hmrc_dir.exists() else []:
        try:
            m = re.search(r"standard rate of (\d+)%", pdf_text(p))
        except Exception as e:
            print(f"warning: could not parse {p.name}: {e}", file=sys.stderr)
            continue
        if m:
            return Decimal(m.group(1)) / 100, str(p.relative_to(pack))
    return CIS_RATE, None


def expected_net(inv: Invoice, rate: Decimal = CIS_RATE) -> tuple[Decimal, str]:
    """Step 2: expected payment = invoice total minus CIS on the labour element."""
    labour = inv.cis_labour or Decimal("0")
    net = (inv.total - rate * labour).quantize(PENNY, ROUND_HALF_UP)
    return net, f"£{inv.total:,.2f} - {rate * 100:.0f}% x £{labour:,.2f} labour = £{net:,.2f} (estimate)"


def tax_month_end(day: date) -> date:
    """CIS tax months run from the 6th to the 5th."""
    if day.day <= 5:
        return day.replace(day=5)
    nxt = (day.replace(day=1) + timedelta(days=32)).replace(day=5)
    return nxt


def find_gaps(invoices, statements, bank, receipts, trade_dates,
              cis_rate: Decimal = CIS_RATE) -> list[Item]:
    items: list[Item] = []
    credits = [b for b in bank if b.amount > 0]

    # Rule 1: contractor invoices past their due date with no main-bank credit quoting the reference.
    for name, short in CONTRACTORS.items():
        unpaid = []
        for inv in invoices:
            if inv.customer != name or inv.cis_labour is None:
                continue
            if inv.due and inv.due >= AS_OF:
                continue
            if not any(inv.ref in c.description for c in credits):
                unpaid.append(inv)
        if unpaid:
            last_paid = max((c.date for c in credits if short.split()[0].upper() in c.description.upper()), default=None)
            total_expected = sum(expected_net(i, cis_rate)[0] for i in unpaid)
            items.append(Item(
                id=f"{CLIENT}:{short.lower().replace(' & ', '-')}:unpaid",
                client=CLIENT,
                title=f"{short}: {len(unpaid)} invoices with no payment in the main account",
                status="open",
                reason=f"No {short} credit in the Foundry account after {last_paid:%d/%m/%Y}." if last_paid else "No credits found.",
                expected_value=f"{total_expected:.2f}",
                expected_note="; ".join(f"{i.ref}: {expected_net(i, cis_rate)[1]}" for i in unpaid),
                evidence=[i.source for i in unpaid],
                draft_to=short,
                draft_text=f"Could you confirm payment of invoices {', '.join(i.ref for i in unpaid)}?",
                detail={"invoices": [{"ref": i.ref, "date": i.date.isoformat(), "total": f"{i.total:.2f}",
                                      "cis_labour": f"{i.cis_labour:.2f}", "expected_net": f"{expected_net(i, cis_rate)[0]:.2f}"}
                                     for i in unpaid]},
            ))

    # Rule 2: material card payments with no receipt and no trade-statement line on that date.
    for b in bank:
        if b.amount < 0 and "CARD" in b.description and -b.amount >= CARD_MATERIALITY:
            if b.date not in receipts and b.date not in trade_dates:
                items.append(Item(
                    id=f"{CLIENT}:card:{b.id}", client=CLIENT,
                    title=f"£{-b.amount:,.2f} card payment on {b.date:%d/%m/%Y} with no receipt",
                    status="open",
                    reason=f"{b.description}: no receipt file and no trade-account line for this date.",
                    evidence=[b.source], draft_to="Sam",
                    draft_text=f"What was the £{-b.amount:,.2f} at {b.description.split('CARD 2345 ')[-1].title()} on {b.date.day} {b.date:%B} for? A photo of the receipt would close it.",
                ))

    # Rule 3: tax months with contractor payments but no CIS statement, once the 19th has passed.
    held = {(s.contractor, s.tax_month_end) for s in statements}
    for name, short in CONTRACTORS.items():
        key = short.split()[0].upper()
        months = {}
        for c in credits:
            if key in c.description.upper():
                months.setdefault(tax_month_end(c.date), []).append(c)
        for month_end, pays in sorted(months.items()):
            due = month_end.replace(day=19)
            if (short, month_end) not in held and due < AS_OF:
                items.append(Item(
                    id=f"{CLIENT}:cis:{short.lower().replace(' & ', '-')}:{month_end:%Y-%m}", client=CLIENT,
                    title=f"{short} CIS statement for the month ended {month_end:%d/%m/%Y} is missing",
                    status="open",
                    reason=f"{len(pays)} payment(s) in that tax month; statement was due by {due:%d/%m/%Y}.",
                    evidence=[p.source for p in pays], draft_to="Sam",
                    draft_text=f"Could you forward {short}'s CIS statement for the month to {month_end.day} {month_end:%B}? It's the PDF they send around the 10th to 19th.",
                ))
    return items


def challenge(items: list[Item], statements: list[CisStatement], bank: list[BankLine]) -> list[Item]:
    """Step 3: before chasing a contractor, look for evidence the money was paid somewhere else."""
    credit_text = " ".join(b.description for b in bank if b.amount > 0)
    for item in items:
        if not item.id.endswith(":unpaid"):
            continue
        refs = [i["ref"] for i in item.detail.get("invoices", [])]
        hits = [(s, l) for s in statements for l in s.lines
                if l.ref in refs and l.pay_date and l.ref not in credit_text]
        if hits:
            s, l = hits[0]
            expected = {r["ref"]: Decimal(r["expected_net"])
                        for r in item.detail.get("invoices", [])}
            amount_note = ""
            if l.net_paid is not None and l.ref in expected:
                if l.net_paid == expected[l.ref]:
                    amount_note = (f" at £{l.net_paid:,.2f} - exactly the "
                                   f"{CIS_RATE * 100:.0f}% net we expected")
                else:
                    amount_note = (f" at £{l.net_paid:,.2f} against the "
                                   f"£{expected[l.ref]:,.2f} we expected")
            item.status = "challenged"
            item.reason += (f" Challenge: {s.contractor}'s CIS statement for the month ended "
                            f"{s.tax_month_end:%d/%m/%Y} shows {l.ref} paid on {l.pay_date:%d/%m/%Y}"
                            f"{amount_note}, but it is not in the Foundry account."
                            f" The money was probably paid into another account.")
            item.evidence.append(s.source)
            item.detail["withdrawn_draft"] = {"to": item.draft_to, "text": item.draft_text}
            item.draft_to = "Sam"
            item.draft_text = (f"Hi Sam, {s.contractor} says it paid {l.ref} on {l.pay_date.day} {l.pay_date:%B}, but we can't see it "
                               f"in your Foundry account. Which account does {s.contractor} pay into now? "
                               f"Could you send us that statement?")
    return items


def run(pack: Path) -> list[Item]:
    invoices = read_invoices(pack)
    statements = read_cis_statements(pack)
    bank = read_main_bank(pack)
    rate, rate_source = registered_cis_rate(pack)
    items = find_gaps(invoices, statements, bank, receipt_dates(pack),
                      trade_statement_dates(pack), rate)
    if rate_source:
        for it in items:
            it.detail["cis_rate_source"] = rate_source
            if it.id.endswith(":unpaid"):
                it.evidence.append(rate_source)
    return challenge(items, statements, bank)


if __name__ == "__main__":
    pack_root = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(json.dumps([asdict(i) for i in run(pack_root)], indent=2, default=str))
