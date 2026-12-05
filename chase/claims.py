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
                  "two hundred and twelve", "212"],
    "account": ["other account", "another account", "second account",
                "different account"],
}
ALL_PAID = ["paid everything", "all of it", "all paid", "paid it all",
            "paid them all", "everything's been paid", "all settled"]
WILL_SEND = ["i'll send", "i will send", "send you", "send it", "got the file",
             "send that", "forward it"]


@dataclass
class Claim:
    text: str
    subjects: list[str] = field(default_factory=list)
    all_paid: bool = False
    will_send: bool = False


def parse_claims(text: str) -> list[Claim]:
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    claims: list[Claim] = []
    for s in sentences:
        low = s.lower()
        subjects = [k for k, kws in SUBJECT_KEYWORDS.items()
                    if any(kw in low for kw in kws)]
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
