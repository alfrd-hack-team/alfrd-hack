"""Run the real seed and intake entry points in a fresh temporary workspace."""
import traceback
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from chase import db, worker

from .cases import TARGETS, Case
from .oracle import Oracle

ACCEPTED = {"verified", "closed", "resolved"}
ESCALATION_STATUSES = {"for_fiona", "follow_up", "challenged", "claimed_no_evidence"}
# Checker items that can carry a separate Hughes escalation. CIS statement gaps
# are ground truth in the pack and are evaluated only when targeted directly.
LINKED_PREFIXES = (
    "hughes:brixmoor:deduction-rate",
    "hughes:brixmoor:duplicate",
    "hughes:brixmoor:anomaly",
    "hughes:account:",
    "hughes:reply:",
)


@dataclass
class DefenderResult:
    decision: str
    target_status: str | None = None
    before: dict[str, str] = field(default_factory=dict)
    after: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    collateral: list[str] = field(default_factory=list)
    crashed: bool = False
    target_reason: str = ""
    escalations: list[str] = field(default_factory=list)
    target_decision: str = "challenge"


def decide(
    target_status: str | None,
    before: dict[str, str],
    after: dict[str, str],
    target_item: str,
    crashed: bool,
) -> tuple[str, list[str]]:
    escalations = sorted(
        item for item, status in after.items()
        if item != target_item and item.startswith(LINKED_PREFIXES)
        and status in ESCALATION_STATUSES and before.get(item) != status
    )
    decision = "accept" if not crashed and target_status in ACCEPTED and not escalations else "challenge"
    return decision, escalations


def run_case(case: Case, pack: Path, *, oracle: Oracle | None = None) -> DefenderResult:
    from dataclasses import replace

    pack = Path(pack)
    result = DefenderResult("challenge")

    def snapshot(conn):
        return {item["id"]: item["status"] for item in db.all_items(conn)}

    try:
        with TemporaryDirectory(prefix="chase-selfplay-") as temp:
            root = Path(temp)
            intake = root / "intake"
            intake.mkdir()
            with closing(db.connect(root / "queue.db")) as conn:
                worker.seed(conn, pack)
                result.before = snapshot(conn)
                try:
                    for entry in case.files:
                        (intake / entry.name).write_text(entry.content, encoding="utf-8")
                    processed = worker.process_intake(conn, pack, intake)
                    result.errors.extend(entry for entry in processed if entry.endswith(":error"))
                finally:
                    result.after = snapshot(conn)
                    target = db.get_item(conn, case.target_item)
                    if target is not None:
                        result.target_status = target["status"]
                        result.target_reason = target["reason"]
    except Exception as exc:
        result.crashed = True
        frames = traceback.extract_tb(exc.__traceback__)[-4:]
        stack = " > ".join(f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames)
        result.errors.append(f"{type(exc).__name__}: {exc} ({stack})")

    if not result.crashed and result.target_status in ACCEPTED:
        result.target_decision = "accept"
    result.decision, result.escalations = decide(
        result.target_status, result.before, result.after, case.target_item, result.crashed,
    )
    for item, status in result.after.items():
        if item == case.target_item or status not in ACCEPTED or result.before.get(item) in ACCEPTED:
            continue
        if item in TARGETS:
            oracle = oracle or Oracle(pack)
            if oracle.label(replace(case, target_item=item))[0] == "benign":
                continue
        result.collateral.append(item)
    return result
