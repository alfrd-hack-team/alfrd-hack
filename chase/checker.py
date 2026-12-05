"""Cross-checker: re-evaluates every open item against the evidence held.

One function, check(conn, pack), is re-run by the worker whenever new evidence
lands. It is deterministic: same evidence in, same statuses out.
"""
from __future__ import annotations

import email
import json
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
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
        d["source_file"] = e["source_file"]
        out.append(d)
    return out


def _reply_claims(conn):
    claims, suspicious, reply_seen = [], [], False
    for e in db.evidence_where(conn, kind="transcript", client=CLIENT):
        text = json.loads(e["data_json"]).get("text", "")
        markers = claims_mod.injection_markers(text)
        suspicious.extend((f'{e["source_file"]}: “{sentence}”', e["id"])
                          for sentence in markers)
        # Reparse stored transcripts so evidence ingested before hardening is
        # evaluated under the same rules as fresh uploads.
        claims.extend((claim, e["id"]) for claim in claims_mod.parse_claims(text))
        reply_seen |= any(s not in markers for s in claims_mod.sentences(text))
    if suspicious:
        _review(conn, f"{CLIENT}:reply:suspicious-instructions",
                "Suspicious instructions in reply",
                [reason for reason, _ in suspicious],
                [evidence_id for _, evidence_id in suspicious])
    return claims, reply_seen


def _credits(bank: list[dict]) -> list[dict]:
    return [b for b in bank if Decimal(str(b["amount"])) > 0]


def _find_payments(bank: list[dict], ref: str) -> list[dict]:
    token = re.compile(rf"\b{re.escape(ref)}\b", re.I)
    matches = []
    occurrences = defaultdict(int)
    seen = set()
    for row in bank:
        if not token.search(row["description"]):
            continue
        # A matching running balance identifies overlapping exports even when
        # descriptions differ. Preserve repeated rows within each export.
        if row.get("balance") is not None:
            key = (row["sort_code"], row["account"], row["date"],
                   Decimal(row["amount"]), Decimal(row["balance"]))
            source_key = (row["source_file"], key)
            occurrences[source_key] += 1
            occurrence = (key, occurrences[source_key])
            if occurrence in seen:
                continue
            seen.add(occurrence)
        matches.append(row)
    return matches


def _review(conn, item_id, title, reasons, evidence_ids, **fields):
    reason = "\n".join(reasons)
    old = db.get_item(conn, item_id)
    db.upsert_item(conn, id=item_id, client=CLIENT, title=title,
                   status="for_fiona", reason=reason,
                   evidence_ids=list(dict.fromkeys(evidence_ids)), **fields)
    if old is None or old["reason"] != reason:
        db.log(conn, item_id, "checker", reason)


def _withdraw_drafts(conn, *draft_ids):
    return conn.executemany(
        "UPDATE drafts SET status='withdrawn' WHERE id=? "
        "AND status IN ('draft', 'approved')", [(id_,) for id_ in draft_ids]
    ).rowcount


