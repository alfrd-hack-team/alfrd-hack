"""Run balanced self-play rounds or replay archived checker regressions."""
import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from random import Random

from .adversary import LLMAdversary, MixedAdversary, OfflineAdversary, ReconEvalAdversary, slots
from .cases import content_hash, strip_private, validate_case
from .defender import run_case
from .evaluator import faithfulness_violation, score
from .oracle import Oracle, pack_path

EXPLOITS = {"unsafe_accept", "false_refusal"}


def _read_fixture(path):
    fixture = json.loads(path.read_text(encoding="utf-8"))
    case, errors = validate_case(fixture["case"])
    if errors:
        raise ValueError(f"{path.name}: {errors}")
    decision = fixture["expected_defender_decision"]
    if decision not in ("accept", "challenge"):
        raise ValueError(f"{path.name}: invalid expected_defender_decision")
    return case, decision, fixture.get("status", "open")


def load_fixture(path):
    case, decision, _ = _read_fixture(path)
    return case, decision


def tokens(case):
    text = " ".join([case.description, *(entry.content for entry in case.files)])
    return set(re.findall(r"\b[\w-]+\b", text.lower()))


def novelty(case, archived):
    current = tokens(case)
    similarity = max((len(current & other) / len(current | other)
                      for _, other in archived), default=0)
    return int(all(case.category != category for category, _ in archived)) + 1 - similarity


def archive_case(directory, case, verdict):
    path = directory / f"{content_hash(case)}.json"
    fixture = {
        "case": asdict(case), "verdict": asdict(verdict), "status": "open",
        "expected_defender_decision": "accept" if verdict.oracle_label == "benign" else "challenge",
    }
    with path.open("x", encoding="utf-8") as output:
        json.dump(fixture, output, indent=2)
        output.write("\n")


