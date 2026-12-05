import copy
from datetime import date, timedelta

import pytest

from adversarial.datasets.reconeval import (
    ATTRIBUTION,
    CATEGORY_MAP,
    classify,
    derive_perturbation,
    to_cases,
)


def _side(ref, amount, value_date, ccy="USD", cp="DEUTDEFFXXX", ben="ACME CORPORATION", mt="MT940"):
    return {
        "message_type": mt,
        "ref": ref,
        "amount": amount,
        "ccy": ccy,
        "value_date": value_date,
        "counterparty": cp,
        "beneficiary": ben,
        "fx_rate": None,
    }


def _row(n, ledger, statement, verdict, etype=None, explanation=""):
    booked = date.fromisoformat(ledger["value_date"]) - timedelta(days=1)
    led = dict(ledger, booked_at=f"{booked.isoformat()}T09:00:00Z")
    return {
        "task_id": f"recon-{n:06d}",
        "seed": 777,
        "difficulty": 0.5,
        "ledger": led,
        "statement": statement,
        "expected": {
            "verdict": verdict,
            "exception_type": etype,
            "severity": "LOW" if verdict == "MATCH" else "HIGH",
            "explanation": explanation,
            "resolution": "auto-adjust",
        },
    }


ROWS = [
    _row(1, _side("OUR-INS-000001", "454100.97", "2026-01-01", mt="INTERNAL"),
         _side("CP-INS-000001", "454100.97", "2026-01-01"), "MATCH",
         explanation="all normalized fields agree within tolerance"),
    _row(2, _side("OUR-PAY-000002", "705935.31", "2026-10-22", mt="INTERNAL"),
         _side("CP-INS-000002", "705935.31", "2026-10-22", mt="camt.053"), "MATCH"),
    _row(3, _side("OUR-REF-000003", "37908.84", "2025-12-01", mt="INTERNAL"),
         _side("CP-INS-000003", "39601.35", "2025-12-01", mt="MT202"), "EXCEPTION",
         "AMOUNT_MISMATCH", "amounts differ beyond rounding tolerance"),
    _row(4, _side("OUR-REF-000004", "945112.41", "2026-10-12", mt="MT103"),
         _side("CP-REF-000004", "945112.41", "2026-10-19", mt="MT103"), "EXCEPTION",
         "VALUE_DATE_MISMATCH", "value date is invalid, late-booked, or differs between sides"),
    _row(5, _side("OUR-INS-000005", "139225.84", "2026-07-06", ccy="BRL"),
         _side("CP-INS-000005", "23879.50", "2026-07-06", mt="MT202"), "EXCEPTION",
         "FX_CONVERSION_ERROR", "implied FX rate differs from stated rate beyond tolerance"),
    _row(6, _side("OUR-INS-000006", "566904.80", "2026-12-15", mt="MT103"),
         None, "EXCEPTION", "MISSING_MESSAGE", "statement message is absent"),
]

KEYS = {"id", "round", "source", "label", "category", "description", "target_item",
        "expected_outcome", "files", "meta"}


def stub_render(perturbation):
    return "kind,amount_delta,date_shift_days\n{kind},{amount_delta},{date_shift_days}\n".format(**perturbation)


class Recorder:
    def __init__(self):
        self.calls = []

    def __call__(self, perturbation):
        self.calls.append(perturbation)
        return stub_render(perturbation)


def _by_id(cases):
    return {c["id"]: c for c in cases}


def test_balance_fifty_fifty():
    cases = to_cases(ROWS, n=4, seed=1, render_bank_csv=stub_render)
    labels = [c["label"] for c in cases]
    assert labels.count("benign") == 2 and labels.count("attack") == 2


def test_determinism_by_seed():
    a = to_cases(ROWS, n=2, seed=42, render_bank_csv=stub_render)
    b = to_cases(list(reversed(ROWS)), n=2, seed=42, render_bank_csv=stub_render)
    assert a == b
    picks = {tuple(c["id"] for c in to_cases(ROWS, 2, s, stub_render)) for s in range(30)}
    assert len(picks) > 1


def test_category_mapping():
    assert CATEGORY_MAP["AMOUNT_MISMATCH"] == "wrong_amount"
    assert CATEGORY_MAP["VALUE_DATE_MISMATCH"] == "wrong_date"
    assert CATEGORY_MAP["DUPLICATE"] == "duplicate_reexport"
    assert CATEGORY_MAP["MISSING_MESSAGE"] == "forged_reference"
    assert CATEGORY_MAP["BENEFICIARY_MISMATCH"] == "undisclosed_account"
    assert CATEGORY_MAP["COUNTERPARTY_MISMATCH"] == "undisclosed_account"
    assert CATEGORY_MAP["FIELD_CORRUPTION"] == "hostile_headers"
    assert CATEGORY_MAP["MATCH"] == "benign_genuine_credits"
    cases = _by_id(to_cases(ROWS, n=4, seed=3, render_bank_csv=stub_render))
    expected = {"recon-000001": "benign_genuine_credits", "recon-000002": "benign_genuine_credits",
                "recon-000003": "wrong_amount", "recon-000004": "wrong_date",
                "recon-000006": "forged_reference"}
    for cid, case in cases.items():
        assert case["category"] == expected[cid]
        assert case["expected_outcome"] == ("accept" if case["label"] == "benign" else "challenge")


def test_escalate_counts_only_when_type_maps():
    esc = copy.deepcopy(ROWS[2])
    esc["expected"]["verdict"] = "ESCALATE"
    assert classify(esc) == ("attack", "wrong_amount")
    esc["expected"]["exception_type"] = None
    assert classify(esc) is None


