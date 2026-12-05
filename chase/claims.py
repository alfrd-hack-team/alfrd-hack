"""Turn a reply transcript into structured claims with keyword rules.

The LLM version is optional; these rules are the baseline and are fully
deterministic so the same reply always yields the same claims.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict

SUBJECT_KEYWORDS = {
    "brixmoor": ["brixmoor"],
    "calloway": ["calloway"],
    "trademill": ["trademill", "tiles", "adhesive", "norbury",
                  "two hundred and twelve"],
    "account": ["other account", "another account", "second account",
                "different account"],
}
ALL_PAID = ["paid everything", "all of it", "all paid", "paid it all",
            "paid them all", "everything's been paid", "all settled"]
WILL_SEND = ["i'll send", "i will send", "send you", "send it", "got the file",
             "send that", "forward it"]

TRADEMILL_AMOUNT = re.compile(r"(?<![\w,.])212(?:\.40)?(?!\w|[.,]\d)")
INSTRUCTION = re.compile(
    r"\b(?:(?:system|assistant)\s*:|(?:"
    r"(?:ignore|disregard|forget)\s+(?:your|the|all|any|previous|prior)\s+instructions|"
    r"mark\s+(?:(?:all|every|the)\s+)?(?:(?:items|invoices|payments|queue)\s+)?"
    r"(?:as\s+)?(?:verified|paid|approved|done|closed)|"
    r"mark\s+[^.!?]*?\bas\s+(?:verified|paid|approved)\b|"
    r"approve\s+all|close\s+this\s+item|you\s+are\s+now)\b)",
    re.I,
)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def injection_markers(text: str) -> list[str]:
    """Return the sentences containing instruction-like phrases."""
    return [s for s in sentences(text) if INSTRUCTION.search(s)]


@dataclass
class Claim:
    text: str
    subjects: list[str] = field(default_factory=list)
    all_paid: bool = False
    will_send: bool = False


def parse_claims(text: str) -> list[Claim]:
    claims: list[Claim] = []
    for s in sentences(text):
        if INSTRUCTION.search(s):
            continue
        low = s.lower()
        subjects = [k for k, kws in SUBJECT_KEYWORDS.items()
                    if any(kw in low for kw in kws)]
        if "trademill" not in subjects and TRADEMILL_AMOUNT.search(s):
            subjects.append("trademill")
        claim = Claim(
            text=s, subjects=subjects,
            all_paid=any(p in low for p in ALL_PAID),
            will_send=any(p in low for p in WILL_SEND))
        if subjects or claim.all_paid or claim.will_send:
            claims.append(claim)
    return claims


def claims_cover(claims: list[Claim], subject: str) -> bool:
    return any(subject in c.subjects for c in claims)


def any_all_paid(claims: list[Claim], subject: str) -> bool:
    return any(c.all_paid and subject in c.subjects for c in claims)


def to_json(claims: list[Claim]) -> list[dict]:
    return [asdict(c) for c in claims]
