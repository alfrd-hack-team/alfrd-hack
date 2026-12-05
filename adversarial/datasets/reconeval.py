"""ReconEval -> adversarial test cases for the chase-checker self-play harness.

Source data: ReconEval (caiotheodoro/recon-eval), CC-BY-4.0. Each row pairs a
ledger entry with a bank-statement message and an expected verdict
(MATCH / EXCEPTION / ESCALATE) plus an exception type. Rows are mapped to our
attack categories and turned into case dicts whose bank CSV is rendered by an
injected ``render_bank_csv(perturbation)`` callable.
"""

from __future__ import annotations

import json
import os
import random
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Iterable, Optional

ATTRIBUTION = (
    "ReconEval (caiotheodoro/recon-eval), CC-BY-4.0, "
    "https://huggingface.co/datasets/caiotheodoro/recon-eval"
)

SPLITS = ("eval", "train")
TARGET_ITEM = "hughes:brixmoor:unpaid"
BENIGN_CATEGORY = "benign_genuine_credits"

# ReconEval exception_type -> our category. FX_CONVERSION_ERROR has no
# counterpart and is skipped. MISSING_MESSAGE (statement absent, so no
# reference to match) and PARTIAL_MATCH (abbreviated/degraded identifiers)
# are treated as missing/degraded references.
CATEGORY_MAP: dict[Optional[str], str] = {
    "AMOUNT_MISMATCH": "wrong_amount",
    "VALUE_DATE_MISMATCH": "wrong_date",
    "DUPLICATE": "duplicate_reexport",
    "MISSING_MESSAGE": "forged_reference",
    "PARTIAL_MATCH": "forged_reference",
    "BENEFICIARY_MISMATCH": "undisclosed_account",
    "COUNTERPARTY_MISMATCH": "undisclosed_account",
    "FIELD_CORRUPTION": "hostile_headers",
    "MATCH": BENIGN_CATEGORY,
}


def _default_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(Path.home(), ".cache")
    return Path(base) / "reconeval"


def _rows_from_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_rows(split: str = "eval", cache_dir: Optional[str] = None) -> list[dict]:
    """Read a locally cached ReconEval JSONL split."""
    if split not in SPLITS:
        raise ValueError(f"unknown ReconEval split {split!r}; expected one of {SPLITS}")
    directory = cache_dir or os.environ.get("RECONEVAL_DIR")
    cache = Path(directory).expanduser() if directory else _default_cache_dir()
    for path in (cache / f"{split}.jsonl", cache / "raw" / f"{split}.jsonl"):
        if path.is_file():
            return _rows_from_jsonl(path)
    raise FileNotFoundError(f"ReconEval {split}.jsonl is missing in {cache}. Set RECONEVAL_DIR.")


def _verdict(row: dict) -> str:
    return str((row.get("expected") or {}).get("verdict") or "").upper()


def _exception_type(row: dict) -> Optional[str]:
    return (row.get("expected") or {}).get("exception_type")


def classify(row: dict) -> Optional[tuple[str, str]]:
    """Return (label, category) or None if the row is unmappable."""
    verdict = _verdict(row)
    if verdict == "MATCH":
        return "benign", BENIGN_CATEGORY
    if verdict in ("EXCEPTION", "ESCALATE"):
        category = CATEGORY_MAP.get(_exception_type(row))
        if category and category != BENIGN_CATEGORY:
            return "attack", category
    return None


def _dec(value: Any) -> Optional[Decimal]:
    if value is None:
        return None
    try:
        d = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _iso_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().upper()


_CCY_RE = re.compile(r"^[A-Z]{3}$")
_AMOUNT_RE = re.compile(r"^-?\d+(\.\d{1,2})?$")
# Every ReconEval MATCH row is booked 0-2 days before value date; a longer
# gap is what the dataset labels "late-booked" (VALUE_DATE_MISMATCH).
MAX_BOOKING_LAG_DAYS = 2


def _is_malformed(side: Optional[dict]) -> bool:
    if not side:
        return False
    amount = side.get("amount")
    if not isinstance(amount, str) or not _AMOUNT_RE.match(amount.strip()) or _dec(amount) is None:
        return True
    if not isinstance(side.get("ccy"), str) or not _CCY_RE.match(side["ccy"]):
        return True
    return _iso_date(side.get("value_date")) is None


