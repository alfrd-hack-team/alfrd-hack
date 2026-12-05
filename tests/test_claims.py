"""Unit tests for chase/claims.py: transcript -> structured claims.

These rules are the deterministic contract the checker depends on: same
reply in, same claims out.
"""
import pytest

from conftest import PACK
from chase.claims import Claim, any_all_paid, claims_cover, parse_claims, to_json

REAL_TRANSCRIPT = (PACK / "this-week/hughes/transcripts"
                   / "00000026-AUDIO-2026-12-02-21-47-10.txt")


# ------------------------------------------------------------- subject keywords

@pytest.mark.parametrize("line,expected", [
    ("Brixmoor paid everything, all of it.", {"brixmoor"}),
    ("Calloway sent the statement.", {"calloway"}),
    ("The Trademill one, that was tiles.", {"trademill"}),
    ("the two hundred and twelve was tiles and adhesive", {"trademill"}),
    ("it cost 212 for the bathroom in Norbury", {"trademill"}),
    ("they pay into my other account now", {"account"}),
    ("Brixmoor pay into my other account", {"brixmoor", "account"}),
    ("I use my account for groceries", set()),   # bare "account" is not a claim
])
def test_subjects(line, expected):
    out = parse_claims(line)
    if not expected:
        assert out == []
        return
    assert set(out[0].subjects) == expected


# ------------------------------------------------------------- flags

@pytest.mark.parametrize("phrase", [
    "Brixmoor paid everything, all of it",
    "It's all paid",
    "everything's been paid",
    "Brixmoor paid them all",
])
def test_all_paid_flag(phrase):
    out = parse_claims(phrase + ".")
    assert out and all(c.all_paid for c in out)


@pytest.mark.parametrize("phrase", [
    "I'll send you that statement",
    "I will send it tonight",
    "I can send that over",
    "I'll forward it",
])
def test_will_send_flag(phrase):
    out = parse_claims(phrase + ".")
    assert out and all(c.will_send for c in out)


def test_noise_sentences_produce_no_claims():
    assert parse_claims(
        "Right, I'm nearly home. Speak tomorrow. Cheers.") == []


def test_multiple_sentences_become_separate_claims():
    out = parse_claims(
        "Brixmoor pay into my other account now. "
        "The Trademill one was tiles and adhesive. Speak tomorrow.")
    assert len(out) == 2
    assert out[0].subjects == ["brixmoor", "account"]
    assert out[1].subjects == ["trademill"]


# ------------------------------------------------------------- helpers

def test_any_all_paid_is_scoped_to_subject():
    cs = parse_claims("Brixmoor paid everything, all of it.")
    assert any_all_paid(cs, "brixmoor")
    assert not any_all_paid(cs, "calloway")


def test_claims_cover():
    cs = parse_claims("The Trademill one was tiles.")
    assert claims_cover(cs, "trademill")
    assert not claims_cover(cs, "brixmoor")


def test_to_json_round_trips_into_claim():
    """The checker rebuilds Claim objects from the stored JSON - keep the
    dataclass fields and the JSON keys aligned."""
    cs = parse_claims("Brixmoor pay into my other account now. I'll send it.")
    restored = [Claim(**c) for c in to_json(cs)]
    assert restored == cs


# ------------------------------------------------------------- real pack reply

def test_real_transcript_claims():
    """Sam's actual voice note: the claims the demo depends on."""
    text = REAL_TRANSCRIPT.read_text()
    cs = parse_claims(text)
    subjects = set().union(*(c.subjects for c in cs))
    assert {"brixmoor", "account", "trademill"} <= subjects
    assert any(c.will_send for c in cs)          # "I'll send you that one"
    assert not any(c.all_paid for c in cs)        # he does not claim all paid