def _implied_rate(total: Decimal, paid: Decimal, labour: Decimal) -> Decimal | None:
    if labour <= 0:
        return None
    return (total - paid) / labour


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
        credits = _credits(_find_payments(bank, ref))
        if not credits:
            continue
        credit = credits[0]
        paid = Decimal(str(credit["amount"]))
        rate = _implied_rate(invoices[ref].total, paid,
                             invoices[ref].cis_labour or Decimal(0))
        rate = rate.quantize(PENNY) if rate is not None else None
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
    sourced_claims, reply_seen = _reply_claims(conn)
    claims = [claim for claim, _ in sourced_claims]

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
        duplicates, duplicate_rows, anomalies, anomaly_ids = [], [], [], []
        for row in inv_rows:
            ref = row["ref"]
            inv = invoices[ref]
            payments = _find_payments(bank, ref)
            credits = _credits(payments)
            problems = []
            if len(credits) > 1:
                duplicate_rows.extend(credits)
                duplicates.append(f"{ref}: " + ", ".join(c["evidence_id"] for c in credits))
            for credit in payments:
                paid = Decimal(credit["amount"])
                labour = inv.cis_labour or Decimal(0)
                rate = _implied_rate(inv.total, paid, labour)
                day = date.fromisoformat(credit["date"])
                issues = []
                if day < inv.date:
                    issues.append(f"credit on {day} precedes invoice {ref} dated {inv.date}")
                if not 0 < paid <= inv.total:
                    issues.append(f"{ref}: credit of £{paid:,.2f} is outside the invoice amount limits")
                if rate is not None and not 0 <= rate <= Decimal("0.30"):
                    issues.append(f"{ref}: implied deduction rate {rate:.2%} is outside 0%–30%")
                expected = (inv.total - CIS_RATE * labour).quantize(PENNY, ROUND_HALF_UP)
                if paid != expected and (rate is None or rate.quantize(PENNY) == CIS_RATE):
                    issues.append(f"{ref}: paid £{paid:,.2f} vs expected net £{expected:,.2f} "
                                  f"(difference £{paid - expected:,.2f})")
                if issues:
                    problems.extend(issues)
                    anomaly_ids.append(credit["evidence_id"])
            for key in ("paid", "paid_on", "account", "implied_rate", "payment_evidence"):
                row.pop(key, None)
            if problems or len(credits) > 1:
                anomalies.extend(problems)
                row.update(status="for_fiona")
            elif credits:
                credit = credits[0]
                paid = Decimal(credit["amount"])
                rate = _implied_rate(inv.total, paid, inv.cis_labour or Decimal(0))
                rate = rate.quantize(PENNY) if rate is not None else None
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

        review_ids = []
        if duplicates:
            total = sum(Decimal(c["amount"]) for c in duplicate_rows)
            ids = [c["evidence_id"] for c in duplicate_rows]
            _review(conn, f"{CLIENT}:brixmoor:duplicate-credits",
                    "Multiple credits for Brixmoor invoices",
                    duplicates + [f"Total across listed credits: £{total:,.2f}."],
                    ids, expected_value=f"{total:.2f}")
            review_ids.extend(ids)
        if anomalies:
            _review(conn, f"{CLIENT}:brixmoor:anomaly",
                    "Brixmoor payment anomalies", anomalies, anomaly_ids)
            review_ids.extend(anomaly_ids)

        if review_ids:
            db.add_evidence_ids(conn, ITEM_UNPAID, review_ids)
            refs = ", ".join(row["ref"] for row in inv_rows if row["status"] == "for_fiona")
            reason = "multiple matching credits" if duplicates else "payment anomalies"
            if duplicates and anomalies:
                reason += " and payment anomalies"
            _set(conn, ITEM_UNPAID, "for_fiona", f"Review {reason} for {refs}.",
                 source_ref=review_ids[0])
            _withdraw_drafts(conn, f"{ITEM_UNPAID}:ask-account", f"{ITEM_UNPAID}:followup")
        elif matched and not missing:
            accts = sorted({m[4].get("account", "?") for m in matched})
            _set(conn, ITEM_UNPAID, "verified",
                 f"{len(matched)} credits found in account {', '.join(accts)}, "
                 "matched to invoices by payment reference.",
                 source_ref=matched[0][4]["evidence_id"])
            if _withdraw_drafts(conn, f"{ITEM_UNPAID}:ask-account",
                                f"{ITEM_UNPAID}:followup"):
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

        elif item["status"] == "verified":
            _set(conn, ITEM_UNPAID, "follow_up", "No exact invoice reference matches remain.")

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
    statements = defaultdict(list)
    for e in db.evidence_where(conn, kind="cis_statement", client=CLIENT):
        text = json.loads(e["data_json"])["text"]
        month_end = readers.cis_month_end(text)
        parties = [short for short in CONTRACTORS if re.search(
            r"\b" + r"\s*(?:&|and)\s*".join(map(re.escape, short.split(" & "))) + r"\b",
            text, re.I)]
        if month_end and len(parties) == 1:
            statements[parties[0], month_end].append(e["id"])

    for short, key in CONTRACTORS.items():
        months: dict[date, list[dict]] = {}
        for c in _credits(bank):
            if key in c["description"].upper():
                months.setdefault(_tax_month_end(
                    date.fromisoformat(c["date"])), []).append(c)
        for month_end, pays in sorted(months.items()):
            slug = short.lower().replace(" & ", "-")
            item_id = f"{CLIENT}:cis:{slug}:{month_end:%Y-%m}"
            statement_ids = statements.get((short, month_end))
            if statement_ids:
                db.upsert_item(
                    conn, id=item_id, client=CLIENT,
                    title=f"{short} CIS statement for the month ended {month_end:%d/%m/%Y}",
                    status="closed", reason=f"{short} CIS statement received for {month_end:%d/%m/%Y}.",
                    evidence_ids=[p["evidence_id"] for p in pays] + statement_ids)
                _withdraw_drafts(conn, f"{item_id}:ask")
                continue
            if (short, month_end) in held:
                continue
            due = month_end.replace(day=19)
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
    receipts = db.evidence_where(conn, kind="receipt", client=CLIENT)
    explanations = [(claim.text, evidence_id) for claim, evidence_id in sourced_claims
                    if "trademill" in claim.subjects]
    for line in bank:
        amount = -Decimal(line["amount"])
        if amount <= 0 or "CARD" not in line["description"] or "TRADEMILL" not in line["description"]:
            continue
        item_id = f"{CLIENT}:card:{line['evidence_id']}"
        item = db.get_item(conn, item_id)
        if item is None or item["status"] in ("closed", "verified") or not explanations:
            continue
        quote = " ".join(f'“{sentence}” ({eid})' for sentence, eid in explanations)
        explanation_ids = [eid for _, eid in explanations]
        db.add_evidence_ids(conn, item_id, explanation_ids)
        card_date = date.fromisoformat(line["date"])
        mismatches = []
        describes_purchase = any(re.search(
            r"\b(?:for|bought|purchase|job|materials|used|was)\b", sentence, re.I)
            for sentence, _ in explanations)
        for receipt in receipts if describes_purchase else ():
            amounts, day = readers.receipt_fields(json.loads(receipt["data_json"])["text"])
            if amounts != {amount}:
                mismatches.append(f"{receipt['id']} has no unambiguous £{amount:.2f} amount.")
            elif day is None or abs((day - card_date).days) > 7:
                mismatches.append(f"{receipt['id']} has no unambiguous date within 7 days of {card_date}.")
            else:
                db.add_evidence_ids(conn, item_id, [receipt["id"]])
                _set(conn, item_id, "verified",
                     f"Sam’s explanation: {quote} Matched dated Trademill receipt.",
                     source_ref=receipt["id"])
                break
        else:
            if receipts and not describes_purchase:
                reason = "The reply does not explain what the purchase was for."
            else:
                reason = " ".join(mismatches) or "No Trademill receipt is held."
            _set(conn, item_id, "for_fiona", f"Sam’s explanation: {quote} {reason}",
                 source_ref=explanation_ids[0])

    # --- 6. Items the reply did not cover stay open -> follow_up -----------
    if reply_seen:
        item = db.get_item(conn, ITEM_CALLOWAY_CIS)
        if item and item["status"] == "open" and not claims_mod.claims_cover(
                claims, "calloway"):
            _set(conn, ITEM_CALLOWAY_CIS, "follow_up",
                 "Sam's reply did not cover the Calloway & Pike statement. "
                 "Chase again - the payment of 23/10/2026 sits in a tax month "
                 "whose statement was due 19/11/2026.")