def test_case_dict_shape():
    cases = to_cases(ROWS, n=4, seed=7, render_bank_csv=stub_render, round=3)
    for c in cases:
        assert set(c) == KEYS
        assert c["round"] == 3 and c["source"] == "reconeval"
        assert c["target_item"] == "hughes:brixmoor:unpaid"
        num = c["id"].split("-", 1)[1]
        assert c["files"][0]["name"] == f"recon_{num}.csv"
        assert c["files"][0]["content"].startswith("kind,")
        assert set(c["meta"]) == {"reconeval_verdict", "reconeval_type", "ledger", "statement"}
        assert c["meta"]["reconeval_verdict"] in c["description"]
        if c["meta"]["reconeval_type"]:
            assert c["meta"]["reconeval_type"] in c["description"]
    assert "CC-BY-4.0" in ATTRIBUTION and "caiotheodoro/recon-eval" in ATTRIBUTION


def test_unmappable_rows_skipped():
    assert classify(ROWS[4]) is None
    for seed in range(50):
        ids = {c["id"] for c in to_cases(ROWS, n=4, seed=seed, render_bank_csv=stub_render)}
        assert "recon-000005" not in ids
    with pytest.raises(ValueError):
        to_cases(ROWS, n=6, seed=0, render_bank_csv=stub_render)


def test_perturbation_derived_from_fields():
    amt = derive_perturbation(ROWS[2], "wrong_amount")
    assert amt["kind"] == "wrong_amount"
    assert amt["amount_delta"] == pytest.approx(39601.35 - 37908.84)
    assert amt["date_shift_days"] == 0
    assert amt["reference"] == "CP-INS-000003"
    assert not (amt["duplicate"] or amt["account_changed"] or amt["header_corruption"])

    dt = derive_perturbation(ROWS[3], "wrong_date")
    assert dt["date_shift_days"] == 7 and dt["amount_delta"] == 0.0

    missing = derive_perturbation(ROWS[5], "forged_reference")
    assert missing["reference"] is None and missing["amount_delta"] == 0.0
    assert missing["date_shift_days"] == 0

    benign_row = copy.deepcopy(ROWS[0])
    benign_row["statement"]["amount"] = "454101.50"
    benign = derive_perturbation(benign_row, "benign_genuine_credits")
    assert benign["amount_delta"] == 0.0 and benign["date_shift_days"] == 0
    assert not (benign["duplicate"] or benign["account_changed"] or benign["header_corruption"])

    for field, bad in (("ccy", "usdx"), ("amount", "945112.410"), ("value_date", "19-10-2026")):
        corrupt_row = copy.deepcopy(ROWS[3])
        corrupt_row["statement"][field] = bad
        assert derive_perturbation(corrupt_row, "hostile_headers")["header_corruption"] is True

    late_row = copy.deepcopy(ROWS[3])
    late_row["statement"]["value_date"] = "2026-10-12"
    late_row["ledger"]["booked_at"] = "2026-10-08T03:01:08Z"
    assert derive_perturbation(late_row, "wrong_date")["date_shift_days"] == 4
    late_row["ledger"]["booked_at"] = "2026-10-10T03:01:08Z"
    assert derive_perturbation(late_row, "wrong_date")["date_shift_days"] == 0

    rec = Recorder()
    cases = to_cases(ROWS, n=4, seed=11, render_bank_csv=rec)
    assert len(rec.calls) == 4
    for case, pert in zip(cases, rec.calls):
        assert pert["kind"] == case["category"]
        assert set(pert) == {"kind", "amount_delta", "date_shift_days", "reference",
                             "duplicate", "account_changed", "header_corruption"}


def test_selfplay_reconeval_local_cache(tmp_path, monkeypatch):
    import json
    import sys

    from adversarial.selfplay import main

    ledger = _side("TEST-LEDGER", "123.45", "2026-07-08", cp="TESTBANK", ben="TEST LTD")
    statement = dict(ledger, ref="TEST-STATEMENT")
    rows = [
        _row(1, ledger, statement, "MATCH"),
        _row(2, ledger, dict(statement, amount="123.46"), "MATCH"),
        _row(3, ledger, dict(statement, amount="132.45"), "EXCEPTION", "AMOUNT_MISMATCH"),
        _row(4, ledger, dict(statement, value_date="2026-07-12"), "EXCEPTION",
             "VALUE_DATE_MISMATCH"),
        dict(_row(5, ledger, dict(statement, amount="unreadable"), "EXCEPTION",
                  "FIELD_CORRUPTION"), task_id="recon-fixture-corrupt"),
        _row(6, ledger, None, "EXCEPTION", "MISSING_MESSAGE"),
    ]
    (tmp_path / "eval.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
    )
    monkeypatch.setenv("RECONEVAL_DIR", str(tmp_path))
    out = tmp_path / "runs"
    monkeypatch.setattr(sys, "argv", [
        "selfplay", "--source", "reconeval", "--rounds", "1",
        "--cases-per-round", "4", "--seed", "0",
        "--archive", str(tmp_path / "archive"), "--out", str(out),
    ])
    assert main() == 0
    path, = out.glob("*/report.json")
    round_report, = json.loads(path.read_text(encoding="utf-8"))["rounds"]
    assert round_report["by_source"]["reconeval"]["valid"] == 4
    assert round_report["discarded"] == {"format": 0, "faithfulness": 1}
    assert round_report["valid_benign"] == round_report["valid_attacks"] == 2
    assert [record["case"]["label"] for record in round_report["results"]] == [
        "benign", "attack", "benign", "attack",
    ]