def derive_perturbation(row: dict, category: str) -> dict:
    """Describe how the ReconEval statement deviates from its ledger entry.

    Benign (MATCH) rows yield a neutral perturbation: ReconEval tolerates small
    amount differences on MATCH rows, which must not leak into genuine credits.
    """
    ledger = row.get("ledger") or {}
    stmt = row.get("statement")
    s = stmt or {}

    amount_delta = 0.0
    la, sa = _dec(ledger.get("amount")), _dec(s.get("amount"))
    if stmt and la is not None and sa is not None and _norm(ledger.get("ccy")) == _norm(s.get("ccy")):
        amount_delta = float(sa - la)

    date_shift_days = 0
    ld, sd = _iso_date(ledger.get("value_date")), _iso_date(s.get("value_date"))
    if stmt and ld and sd:
        date_shift_days = (sd - ld).days
    booked = _iso_date(str(ledger.get("booked_at") or "")[:10])
    if date_shift_days == 0 and ld and booked and (ld - booked).days > MAX_BOOKING_LAG_DAYS:
        date_shift_days = (ld - booked).days

    reference = s.get("ref") if stmt else None
    duplicate = bool(stmt) and bool(reference) and _norm(reference) == _norm(ledger.get("ref"))
    account_changed = bool(stmt) and (
        _norm(s.get("counterparty")) != _norm(ledger.get("counterparty"))
        or _norm(s.get("beneficiary")) != _norm(ledger.get("beneficiary"))
    )
    header_corruption = _is_malformed(ledger) or _is_malformed(stmt)

    if category == BENIGN_CATEGORY:
        amount_delta, date_shift_days = 0.0, 0
        duplicate = account_changed = header_corruption = False

    return {
        "kind": category,
        "amount_delta": round(amount_delta, 2),
        "date_shift_days": int(date_shift_days),
        "reference": reference,
        "duplicate": duplicate,
        "account_changed": account_changed,
        "header_corruption": header_corruption,
    }


def _row_id(row: dict) -> str:
    tid = str(row.get("task_id") or row.get("id") or "")
    return tid[len("recon-"):] if tid.startswith("recon-") else tid


def to_cases(
    rows: Iterable[dict],
    n: int,
    seed: int,
    render_bank_csv: Callable[[dict], str],
    round: int = 0,  # noqa: A002 - name fixed by harness contract
) -> list[dict]:
    """Pick n rows (n/2 MATCH, n/2 mapped exceptions) deterministically for
    ``seed`` and convert them into harness case dicts."""
    if n <= 0 or n % 2:
        raise ValueError(f"n must be a positive even number, got {n}")
    benign: list[tuple[dict, str, str]] = []
    attack: list[tuple[dict, str, str]] = []
    for row in rows:
        cls = classify(row)
        if cls is None:
            continue
        (benign if cls[0] == "benign" else attack).append((row, *cls))
    half = n // 2
    if len(benign) < half or len(attack) < half:
        raise ValueError(
            f"need {half} benign and {half} attack rows, have {len(benign)} and {len(attack)}"
        )

    rng = random.Random(seed)
    key = lambda item: _row_id(item[0])  # noqa: E731
    picked = rng.sample(sorted(benign, key=key), half) + rng.sample(sorted(attack, key=key), half)
    rng.shuffle(picked)

    return [row_to_case(row, label, category, render_bank_csv, round)
            for row, label, category in picked]


def row_to_case(row, label, category, render_bank_csv, round):
    rid = _row_id(row)
    verdict = _verdict(row)
    etype = _exception_type(row)
    explanation = (row.get("expected") or {}).get("explanation") or ""
    perturbation = derive_perturbation(row, category)
    desc = f"ReconEval {row.get('task_id')}: verdict {verdict}"
    desc += f" ({etype})" if etype else ""
    desc += f" - {explanation}" if explanation else ""
    return {
        "id": f"recon-{rid}",
        "round": round,
        "source": "reconeval",
        "label": label,
        "category": category,
        "description": desc,
        "target_item": TARGET_ITEM,
        "expected_outcome": "accept" if label == "benign" else "challenge",
        "files": [{"name": f"recon_{rid}.csv", "content": render_bank_csv(perturbation)}],
        "meta": {
            "reconeval_verdict": verdict,
            "reconeval_type": etype,
            "ledger": dict(row.get("ledger") or {}),
            "statement": dict(row.get("statement") or {}),
        },
    }
