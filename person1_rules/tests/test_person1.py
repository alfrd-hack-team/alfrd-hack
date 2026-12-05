"""Ground-truth tests for steps 1 to 3. Set PACK to the pack root."""
import os
from decimal import Decimal
from pathlib import Path

import pytest

import person1_rules as r

PACK = Path(os.environ.get(
    "PACK", Path(__file__).resolve().parent.parent.parent / "keane-keith-pack-full"))


@pytest.fixture(scope="module")
def items():
    return {i.id: i for i in r.run(PACK)}


def test_expected_values():
    invoices = {i.ref: i for i in r.read_invoices(PACK)}
    expected = {"HB-0416": "1280.00", "HB-0420": "1120.00", "HB-0425": "1300.00",
                "HB-0430": "1136.00", "HB-0435": "1264.00", "HB-0440": "1104.00"}
    for ref, value in expected.items():
        assert r.expected_net(invoices[ref])[0] == Decimal(value), ref


def test_exactly_three_seed_gaps(items):
    assert set(items) == {
        "hughes:brixmoor:unpaid",
        "hughes:card:hug-bank-202610-0034",
        "hughes:cis:calloway-pike:2026-11",
    }


def test_brixmoor_unpaid_invoices(items):
    refs = [i["ref"] for i in items["hughes:brixmoor:unpaid"].detail["invoices"]]
    assert refs == ["HB-0420", "HB-0425", "HB-0430", "HB-0435", "HB-0440"]


def test_challenge_cites_hb0420(items):
    item = items["hughes:brixmoor:unpaid"]
    assert item.status == "challenged"
    assert "HB-0420 paid on 02/10/2026" in item.reason
    assert item.draft_to == "Sam"
    assert item.detail["withdrawn_draft"]["to"] == "Brixmoor"


def test_tax_month_end():
    assert r.tax_month_end(r.date(2026, 10, 23)) == r.date(2026, 11, 5)
    assert r.tax_month_end(r.date(2026, 10, 5)) == r.date(2026, 10, 5)
    assert r.tax_month_end(r.date(2026, 12, 27)) == r.date(2027, 1, 5)


def test_rerun_is_stable():
    first = [i.id for i in r.run(PACK)]
    assert first == [i.id for i in r.run(PACK)]


def _query_list_questions():
    """Read Fiona's Hughes rows from the firm query list xlsx (stdlib only)."""
    import zipfile
    import xml.etree.ElementTree as ET
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    z = zipfile.ZipFile(PACK / "firm/query-lists/Query lists Nov 2026.xlsx")
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    strings = ["".join(t.text or "" for t in si.iter(f"{ns}t")) for si in root]
    return [s for s in strings if s and ("Brixmoor" in s or "Trademill" in s
                                          or "Calloway" in s)]


def test_items_match_fionas_query_list(items):
    """The agent's gaps are the same three things Fiona actually asked about."""
    questions = _query_list_questions()
    assert len(questions) == 3
    item_ids = set(items)
    checks = [
        ("Brixmoor", "hughes:brixmoor:unpaid"),
        ("Trademill", "hughes:card:hug-bank-202610-0034"),
        ("Calloway", "hughes:cis:calloway-pike:2026-11"),
    ]
    for keyword, item_id in checks:
        assert any(keyword in q for q in questions), keyword
        assert item_id in item_ids, item_id


def test_expected_total():
    item = {i.id: i for i in r.run(PACK)}["hughes:brixmoor:unpaid"]
    assert item.expected_value == "5924.00"


def test_challenge_confirms_paid_amount(items):
    """Challenge cites the statement's paid figure matching the 20% net."""
    item = items["hughes:brixmoor:unpaid"]
    assert "1,120.00" in item.reason
    assert "20% net" in item.reason


def test_cis_rate_sourced_from_hmrc_letter():
    rate, source = r.registered_cis_rate(PACK)
    assert rate == Decimal("0.20")
    assert source.endswith("HMRC_CIS_Registration_2022-03-14.pdf")
    item = {i.id: i for i in r.run(PACK)}["hughes:brixmoor:unpaid"]
    assert source in item.evidence
