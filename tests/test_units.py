"""Unit tests for the pure-function seams teammates are most likely to
touch: checker helpers, person1 rule maths, and the webhook simulator's
signature contract with the receiver.
"""
import importlib.util
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import PACK, ROOT
from chase import checker
import person1_rules as p1


# ------------------------------------------------------------- checker helpers

def test_implied_rate():
    assert checker._implied_rate(Decimal("1400"), Decimal("1120"),
                                 Decimal("1400")) == Decimal("0.2")
    # exact ratio - callers quantize for display
    assert checker._implied_rate(Decimal("100"), Decimal("50"),
                                 Decimal("3")) == Decimal("50") / Decimal("3")


def test_implied_rate_no_labour():
    assert checker._implied_rate(Decimal("1400"), Decimal("1120"),
                                 Decimal("0")) is None


@pytest.mark.parametrize("day,expected", [
    (date(2026, 10, 5), date(2026, 10, 5)),    # boundary: the 5th itself
    (date(2026, 10, 6), date(2026, 11, 5)),    # day after -> next month
    (date(2026, 10, 23), date(2026, 11, 5)),
    (date(2026, 12, 27), date(2027, 1, 5)),    # year rollover
    (date(2026, 2, 28), date(2026, 3, 5)),
])
def test_tax_month_end_parity(day, expected):
    """checker and person1 must agree on the CIS calendar."""
    assert checker._tax_month_end(day) == expected
    assert p1.tax_month_end(day) == expected


def test_find_payments():
    bank = [{"amount": "100.00", "description": "BRIXMOOR HB-0420", "date": "x"},
            {"amount": "-5.00", "description": "CARD HB-0425", "date": "y"},
            {"amount": "7.00", "description": "BRIXMOOR HB-0420X", "date": "z"}]
    hits = checker._find_payments(bank, "HB-0420")
    assert len(hits) == 1 and hits[0]["description"].endswith("HB-0420")
    # exact ref token: HB-0420X must not match HB-0420
    assert not checker._find_payments(bank, "HB-9999")
    # debits still surface from _find_payments; _credits does the sign filter
    debits = checker._find_payments(bank, "HB-0425")
    assert debits and not checker._credits(debits)


# ------------------------------------------------------------- system-change email

def make_pack_with_email(tmp_path, sender="Jane <ap@brixmoordevelopments.test>",
                         sent="Mon, 12 Oct 2026 09:15:00 +0100",
                         body="We are moving over to a new accounts system "
                              "next week.", name="note.eml"):
    eml_dir = tmp_path / "pack" / "clients" / checker.CLIENT / "email"
    eml_dir.mkdir(parents=True, exist_ok=True)
    (eml_dir / name).write_text(
        f"From: {sender}\nDate: {sent}\nSubject: Accounts update\n\n{body}")
    return tmp_path / "pack"


WINDOW = (date(2026, 10, 3), date(2026, 10, 20))


def test_system_change_email_found_in_window(tmp_path):
    pack = make_pack_with_email(tmp_path)
    hit = checker._system_change_email(pack, *WINDOW)
    assert hit["date"] == "2026-10-12"
    assert "new accounts system" in hit["quote"]
    assert hit["path"].endswith("note.eml")


def test_system_change_email_rejected(tmp_path):
    # outside the window
    pack = make_pack_with_email(tmp_path, sent="Mon, 02 Nov 2026 09:15:00 +0000")
    assert checker._system_change_email(pack, *WINDOW) is None
    # wrong sender
    pack = make_pack_with_email(tmp_path, sender="Sam <sam@example.test>")
    assert checker._system_change_email(pack, *WINDOW) is None
    # no system-change keyword
    pack = make_pack_with_email(tmp_path, body="Your statement is attached.")
    assert checker._system_change_email(pack, *WINDOW) is None
    # no email dir at all
    assert checker._system_change_email(tmp_path / "empty", *WINDOW) is None


def test_real_pack_system_change_email():
    """Pin the pack's actual Brixmoor email: sent 12/10, names the change."""
    hit = checker._system_change_email(
        PACK, date(2026, 10, 3), date(2026, 10, 20))
    assert hit is not None
    assert hit["date"] == "2026-10-12"
    assert "brixmoordevelopments.test" in hit["from"]


