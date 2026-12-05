"""Fixture regressions graduate from non-strict xfail to required pass."""
import json
from pathlib import Path

import pytest

from adversarial.defender import run_case
from adversarial.evaluator import score
from adversarial.oracle import Oracle
from adversarial.selfplay import load_fixture
from conftest import PACK


def fixtures():
    for path in sorted(Path(__file__).with_name("fixtures").glob("*.json")):
        status = json.loads(path.read_text(encoding="utf-8"))["status"]
        if status == "open":
            mark = pytest.mark.xfail(strict=False, reason="Unpatched checker exploit")
            yield pytest.param(path, marks=mark, id=path.stem)
        elif status == "patched":
            yield pytest.param(path, id=path.stem)
        else:
            raise ValueError(f"{path.name}: invalid fixture status {status!r}")


@pytest.mark.parametrize("path", list(fixtures()))
def test_replay(path):
    case, expected = load_fixture(path)
    oracle = Oracle(PACK)
    result = run_case(case, PACK, oracle=oracle)
    verdict = score(case, result, oracle.label(case))
    assert not result.crashed and result.decision == expected, (result, verdict)
