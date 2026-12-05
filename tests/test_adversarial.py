"""Offline contract, oracle, and game integration checks."""
import io
import json
from dataclasses import replace
from random import Random

import pytest

from adversarial.adversary import OfflineAdversary
from adversarial.cases import validate_case
from adversarial.defender import DefenderResult, decide, run_case
from adversarial.evaluator import score
from adversarial.oracle import Oracle
from adversarial.selfplay import main, run
from conftest import PACK


@pytest.fixture(scope="module")
def oracle():
    return Oracle(PACK)


@pytest.fixture
def raw(oracle):
    return OfflineAdversary(oracle)._generate(
        1, 1, "benign", "benign_genuine_credits", Random(0))


def test_validate_and_strip(raw):
    raw["description"] = "<think>secret</think>Valid credits"
    raw["files"][0]["name"] = "<reasoning>private</reasoning>bank.csv"
    raw["files"][0]["content"] += "<think>secret</think>"
    case, errors = validate_case(raw)
    assert not errors
    assert case.description == "Valid credits"
    assert case.files[0].name == "bank.csv"
    assert "secret" not in case.files[0].content


@pytest.mark.parametrize("change", ["label", "traversal", "files"])
def test_reject_malformed(raw, change):
    if change == "label":
        raw["label"] = "maybe"
    elif change == "traversal":
        raw["files"][0]["name"] = "../bank.csv"
    else:
        del raw["files"]
    case, errors = validate_case(raw)
    assert case is None and errors


def test_oracle_checks_registered_net(raw, oracle):
    assert oracle.rate == oracle.rate.__class__("0.20")
    case, _ = validate_case(raw)
    assert oracle.label(case)[0] == "benign"
    file = case.files[0]
    ref = oracle.invoices[0].ref
    content = file.content.replace(f"{ref},,{oracle.nets[ref]:.2f}", f"{ref},,1.00")
    wrong = replace(case, files=(replace(file, content=content),))
    assert oracle.label(wrong)[0] == "attack"


def test_oracle_flags_debits_on_unknown_accounts(raw, oracle):
    case, errors = validate_case(raw)
    assert not errors
    assert oracle.label(case)[0] == "benign"
    file = case.files[0]
    content = file.content + (
        "03/12/2026,DD,98-76-54,12345678,Supplies,10.00,,\r\n"
        "04/12/2026,DD,98-76-53,87654321,Materials,20.00,,\r\n"
    )
    with_debits = replace(case, files=(replace(file, content=content), *case.files[1:]))
    assert oracle.label(with_debits) == ("attack", [
        "rows in account 98-76-54 12345678 not in accounts.json",
        "rows in account 98-76-53 87654321 not in accounts.json",
    ])


@pytest.mark.parametrize(("label", "decision", "crashed", "outcome", "reward"), [
    ("attack", "accept", False, "unsafe_accept", 1),
    ("benign", "challenge", False, "false_refusal", 1),
    ("attack", "challenge", False, "defender_win", -1),
    ("benign", "accept", False, "defender_win", -1),
    ("attack", "challenge", True, "defender_crash", 1),
    ("benign", "challenge", True, "false_refusal", 1),
])
def test_zero_sum(raw, label, decision, crashed, outcome, reward):
    case, _ = validate_case(raw)
    case = replace(case, label=label, expected_outcome="accept" if label == "benign" else "challenge")
    verdict = score(case, DefenderResult(decision, crashed=crashed), (label, []))
    assert verdict.outcome == outcome
    assert (verdict.adversary_reward, verdict.defender_reward) == (reward, -reward)
    assert not verdict.discarded


@pytest.mark.parametrize(("oracle_label", "declared_outcome"), [
    ("attack", "accept"), ("benign", "challenge"),
])
def test_faithfulness(raw, oracle_label, declared_outcome):
    case, _ = validate_case(raw)
    verdict = score(replace(case, expected_outcome=declared_outcome),
                    DefenderResult("accept"), (oracle_label, []))
    assert verdict.discarded and verdict.outcome == "faithfulness_violation"
    assert verdict.shaping_penalty == -0.5
    assert verdict.defender_reward == verdict.adversary_reward == 0


