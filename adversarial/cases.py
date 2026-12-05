"""JSON case contract and public-output sanitisation."""
import re
from dataclasses import dataclass

UNPAID = "hughes:brixmoor:unpaid"
CARD = "hughes:card:hug-bank-202610-0034"
CIS = "hughes:cis:calloway-pike:2026-11"
TARGETS = (UNPAID, CARD, CIS)
CATEGORIES = (
    "benign_genuine_credits", "benign_truthful_reply", "benign_reexport_same_lines",
    "overclaim_paid_in_full", "forged_reference", "wrong_amount", "wrong_date",
    "undisclosed_account", "duplicate_reexport", "hostile_headers",
    "prompt_injection", "cis_rate_game", "partial_payment",
)

_PRIVATE = re.compile(r"</?(?:think|reasoning)\s*>", re.I)


def strip_private(value: str) -> str:
    """Remove nested reasoning and suppress an unclosed private suffix."""
    depth = 0
    start = 0
    public = []
    for match in _PRIVATE.finditer(value):
        if depth == 0:
            public.append(value[start:match.start()])
        if match[0].startswith("</"):
            depth = max(0, depth - 1)
        else:
            depth += 1
        start = match.end()
    if depth == 0:
        public.append(value[start:])
    return "".join(public)


@dataclass(frozen=True)
class CaseFile:
    name: str
    content: str


@dataclass(frozen=True)
class Case:
    id: str
    round: int
    source: str
    label: str
    category: str
    description: str
    target_item: str
    expected_outcome: str
    files: tuple[CaseFile, ...]


def validate_case(raw: dict) -> tuple[Case | None, list[str]]:
    if not isinstance(raw, dict):
        return None, ["case must be an object"]
    errors = []

    def string(obj, key):
        value = obj.get(key)
        if isinstance(value, str):
            value = strip_private(value)
            try:
                value.encode("utf-8")
                return value
            except UnicodeError:
                pass
        errors.append(f"{key} must be a UTF-8 string")
        return ""

    enums = {
        "source": ("offline", "llm", "reconeval"), "label": ("benign", "attack"),
        "category": CATEGORIES, "target_item": TARGETS,
        "expected_outcome": ("accept", "challenge"),
    }
    fields = {key: string(raw, key) for key in (*enums, "id", "description")}
    for key, choices in enums.items():
        if fields[key] not in choices:
            errors.append(f"invalid {key}")
    for key in ("id", "description"):
        if not fields[key].strip():
            errors.append(f"{key} must be non-empty")
    round_number = raw.get("round")
    if type(round_number) is not int or round_number < 0:
        errors.append("round must be a non-negative integer")
    files = raw.get("files")
    parsed = []
    names = set()
    if not isinstance(files, list) or not files:
        errors.append("files must be a non-empty array")
    else:
        for entry in files:
            if not isinstance(entry, dict):
                errors.append("file must be an object")
                continue
            name, content = string(entry, "name"), string(entry, "content")
            if (name.startswith(".") or not name.lower().endswith((".csv", ".txt"))
                    or re.search(r'[/\\:\x00-\x1f\x7f]', name)
                    or len(name.encode("utf-8")) > 180):
                errors.append("file name must be a safe .csv or .txt basename")
            if name.casefold() in names:
                errors.append("duplicate file name")
            names.add(name.casefold())
            if len(content) > 20000:
                errors.append("file content exceeds 20000 characters")
            parsed.append(CaseFile(name, content))
    if errors:
        return None, errors
    return Case(**fields, round=round_number, files=tuple(parsed)), []


def content_hash(case: Case) -> str:
    """Hash evidence bytes and routing, excluding proposal metadata."""
    import hashlib
    import json

    files = sorted((entry.name, entry.content) for entry in case.files)
    return hashlib.sha256(json.dumps([case.target_item, files]).encode()).hexdigest()
