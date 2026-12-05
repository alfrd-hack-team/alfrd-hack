"""Ground-truth tests for steps 1 to 3. Set PACK to the pack root."""
import os
from decimal import Decimal
from pathlib import Path

import pytest

import person1_rules as r

PACK = Path(os.environ.get("PACK", "alfrd-keane-keith-pack"))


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