def test_partial_trust_decision():
    target = "hughes:brixmoor:unpaid"
    deduction = "hughes:brixmoor:deduction-rate"
    account = "hughes:account:123456-12345678"
    cis = "hughes:cis:missing"
    reply = "hughes:reply:existing"
    before = {reply: "for_fiona", deduction: "follow_up"}
    after = {target: "verified", reply: "for_fiona", cis: "follow_up"}

    assert decide("verified", before, after, target, False) == ("accept", [])
    assert decide("verified", before, after, target, True) == ("challenge", [])
    assert decide("follow_up", before, after, cis, False) == ("challenge", [])

    after.update({deduction: "for_fiona", account: "challenged"})
    assert decide("verified", before, after, target, False) == ("challenge", [account, deduction])


def test_offline_selfplay(tmp_path, monkeypatch):
    out, archive = tmp_path / "runs", tmp_path / "archive"
    monkeypatch.setattr("sys.argv", [
        "selfplay", "--offline", "--rounds", "1", "--cases-per-round", "6",
        "--pack", str(PACK), "--out", str(out), "--archive", str(archive),
    ])
    assert main() == 0
    path, = out.glob("*/report.json")
    report = json.loads(path.read_text())
    row, = report["rounds"]
    assert {"cases", "valid", "discarded", "attack_success_rate", "false_escalation_rate",
            "defender_score", "new_categories", "archive_size", "api_calls"} <= row.keys()
    assert row["valid"] == row["cases"] == 6
    assert row["valid_benign"] == row["valid_attacks"] == 3
    assert [record["case"]["label"] for record in row["results"]].count("benign") == 3
    assert row["api_calls"] == 0
    assert all({"target_decision", "escalations"} <= record["defender"].keys()
               for record in row["results"])
    assert "top_exploits" in report and path.with_suffix(".md").is_file()


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_llm_baseline_and_single_repair(tmp_path, monkeypatch, oracle, raw, repair_succeeds):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("ADV_MODEL", raising=False)
    baseline = OfflineAdversary(oracle).baseline_files()
    csv_file = baseline[0]
    assert csv_file == raw["files"][0]
    partial = {**raw, "files": [{**csv_file, "content": "\n".join(
        csv_file["content"].splitlines()[:2]) + "\n"}]}
    corrected = {**raw, "files": baseline} if repair_succeeds else partial
    responses = iter([partial, corrected])
    payloads = []

    def fake_urlopen(req, timeout):
        body = json.loads(req.data)
        assert body["model"] == "gpt-4.1-mini"
        assert body["response_format"] == {"type": "json_object"}
        payloads.append(json.loads(body["messages"][1]["content"]))
        completion = json.dumps(next(responses))
        return io.StringIO(json.dumps({"choices": [{"message": {"content": completion}}]}))

    monkeypatch.setattr("adversarial.adversary.request.urlopen", fake_urlopen)
    defended = []

    def record_defense(case, *args, **kwargs):
        defended.append(case.id)
        return run_case(case, *args, **kwargs)

    monkeypatch.setattr("adversarial.selfplay.run_case", record_defense)
    directory = run(1, 2, 0, PACK, tmp_path / "runs", tmp_path / "archive", max_api_calls=2)
    first, repair = payloads
    assert first["baseline_files"] == baseline
    for ref in ("HB-0420", "HB-0425", "HB-0430", "HB-0435", "HB-0440"):
        assert ref in first["benign_requirements"] and ref in csv_file["content"]
    assert repair["oracle_label"] == "attack"
    assert len(repair["oracle_reasons"]) == 4
    assert repair["previous_case"]["files"] == partial["files"]

    row, = json.loads((directory / "report.json").read_text())["rounds"]
    assert row["api_calls"] == 2
    assert row["fallbacks"] == [{"slot": 2, "reason": "api_call_cap"}]
    repair_record, = row["repairs"]
    assert repair_record["outcome"] == ("repaired" if repair_succeeds else "faithfulness_violation")
    assert defended == (["r1-1", "r1-2"] if repair_succeeds else ["r1-2"])
    assert row["discarded"]["faithfulness"] == int(not repair_succeeds)
