import json
import os

from selfplay_panel import find_reports, load_report, summary_rows

SAMPLE = {
    "seed": 7, "offline": True, "api_calls": 0,
    "rounds": [
        {"round": 1, "valid": 9, "discarded": {"format": 1, "faithfulness": 0},
         "attack_success_rate": 0.4, "false_escalation_rate": 0.2,
         "defender_score": -0.1, "new_categories": ["split_payment"],
         "archive_size": 1, "results": []},
        {"round": 2, "valid": 8, "discarded": {"format": 1, "faithfulness": 1},
         "attack_success_rate": 0.1, "false_escalation_rate": 0.05,
         "defender_score": 0.6, "new_categories": ["a", "b"],
         "archive_size": 3},
    ],
}


def write_run(root, stamp, payload):
    run = root / "adversarial" / "runs" / stamp
    run.mkdir(parents=True)
    path = run / "report.json"
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload))
    return path


def test_find_reports_newest_first(tmp_path):
    old = write_run(tmp_path, "20261201T090000Z", {})
    new = write_run(tmp_path, "20261205T120000Z", {})
    mid = write_run(tmp_path, "20261203T100000Z", {})
    os.utime(old, (2_000_000_000, 2_000_000_000))
    (tmp_path / "adversarial" / "runs" / "empty").mkdir()
    assert find_reports(tmp_path) == [new, mid, old]


def test_find_reports_missing_dir(tmp_path):
    assert find_reports(tmp_path) == []


def test_load_report_bad_json(tmp_path):
    assert load_report(write_run(tmp_path, "a", "{not json")) == {}
    assert load_report(write_run(tmp_path, "b", "[1, 2]")) == {}
    assert load_report(tmp_path / "missing.json") == {}
    assert load_report(write_run(tmp_path, "c", SAMPLE))["seed"] == 7


def test_summary_rows_sample():
    rows = summary_rows(SAMPLE)
    assert [r["Round"] for r in rows] == [1, 2]
    assert rows[0] == {
        "Round": 1, "Attack success %": 40.0, "False escalation %": 20.0,
        "Defender score": -0.1, "Valid": 9, "Discarded": 1,
        "New categories": "split_payment", "Archive size": 1,
    }
    assert rows[1]["Discarded"] == 2
    assert rows[1]["New categories"] == "a, b"


def test_summary_rows_empty_and_malformed():
    assert summary_rows({}) == []
    assert summary_rows({"rounds": None}) == []
    rows = summary_rows({"rounds": [{}, "junk", {"discarded": "x",
                                                 "attack_success_rate": "high",
                                                 "new_categories": None}]})
    assert len(rows) == 2
    assert rows[0]["Round"] == 1 and rows[0]["Attack success %"] is None
    assert rows[1]["Discarded"] == 0 and rows[1]["New categories"] == ""