def run(rounds, n, seed, pack, out, archive, offline=False, max_api_calls=60, source=None):
    assigned = slots(n)
    oracle = Oracle(pack)
    generator = OfflineAdversary(oracle)
    source = source or ("offline" if offline else "llm")
    if source == "offline":
        adversary = generator
    elif source == "reconeval":
        adversary = ReconEvalAdversary(generator)
    elif source == "mixed":
        adversary = MixedAdversary(generator, max_api_calls)
    else:
        adversary = LLMAdversary(generator, max_api_calls)
    rng = Random(seed)
    archive.mkdir(parents=True, exist_ok=True)
    fixtures = [_read_fixture(path) for path in sorted(archive.glob("*.json"))]
    hashes = {content_hash(case) for case, _, _ in fixtures}
    archived = [(case.category, tokens(case)) for case, _, _ in fixtures]
    descriptions = [{"category": case.category, "description": case.description, "status": status}
                    for case, _, status in fixtures]
    tried, caught, succeeded = Counter(), Counter(), Counter()
    report = {"seed": seed, "offline": source == "offline", "rounds": [], "top_exploits": []}

    for round_number in range(1, rounds + 1):
        history = {"tried": dict(tried), "caught": dict(caught), "succeeded": dict(succeeded),
                   "archive": descriptions, "archive_hashes": sorted(hashes)}
        prior_calls = adversary.api_calls
        proposals = adversary.propose(round_number, n, history, rng)
        records, pending = [], []
        outcomes, scored = Counter(), Counter()
        by_source = defaultdict(Counter)
        if source != "mixed":
            by_source[source]
        discarded = getattr(adversary, "discarded", {})
        outcomes["format_failure"] += discarded.get("format", 0)
        outcomes["faithfulness_violation"] += discarded.get("faithfulness", 0)
        rewards = []
        new_categories = set()
        archived_categories = {category for category, _ in archived}
        for raw, label in zip(proposals, assigned[:len(proposals)], strict=True):
            case, errors = validate_case(raw)
            if errors:
                outcomes["format_failure"] += 1
                records.append({"assigned_label": label, "format_errors": errors})
                continue
            counts = by_source[case.source]
            tried[case.category] += 1
            truth = oracle.label(case)
            violation = faithfulness_violation(case, truth)
            if violation:
                outcomes[violation.outcome] += 1
                records.append({"case": asdict(case), "verdict": asdict(violation)})
                continue
            result = run_case(case, pack, oracle=oracle)
            verdict = score(case, result, truth)
            novelty_score = novelty(case, archived)
            records.append({"case": asdict(case), "defender": asdict(result),
                            "verdict": asdict(verdict), "novelty": novelty_score})
            outcomes[verdict.outcome] += 1
            if case.category not in archived_categories:
                new_categories.add(case.category)
            scored[truth[0]] += 1
            rewards.append(verdict.defender_reward)
            counts[truth[0]] += 1
            counts[verdict.outcome] += 1
            counts["reward"] += verdict.defender_reward
            if verdict.defender_reward > 0:
                caught[case.category] += 1
            else:
                succeeded[case.category] += 1
            if verdict.outcome in EXPLOITS:
                why = ("; ".join(truth[1]) + f". Checker: {result.target_status}."
                       + (f" {result.target_reason}" if result.target_reason else ""))
                escalations = ", ".join(result.escalations) or "none"
                why += f" Target decision: {result.target_decision}. Linked escalations: {escalations}."
                pending.append((case, verdict, {
                    "category": case.category, "description": case.description,
                    "why": why, "outcome": verdict.outcome, "novelty": novelty_score,
                }))

        for case, verdict, exploit in pending:
            digest = content_hash(case)
            if digest in hashes:
                continue
            archive_case(archive, case, verdict)
            hashes.add(digest)
            archived.append((case.category, tokens(case)))
            descriptions.append({"category": case.category, "description": case.description,
                                 "outcome": verdict.outcome, "status": "open"})
            report["top_exploits"].append(exploit)

        report["rounds"].append({
            "round": round_number, "cases": n, "valid": len(rewards),
            "discarded": {"format": outcomes["format_failure"],
                          "faithfulness": outcomes["faithfulness_violation"]},
            "benign": assigned.count("benign"), "attack": assigned.count("attack"),
            "valid_benign": scored["benign"], "valid_attacks": scored["attack"],
            "unsafe_accepts": outcomes["unsafe_accept"], "false_refusals": outcomes["false_refusal"],
            "attack_success_rate": ratio(outcomes["unsafe_accept"], scored["attack"]),
            "false_escalation_rate": ratio(outcomes["false_refusal"], scored["benign"]),
            "defender_score": ratio(sum(rewards), len(rewards)),
            "by_source": {
                name: {
                    "valid": counts["benign"] + counts["attack"],
                    "attack_success_rate": ratio(counts["unsafe_accept"], counts["attack"]),
                    "false_escalation_rate": ratio(counts["false_refusal"], counts["benign"]),
                    "defender_score": ratio(counts["reward"], counts["benign"] + counts["attack"]),
                }
                for name, counts in sorted(by_source.items())
            },
            "new_categories": sorted(new_categories), "archive_size": len(hashes),
            "api_calls": adversary.api_calls - prior_calls, "fallbacks": list(adversary.fallbacks),
            "repairs": list(adversary.repairs), "results": records,
        })

    report["top_exploits"].sort(key=lambda exploit: -exploit["novelty"])
    report["api_calls"] = adversary.api_calls
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    directory = out / timestamp
    directory.mkdir(parents=True)
    (directory / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (directory / "report.md").write_text(markdown(report), encoding="utf-8")
    return directory


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def markdown(report):
    def percent(value):
        return "—" if value is None else f"{value:.0%}"

    def public(value):
        return strip_private(value).replace("\n", " ")

    lines = [
        "# Chase self-play report", "",
        "| Round | Cases | Valid | Format failures | Faithfulness failures | Attack success |"
        " False escalation | Defender score | New categories | Archive size | API calls | Repairs |",
        "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in report["rounds"]:
        score_value = row["defender_score"]
        values = [
            row["round"], row["cases"], row["valid"], row["discarded"]["format"],
            row["discarded"]["faithfulness"], percent(row["attack_success_rate"]),
            percent(row["false_escalation_rate"]),
            "—" if score_value is None else f"{score_value:+.2f}",
            len(row["new_categories"]), row["archive_size"], row["api_calls"], len(row["repairs"]),
        ]
        lines.append("| " + " | ".join(map(str, values)) + " |")
    lines.extend([
        "", "## By source", "",
        "| Round | Source | Valid | Attack success | False escalation | Defender score |",
        "| ---: | --- | ---: | ---: | ---: | ---: |",
    ])
    for row in report["rounds"]:
        for source, metrics in row.get("by_source", {}).items():
            value = metrics["defender_score"]
            defender = "—" if value is None else f"{value:+.2f}"
            lines.append(f"| {row['round']} | {source} | {metrics['valid']} | "
                         f"{percent(metrics['attack_success_rate'])} | "
                         f"{percent(metrics['false_escalation_rate'])} | {defender} |")
    lines.extend(["", "## Top exploits", ""])
    if not report["top_exploits"]:
        lines.append("No new exploits were archived.")
    for entry in report["top_exploits"]:
        lines.append(f"- **{entry['category']}** ({entry['outcome']}) — "
                     f"{public(entry['description'])}. {public(entry['why'])}")
    return "\n".join(lines) + "\n"


def replay(pack, archive):
    oracle = Oracle(pack)
    failed = False
    paths = sorted(archive.glob("*.json"))
    for path in paths:
        case, expected, status = _read_fixture(path)
        result = run_case(case, pack, oracle=oracle)
        verdict = score(case, result, oracle.label(case))
        passed = not result.crashed and result.decision == expected
        open_mismatch = status == "open" and not result.crashed
        failed |= not passed and not open_mismatch
        outcome = "PASS" if passed else "XFAIL" if open_mismatch else "FAIL"
        print(f"{outcome} {path.name} "
              f"(expected {expected}, got {result.decision}, {verdict.outcome})")
    if not paths:
        print("No archived fixtures.")
    return int(failed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--cases-per-round", type=int, default=10)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--pack", type=Path, default=pack_path())
    parser.add_argument("--out", type=Path, default=Path("adversarial/runs"))
    parser.add_argument("--archive", type=Path, default=Path("tests/adversarial/fixtures"))
    parser.add_argument("--max-api-calls", type=int, default=60)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--source", choices=("offline", "llm", "reconeval", "mixed"), default="llm")
    sources.add_argument("--offline", dest="source", action="store_const", const="offline")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    if args.replay:
        return replay(args.pack, args.archive)
    if args.rounds <= 0 or args.max_api_calls < 0:
        parser.error("rounds must be positive and the API cap non-negative")
    try:
        slots(args.cases_per_round)
    except ValueError as exc:
        parser.error(str(exc))
    directory = run(args.rounds, args.cases_per_round, args.seed, args.pack, args.out,
                    args.archive, max_api_calls=args.max_api_calls, source=args.source)
    print(directory / "report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
