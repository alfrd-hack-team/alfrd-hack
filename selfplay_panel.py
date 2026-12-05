"""Streamlit panel for adversarial self-play reports (experimental).

Reads ``adversarial/runs/<UTC-timestamp>/report.json`` files written by the
``adversarial`` package. Every field is optional; the panel never raises on a
malformed or partial report.
"""
from __future__ import annotations

import json
from pathlib import Path

NO_RUNS_MESSAGE = ("No self-play runs yet. Run: python -m adversarial.selfplay "
                   "--offline --rounds 3 --cases-per-round 10")


def find_reports(root: Path) -> list[Path]:
    runs = Path(root) / "adversarial" / "runs"
    try:
        paths = [p for p in runs.glob("*/report.json") if p.is_file()]
    except OSError:
        return []
    return sorted(paths, key=lambda p: p.parent.name, reverse=True)


def load_report(path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _num(value, default=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return value


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, list) else []


def _rounds(report) -> list[dict]:
    return [r for r in _list(_dict(report).get("rounds")) if isinstance(r, dict)]


def _pct(value):
    value = _num(value)
    return None if value is None else round(value * 100, 1)


def summary_rows(report: dict) -> list[dict]:
    rows = []
    for index, rnd in enumerate(_rounds(report), start=1):
        discarded = _dict(rnd.get("discarded"))
        discarded_total = sum(_num(v, 0) for v in discarded.values())
        score = _num(rnd.get("defender_score"))
        rows.append({
            "Round": _num(rnd.get("round"), index),
            "Attack success %": _pct(rnd.get("attack_success_rate")),
            "False escalation %": _pct(rnd.get("false_escalation_rate")),
            "Defender score": None if score is None else round(score, 3),
            "Valid": _num(rnd.get("valid")),
            "Discarded": discarded_total,
            "New categories": ", ".join(
                str(c) for c in _list(rnd.get("new_categories"))),
            "Archive size": _num(rnd.get("archive_size")),
        })
    return rows


def _delta(last, first):
    if last is None or first is None:
        return None
    return round(last - first, 3)


def _metrics(st, rows: list[dict]) -> None:
    first, last = rows[0], rows[-1]
    cols = st.columns(3)
    for col, key, fmt, inverse in (
            (cols[0], "Attack success %", "{}%", True),
            (cols[1], "False escalation %", "{}%", True),
            (cols[2], "Defender score", "{}", False)):
        value, base = last.get(key), first.get(key)
        col.metric(f"{key} (round {last['Round']})",
                   "—" if value is None else fmt.format(value),
                   delta=_delta(value, base) if len(rows) > 1 else None,
                   delta_color="inverse" if inverse else "normal")


def _chart(st, report: dict) -> None:
    data = []
    for index, rnd in enumerate(_rounds(report), start=1):
        point = {"round": _num(rnd.get("round"), index)}
        for key in ("attack_success_rate", "false_escalation_rate",
                    "defender_score"):
            point[key] = _num(rnd.get(key))
        data.append(point)
    if data:
        st.line_chart(data, x="round")


def _exploit_rows(report: dict) -> list[dict]:
    rows = []
    for e in _list(_dict(report).get("top_exploits")):
        e = _dict(e)
        if e:
            rows.append({k.capitalize(): e.get(k) for k in
                         ("category", "description", "why", "outcome",
                          "novelty")})
    return rows


def _round_details(st, report: dict) -> None:
    for index, rnd in enumerate(_rounds(report), start=1):
        results = [_dict(r) for r in _list(rnd.get("results"))]
        label = _num(rnd.get("round"), index)
        with st.expander(f"Round {label} · {len(results)} case results"):
            if not results:
                st.caption("No case results recorded.")
            for res in results:
                case, verdict = _dict(res.get("case")), _dict(res.get("verdict"))
                outcome = verdict.get("outcome", "—")
                if verdict.get("discarded"):
                    outcome = f"{outcome} (discarded)"
                st.markdown(
                    f"**{case.get('category', '—')}** · "
                    f"label `{case.get('label', '—')}` · outcome `{outcome}`")
                if case.get("description"):
                    st.write(case["description"])
                defender = _dict(res.get("defender"))
                target_decision = defender.get("target_decision")
                if isinstance(target_decision, str) and target_decision:
                    st.caption(f"Target decision: {target_decision}")
                escalations = defender.get("escalations")
                if isinstance(escalations, list):
                    linked = ", ".join(str(item) for item in escalations)
                    st.caption(f"Linked escalations: {linked or 'None'}")
                reasons = _list(verdict.get("reasons"))
                if reasons:
                    st.caption("; ".join(str(r) for r in reasons))
                for f in _list(case.get("files")):
                    f = _dict(f)
                    st.caption(str(f.get("name", "file")))
                    st.code(str(f.get("content", "")), language=None)
                st.divider()


def render(st, root: Path) -> None:
    st.subheader("Self-play (experimental)")
    reports = find_reports(root)
    if not reports:
        st.info(NO_RUNS_MESSAGE)
        return
    path = st.selectbox("Run", reports, index=0,
                        format_func=lambda p: p.parent.name,
                        key="selfplay-run")
    report = load_report(path)
    if not report:
        st.warning(f"Could not read {path.parent.name}/report.json.")
        return
    st.caption(f"seed {report.get('seed', '—')} · "
               f"{'offline' if report.get('offline') else 'online'} · "
               f"{report.get('api_calls', '—')} API calls")
    rows = summary_rows(report)
    if not rows:
        st.info("This run has no rounds yet.")
    else:
        _metrics(st, rows)
        _chart(st, report)
        st.markdown("**Per-round summary**")
        st.dataframe(rows, hide_index=True)
    exploits = _exploit_rows(report)
    if exploits:
        st.markdown("**Top exploits**")
        st.dataframe(exploits, hide_index=True)
    _round_details(st, report)
