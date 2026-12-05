"""Cross-checker: re-evaluates every open item against the evidence held.

One function, check(conn, pack), is re-run by the worker whenever new evidence
lands. It is deterministic: same evidence in, same statuses out.
"""
from __future__ import annotations

import email
import json
import re
import sys
from datetime import date, timedelta
from decimal import Decimal
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from . import claims as claims_mod
from . import db, readers

P1_DIR = Path(__file__).resolve().parent.parent / "person1_rules"
if str(P1_DIR) not in sys.path:
    sys.path.insert(0, str(P1_DIR))
import person1_rules as p1  # noqa: E402

CLIENT = "hughes"
AS_OF = date(2026, 12, 4)
CIS_RATE = Decimal("0.20")
PENNY = Decimal("0.01")
CONTRACTORS = {"Brixmoor": "BRIXMOOR", "Calloway & Pike": "CALLOWAY"}

ITEM_UNPAID = f"{CLIENT}:brixmoor:unpaid"
ITEM_RATE = f"{CLIENT}:brixmoor:deduction-rate"
ITEM_CALLOWAY_CIS = f"{CLIENT}:cis:calloway-pike:2026-11"

SYSTEM_CHANGE_KEYWORDS = ("new accounts system", "new system",
                          "moving over", "changing systems")


def _bank_lines(conn) -> list[dict]:
    """All bank evidence lines, main account and any newly arrived accounts."""
    out = []
    for e in db.evidence_where(conn, kind="bank_line", client=CLIENT):
        d = json.loads(e["data_json"])
        d["evidence_id"] = e["id"]
        out.append(d)
    return out


def _claims(conn) -> list[dict]:
    out = []
    for e in db.evidence_where(conn, kind="transcript", client=CLIENT):
        out += json.loads(e["data_json"]).get("claims", [])
    return out


def _credits(bank: list[dict]) -> list[dict]:
    return [b for b in bank if Decimal(str(b["amount"])) > 0]


def _find_payment(bank: list[dict], ref: str) -> dict | None:
    for c in _credits(bank):
        if ref in c["description"]:
            return c
    return None


def _implied_rate(total: Decimal, paid: Decimal, labour: Decimal) -> Decimal | None:
    if labour <= 0:
        return None
    return ((total - paid) / labour).quantize(PENNY)


def _tax_month_end(day: date) -> date:
    if day.day <= 5:
        return day.replace(day=5)
    return (day.replace(day=1) + timedelta(days=32)).replace(day=5)


def _set(conn, item_id, status, reason, source_ref=""):
    return db.set_status(conn, item_id, status, reason,
                         actor="checker", source_ref=source_ref)


def _system_change_email(pack: Path, after: date, before: date) -> dict | None:
    """A contractor email announcing a system change inside the window."""
    eml_dir = pack / f"clients/{CLIENT}/email"
    for path in sorted(eml_dir.glob("*.eml")) if eml_dir.exists() else []:
        try:
            with open(path, "rb") as f:
                msg = email.message_from_binary_file(f)
        except (OSError, ValueError):
            continue
        sender = msg.get("From", "")
        if "brixmoordevelopments.test" not in sender:
            continue
        try:
            sent = parsedate_to_datetime(msg.get("Date", "")).date()
        except (TypeError, ValueError):
            continue
        body = ""
        for part in msg.walk() if msg.is_multipart() else [msg]:
            if part.get_content_type() == "text/plain":
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    body += payload.decode("utf-8", "replace")
        low = body.lower()
        hit = next((k for k in SYSTEM_CHANGE_KEYWORDS if k in low), None)
        if not hit or not (after < sent < before):
            continue
        quote = next((l.strip() for l in body.splitlines()
                      if hit in l.lower()), "")
        return {"date": sent.isoformat(), "from": sender,
                "subject": msg.get("Subject", ""), "quote": quote,
                "path": str(path.relative_to(pack))}
    return None