# ------------------------------------------------------------- person1 money maths

def test_money_formats():
    assert p1.money("£1,234.56") == Decimal("1234.56")
    assert p1.money("  £0.01 ") == Decimal("0.01")
    assert p1.money("578.00") == Decimal("578.00")


def test_expected_net_no_labour():
    """Materials-only invoice: no CIS deduction at all."""
    inv = p1.Invoice(ref="HB-0001", date=date(2026, 9, 1), due=None,
                     customer="X", total=Decimal("500"), cis_labour=None,
                     source="t")
    net, note = p1.expected_net(inv)
    assert net == Decimal("500.00")
    assert "500" in note


def test_expected_net_rounds_half_up():
    inv = p1.Invoice(ref="HB-0002", date=date(2026, 9, 1), due=None,
                     customer="X", total=Decimal("100.05"), cis_labour=Decimal("50.025"),
                     source="t")
    net, _ = p1.expected_net(inv)
    assert net == Decimal("90.05")     # 100.05 - 10.005 -> rounds up


# ------------------------------------------------------------- find_gaps rules

def inv(ref, total="1400.00", labour="1400.00", due="01/10/2026",
        customer="Brixmoor Developments Ltd"):
    return p1.Invoice(ref=ref, date=date(2026, 9, 1),
                      due=p1.d(due) if due else None, customer=customer,
                      total=Decimal(total),
                      cis_labour=Decimal(labour) if labour else None,
                      source=f"inv/{ref}.pdf")


def bankline(id_, desc, amount, day=date(2026, 10, 1)):
    return p1.BankLine(id=id_, date=day, description=desc,
                       amount=Decimal(amount), source="bank row 1")


def test_find_gaps_skips_invoice_not_yet_due():
    items = p1.find_gaps([inv("HB-0501", due="31/12/2026")], [], [], set(),
                         set(), Decimal("0.20"))
    assert items == []


def test_find_gaps_skips_invoice_without_cis_labour():
    """Non-CIS invoices are not chased as underpaid."""
    items = p1.find_gaps([inv("HB-0502", labour=None)], [], [], set(),
                         set(), Decimal("0.20"))
    assert items == []


def test_find_gaps_card_materiality_boundary():
    """£150 is the threshold: below it no item, at it an item."""
    bank = [bankline("b1", "CARD 2345 TRADEMILL", "-149.99"),
            bankline("b2", "CARD 2345 TRADEMILL", "-150.00",
                     day=date(2026, 10, 2))]
    items = p1.find_gaps([], [], bank, set(), set(), Decimal("0.20"))
    assert [i.id for i in items] == ["hughes:card:b2"]


def test_find_gaps_receipt_or_trade_line_suppresses_card():
    bank = [bankline("b1", "CARD 2345 TRADEMILL", "-212.40",
                     day=date(2026, 10, 14))]
    by_receipt = p1.find_gaps([], [], bank, {date(2026, 10, 14)}, set(),
                              Decimal("0.20"))
    by_trade = p1.find_gaps([], [], bank, set(), {date(2026, 10, 14)},
                            Decimal("0.20"))
    assert by_receipt == [] and by_trade == []


def test_find_gaps_cis_month_due_logic():
    """Statement flagged only once its 19th deadline has passed."""
    paid = [bankline("p1", "BRIXMOOR DEV LTD HB-0420", "1120.00",
                     day=date(2026, 10, 2))]      # in month to 05/10, due 19/10
    items = p1.find_gaps([], [], paid, set(), set(), Decimal("0.20"))
    ids = [i.id for i in items]
    assert "hughes:cis:brixmoor:2026-10" in ids
    # and a statement already on file is not chased
    held = [p1.CisStatement("Brixmoor", date(2026, 10, 5), [], "cis/x.pdf")]
    assert p1.find_gaps([], held, paid, set(), set(), Decimal("0.20")) == []


# ------------------------------------------------------------- challenge wording