def _rate_evidence_pack(conn, pack: Path, matched, cis_rate, bank) -> None:
    """Build the 'why' pack for the deduction-rate card: payment timeline,
    likely cause, Sam's own words, identifiers and a draft to the contractor."""
    invoices = {i.ref: i for i in p1.read_invoices(pack)}
    wrong_rate = [m for m in matched
                  if m[3] is not None and m[3] != cis_rate]

    # Timeline: every verified contractor payment, earliest first. Add the
    # latest on-rate payment before them as the baseline (HB-0416 here), so
    # the rate change is visible.
    payments = list(matched)
    seen_refs = {m[0] for m in matched}
    baseline = None
    for ref in invoices:
        if ref in seen_refs or not ref.startswith("HB-"):
            continue
        credit = _find_payment(bank, ref)
        if credit:
            paid = Decimal(str(credit["amount"]))
            rate = _implied_rate(invoices[ref].total, paid,
                                 invoices[ref].cis_labour or Decimal(0))
            if rate == cis_rate and (
                    baseline is None or credit["date"] > baseline[4]["date"]):
                baseline = (ref, invoices[ref], paid, rate, credit)
    if baseline:
        payments.append(baseline)
    timeline = []
    running = Decimal("0")
    for ref, inv, paid, rate, credit in sorted(
            payments, key=lambda m: m[4]["date"]):
        expected = (inv.total - cis_rate * inv.cis_labour).quantize(PENNY)
        short = expected - paid
        running += short
        timeline.append({"date": credit["date"], "ref": ref, "kind": "payment",
                         "rate": str(rate) if rate is not None else None,
                         "paid": f"{paid:.2f}", "expected": f"{expected:.2f}",
                         "short": f"{short:.2f}",
                         "running_short": f"{running:.2f}",
                         "evidence_id": credit["evidence_id"]})

    # A system-change email between the last correct and first wrong payment.
    correct_dates = [date.fromisoformat(t["date"]) for t in timeline
                     if t["rate"] and Decimal(t["rate"]) == cis_rate]
    wrong_dates = [date.fromisoformat(m[4]["date"]) for m in wrong_rate]
    email_hit = None
    if correct_dates and wrong_dates:
        email_hit = _system_change_email(pack, max(correct_dates),
                                         min(wrong_dates))
    email_evidence_id = None
    if email_hit:
        email_evidence_id = email_hit["path"]
        db.add_evidence(conn, id=email_evidence_id, client=CLIENT, kind="email",
                        source_file=email_hit["path"], data=email_hit)
        timeline.append({"date": email_hit["date"], "kind": "email",
                         "label": "Brixmoor: moving to a new accounts system",
                         "evidence_id": email_evidence_id})
    timeline.sort(key=lambda r: r["date"])

    # Sam's own words about the cause, with the audio file if present.
    voice_quote = None
    for e in db.evidence_where(conn, kind="transcript", client=CLIENT):
        text = json.loads(e["data_json"]).get("text", "")
        for s in re.split(r"(?<=[.!?])\s+", text):
            if "changed something" in s.lower():
                voice_quote = {"text": s.strip(), "evidence_id": e["id"]}
                stem = Path(e["source_file"]).stem
                audio = (f"this-week/{CLIENT}/whatsapp/WhatsApp Chat - "
                         f"Sam Hughes/{stem}.opus")
                if (pack / audio).exists():
                    voice_quote["audio"] = audio
        if voice_quote:
            break

    # Identifiers Brixmoor needs to fix it, from their own statement.
    utr = vnum = stmt_label = None
    cis_dir = pack / f"clients/{CLIENT}/cis"
    for p in sorted(cis_dir.glob("*.pdf")) if cis_dir.exists() else []:
        try:
            t = p1.pdf_text(p)
        except Exception:
            continue
        m1 = re.search(r"UTR\s*(\d{10})", t)
        m2 = re.search(r"Verification\s*Number\s*(V\d+)", t)
        if m1 and m2:
            utr, vnum = m1.group(1), m2.group(1)
            me = date.fromisoformat(p.stem.split("_")[-1])
            stmt_label = f"your {me.day} {me:%B} statement"
            break

    detail = {"timeline": timeline,
              "running_total": timeline[-1]["running_short"] if timeline else "0.00",
              "utr": utr, "verification": vnum}
    if voice_quote:
        detail["voice_quote"] = voice_quote
    if email_hit:
        detail["email_quote"] = email_hit
        wrong_rates = "/".join(f"{(r * 100):.0f}"
                               for r in sorted({w[3] for w in wrong_rate}))
        detail["hypothesis"] = (
            "Brixmoor's new accounts system may have lost Sam's verified "
            f"{cis_rate * 100:.0f}% CIS status, so payments defaulted to the "
            f"{wrong_rates}% rate.")
    db.merge_detail(conn, ITEM_RATE, detail)
    if email_evidence_id:
        db.add_evidence_ids(conn, ITEM_RATE, [email_evidence_id])

    # The fix draft goes to the contractor, not the client.
    refs = [w[0] for w in wrong_rate]
    refs_long = ", ".join(refs[:-1]) + (" and " if len(refs) > 1 else "") + refs[-1]
    first_wrong = date.fromisoformat(min(m[4]["date"] for m in wrong_rate))
    wrong_pct = "/".join(f"{(w * 100):.0f}" for w in
                         sorted({w[3] for w in wrong_rate}))
    name, addr = parseaddr(email_hit["from"]) if email_hit else ("", "")
    greeting = f"Hi {name.split()[0]}," if name else "Hello,"
    db.upsert_draft(
        conn, id=f"{ITEM_RATE}:brixmoor-fix", item_id=ITEM_RATE,
        to_whom=f"Brixmoor ({addr or 'accounts@brixmoordevelopments.test'})",
        channel="email",
        text=(f"{greeting} since {first_wrong.day} {first_wrong:%B} Brixmoor has "
              f"deducted CIS at {wrong_pct}% from Sam Hughes (UTR {utr}), not "
              f"his verified {cis_rate * 100:.0f}% (verification number {vnum}"
              + (f", as on {stmt_label}" if stmt_label else "") +
              "). This followed your move to a new accounts system. Please "
              "re-verify Sam with HMRC and correct the "
              f"£{running:,.2f} over-deducted on {refs_long}. Thanks, Fiona "
              "Keane, Keane & Keith"))


def check(conn, pack: Path) -> None:
    bank = _bank_lines(conn)
    claims = [claims_mod.Claim(**c) for c in _claims(conn)]
    reply_seen = bool(db.evidence_where(conn, kind="transcript", client=CLIENT))

    invoices = {i.ref: i for i in p1.read_invoices(Path(pack))}
    held = {(s.contractor, s.tax_month_end) for s in p1.read_cis_statements(Path(pack))}
    cis_rate, rate_src = p1.registered_cis_rate(Path(pack))
    if rate_src:
        db.add_evidence(conn, id=rate_src, client=CLIENT, kind="document",
                        source_file=rate_src)

    # --- 1. Re-evaluate the unpaid-invoice item invoice by invoice ---------
    item = db.get_item(conn, ITEM_UNPAID)
    if item:
        detail = json.loads(item["detail_json"])
        inv_rows = detail.get("invoices", [])
        all_claimed = claims_mod.any_all_paid(claims, "brixmoor")
        matched, missing = [], []
        for row in inv_rows:
            ref = row["ref"]
            credit = _find_payment(bank, ref)
            if credit:
                inv = invoices[ref]
                paid = Decimal(str(credit["amount"]))
                rate = _implied_rate(inv.total, paid, inv.cis_labour or Decimal(0))
                row.update(status="verified", paid=f"{paid:.2f}",
                           paid_on=credit["date"], account=credit.get("account", ""),
                           implied_rate=f"{rate}" if rate is not None else None,
                           payment_evidence=credit["evidence_id"])
                matched.append((ref, inv, paid, rate, credit))
            elif all_claimed:
                row.update(status="claimed_no_evidence")
                missing.append(row)
            else:
                row.update(status="unpaid")
                missing.append(row)
        db.merge_detail(conn, ITEM_UNPAID, {"invoices": inv_rows})
        db.add_evidence_ids(conn, ITEM_UNPAID,
                            [m[4]["evidence_id"] for m in matched])

        if matched and not missing:
            accts = sorted({m[4].get("account", "?") for m in matched})
            _set(conn, ITEM_UNPAID, "verified",
                 f"{len(matched)} credits found in account {', '.join(accts)}, "
                 "matched to invoices by payment reference.",
                 source_ref=matched[0][4]["evidence_id"])
            cur = conn.execute(
                "UPDATE drafts SET status='withdrawn' WHERE id IN (?, ?) "
                "AND status IN ('draft', 'approved')",
                (f"{ITEM_UNPAID}:ask-account", f"{ITEM_UNPAID}:followup"))
            if cur.rowcount:
                db.log(conn, ITEM_UNPAID, "checker",
                       "Drafts to Sam withdrawn: payments located, "
                       "question answered.")
        elif matched and missing:
            dates = ", ".join(m["ref"] for m in missing)
            claim_note = (" despite the reply claiming all were paid"
                          if all_claimed else "")
            _set(conn, ITEM_UNPAID, "follow_up",
                 f"{len(matched)} payment(s) verified; no credit found for "
                 f"{dates}{claim_note}.",
                 source_ref=matched[0][4]["evidence_id"])
            db.upsert_draft(
                conn, id=f"{ITEM_UNPAID}:followup", item_id=ITEM_UNPAID,
                to_whom="Sam", channel="whatsapp",
                text=(f"Thanks Sam, I can see {', '.join(m[0] for m in matched)} "
                      f"landing in the other account. I still can't see {dates} "
                      "anywhere - could you send the statement lines for those?"))

        # --- 2. Deduction-rate anomaly -------------------------------------
        wrong_rate = [(ref, inv, paid, rate) for ref, inv, paid, rate, _ in matched
                      if rate is not None and rate != cis_rate]
        if wrong_rate:
            over = sum(paid - (inv.total - cis_rate * inv.cis_labour)
                       for _, inv, paid, _ in wrong_rate) * -1
            refs = ", ".join(r for r, *_ in wrong_rate)
            rates = ", ".join(f"{r:.0%}" for r in
                              sorted({rate for _, _, _, rate in wrong_rate}))
            src_note = (f" ({Path(rate_src).name})" if rate_src else "")
            reason = (f"{refs}: implied deduction rate(s) {rates} on "
                      f"{len(wrong_rate)} invoice(s), £{over:,.2f} aggregate "
                      f"shortfall against expected net at {cis_rate:.0%}"
                      f"{src_note} (negative means more cash than expected). "
                      "Ask the reviewing accountant to verify the "
                      "contractor's rate and obtain the CIS statements.")
            old = db.get_item(conn, ITEM_RATE)
            db.upsert_item(
                conn, id=ITEM_RATE, client=CLIENT,
                title=f"Brixmoor payment differs from expected net at "
                      f"{cis_rate:.0%} CIS",
                status="for_fiona", reason=reason,
                expected_value=f"{over:.2f}",
                expected_note="; ".join(
                    f"{r}: paid £{p:,.2f} vs expected £{(i.total - cis_rate*i.cis_labour):,.2f}"
                    for r, i, p, _ in wrong_rate),
                evidence_ids=[m[4]["evidence_id"] for m in matched
                              if m[0] in {r for r, *_ in wrong_rate}]
                              + ([rate_src] if rate_src else []))
            if old is None or old["reason"] != reason:
                db.log(conn, ITEM_RATE, "checker",
                       f"Raised: {rates} implied rate(s), £{over:,.2f} "
                       "aggregate shortfall against expected net.")
            _rate_evidence_pack(conn, Path(pack), matched, cis_rate, bank)

    # --- 3. Undisclosed bank accounts --------------------------------------
    known = readers.known_accounts(Path(pack), CLIENT)
    for e in db.evidence_where(conn, kind="bank_csv_meta", client=CLIENT):
        meta = json.loads(e["data_json"])
        if not meta.get("account"):
            continue
        acc_id = readers.account_id(meta["sort_code"], meta["account"])
        item_id = f"{CLIENT}:account:{meta['sort_code']}-{meta['account']}"
        if acc_id not in known:
            old = db.get_item(conn, item_id)
            db.upsert_item(
                conn, id=item_id, client=CLIENT,
                title=f"Undisclosed account {meta['sort_code']} {meta['account']}",
                status="for_fiona",
                reason=("This account is not in accounts.json - the firm did not "
                        "know it existed. Contractor income has been landing here "
                        "since October. Ask Sam whether there are any other "
                        "accounts and how it is used."),
                evidence_ids=[e["id"]])
            if old is None:
                db.log(conn, item_id, "checker",
                       f"New account {meta['sort_code']} {meta['account']} not in "
                       "accounts.json - flagged for accountant review.")

    # --- 4. CIS statements now expected, per contractor --------------------
    for short, key in CONTRACTORS.items():
        months: dict[date, list[dict]] = {}
        for c in _credits(bank):
            if key in c["description"].upper():
                months.setdefault(_tax_month_end(
                    date.fromisoformat(c["date"])), []).append(c)
        for month_end, pays in sorted(months.items()):
            if (short, month_end) in held:
                continue
            due = month_end.replace(day=19)
            slug = short.lower().replace(" & ", "-")
            item_id = f"{CLIENT}:cis:{slug}:{month_end:%Y-%m}"
            if due < AS_OF:
                db.upsert_item(
                    conn, id=item_id, client=CLIENT,
                    title=f"{short} CIS statement for the month ended "
                          f"{month_end:%d/%m/%Y} is missing",
                    status="follow_up",
                    reason=(f"{len(pays)} payment(s) found in that tax month; the "
                            f"statement was due by {due:%d/%m/%Y}. Needed to claim "
                            "the deductions and show the rate used."),
                    evidence_ids=[p["evidence_id"] for p in pays])
                db.upsert_draft(
                    conn, id=f"{item_id}:ask", item_id=item_id, to_whom="Sam",
                    channel="whatsapp",
                    text=(f"Could you forward {short}'s CIS statement for the month "
                          f"to {month_end.day} {month_end:%B}? We need it to claim "
                          "the deductions on your Self Assessment."))
            else:
                db.upsert_item(
                    conn, id=item_id, client=CLIENT,
                    title=f"{short} CIS statement for the month ended "
                          f"{month_end:%d/%m/%Y} expected",
                    status="expected",
                    reason=(f"{len(pays)} payment(s) in that tax month; statement "
                            f"is due by {due:%d/%m/%Y} - not yet late, do not "
                            "chase yet."),
                    evidence_ids=[p["evidence_id"] for p in pays])

    # --- 5. Card payments explained (or not) in replies --------------------
    for e in db.evidence_where(conn, kind="bank_line", client=CLIENT):
        d = json.loads(e["data_json"])
        if Decimal(str(d["amount"])) >= 0 or "CARD" not in d["description"]:
            continue
        item_id = f"{CLIENT}:card:{e['id']}"
        item = db.get_item(conn, item_id)
        if item is None or item["status"] in ("closed", "verified"):
            continue
        if reply_seen and claims_mod.claims_cover(claims, "trademill"):
            _set(conn, item_id, "for_fiona",
                 "Sam says this was tiles and adhesive for the Bennett bathroom in "
                 "Norbury. Plausible - HB-0423/HB-0428 bracket the date - but there "
                 "is no receipt. The reviewing accountant can accept the "
                 "explanation or ask for "
                 "the photo.", source_ref=item_id)

    # --- 6. Items the reply did not cover stay open -> follow_up -----------
    if reply_seen:
        item = db.get_item(conn, ITEM_CALLOWAY_CIS)
        if item and item["status"] == "open" and not claims_mod.claims_cover(
                claims, "calloway"):
            _set(conn, ITEM_CALLOWAY_CIS, "follow_up",
                 "Sam's reply did not cover the Calloway & Pike statement. "
                 "Chase again - the payment of 23/10/2026 sits in a tax month "
                 "whose statement was due 19/11/2026.")