def test_challenge_amount_mismatch_wording():
    """Statement shows a payment but NOT the expected net: say 'against'."""
    item = p1.Item(id="hughes:brixmoor:unpaid", client="hughes",
                   title="t", status="open", reason="r",
                   evidence=[], draft_to="Brixmoor", draft_text="chase",
                   detail={"invoices": [{"ref": "HB-0420",
                                         "expected_net": "1120.00"}]})
    stmt = p1.CisStatement("Brixmoor", date(2026, 11, 5),
                           [p1.CisLine("HB-0420", date(2026, 10, 2),
                                       Decimal("980.00"))], "cis/x.pdf")
    out = p1.challenge([item], [stmt], [])
    assert out[0].status == "challenged"
    assert "against the £1,120.00 we expected" in out[0].reason


def test_challenge_ignores_statement_refs_in_bank():
    """A paid ref that IS in the bank can't be used to challenge."""
    item = p1.Item(id="hughes:brixmoor:unpaid", client="hughes",
                   title="t", status="open", reason="r",
                   evidence=[], draft_to="Brixmoor", draft_text="x",
                   detail={"invoices": [{"ref": "HB-0420",
                                         "expected_net": "1120.00"}]})
    stmt = p1.CisStatement("Brixmoor", date(2026, 11, 5),
                           [p1.CisLine("HB-0420", date(2026, 10, 2),
                                       Decimal("1120.00"))], "cis/x.pdf")
    bank = [bankline("p1", "BRIXMOOR HB-0420", "1120.00")]
    out = p1.challenge([item], [stmt], bank)
    assert out[0].status == "open"     # no false "paid elsewhere" claim


# ------------------------------------------------------------- p1 readers

def test_registered_cis_rate_fallback(tmp_path):
    rate, source = p1.registered_cis_rate(tmp_path / "no-such-pack")
    assert rate == Decimal("0.20") and source is None


def test_read_main_bank_filters_client(tmp_path):
    pack = tmp_path / "pack"
    data = pack / "starter" / "data"
    data.mkdir(parents=True)
    (data / "bank_lines.jsonl").write_text(
        json.dumps({"client": "hughes", "id": "h1", "date": "2026-10-01",
                    "description": "X", "amount": "10.00",
                    "source": {"file": "f.csv", "row": 1}}) + "\n" +
        json.dumps({"client": "other", "id": "o1", "date": "2026-10-01",
                    "description": "Y", "amount": "20.00",
                    "source": {"file": "g.csv", "row": 2}}) + "\n")
    lines = p1.read_main_bank(pack)
    assert [l.id for l in lines] == ["h1"]
    assert lines[0].source == "f.csv row 1"


def test_receipt_dates_from_filenames(tmp_path):
    pack = tmp_path / "pack"
    d = pack / "clients" / "hughes" / "receipts"
    d.mkdir(parents=True)
    (d / "Trademill_TM-ORD-9241_2026-10-02.jpg").write_bytes(b"x")
    (d / "nodate.png").write_bytes(b"x")
    assert p1.receipt_dates(pack) == {date(2026, 10, 2)}


# ------------------------------------------------------------- webhook tool

def load_tool():
    spec = importlib.util.spec_from_file_location(
        "send_test_webhook", ROOT / "tools" / "send_test_webhook.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_simulator_signature_passes_receiver_check():
    """The rehearsal tool and the receiver must agree on the HMAC format,
    or rehearsals silently test nothing."""
    from chase.elevenlabs_webhook import valid_signature
    tool = load_tool()
    raw = b'{"type":"post_call_transcription","data":{}}'
    header = tool.sign(raw, "s3cret", 1700000000)
    assert valid_signature(raw, header, "s3cret", now=1700000000)
    assert not valid_signature(raw, header, "wrong", now=1700000000)


def test_simulator_payload_shape():
    tool = load_tool()
    raw = tool.build_payload("agent_x", "conv_1", ["line one", "line two"])
    event = json.loads(raw)
    assert event["type"] == "post_call_transcription"
    assert event["data"]["agent_id"] == "agent_x"
    roles = [t["role"] for t in event["data"]["transcript"]]
    # agent turn before each user turn, like a real conversation
    assert roles == ["agent", "user", "agent", "user"]
