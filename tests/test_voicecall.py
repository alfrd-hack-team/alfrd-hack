"""Offline coverage for the simulated call and signed intake path."""
import sys
from contextlib import closing

import pytest

from chase import checker, db, voicecall, worker
from chase.elevenlabs_webhook import receive
from conftest import PACK, ROOT
from test_chase import THAMESIDE_CSV, TRANSCRIPT, conn, ingest
from tools.send_test_webhook import build_payload, sign


@pytest.mark.parametrize("reply", voicecall.SIMULATED_REPLIES)
def test_simulated_call(conn, tmp_path, reply):
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    item = voicecall.pick_call_item(conn)
    assert item["id"] == checker.ITEM_RATE
    plan = voicecall.build_call_plan(conn, item)
    assert "£578.00" in item["reason"]
    assert any("£578.00" in turn for turn in plan["script"])
    before = voicecall.status_snapshot(conn)
    suspicious_item_id = "hughes:reply:suspicious-instructions"
    assert suspicious_item_id not in before
    conversation_id = f"sim-{reply}"
    intake = tmp_path / "intake"
    transcript = voicecall.SIMULATED_REPLIES[reply]
    assert voicecall.import_call_transcript(
        conn, PACK, intake, transcript, conversation_id) == "transcript"
    assert (intake / f"elevenlabs-{conversation_id}.txt").read_text() == transcript + "\n"
    after = voicecall.status_snapshot(conn)
    assert (suspicious_item_id in after) == (reply == "injection")
    assert after[checker.ITEM_RATE][0] == "for_fiona"
    assert not any(change["After"] in {"closed", "verified"}
                   and change["After"] != change["Before"]
                   for change in voicecall.diff_snapshots(before, after))


def test_signed_webhook_uses_same_intake_filename(conn, tmp_path):
    conversation_id = "sim-roundtrip"
    transcript = voicecall.SIMULATED_REPLIES["honest"]
    raw = build_payload("demo-agent", conversation_id, transcript.splitlines())
    stamp = 1_800_000_000
    secret = "fake-webhook-secret"
    webhook_intake = tmp_path / "webhook"
    assert receive(conn, PACK, webhook_intake, raw, sign(raw, secret, stamp),
                   secret=secret, agent_id="demo-agent", now=stamp) == (200, "imported")
    with closing(db.connect(tmp_path / "simulation.db")) as simulated:
        worker.seed(simulated, PACK)
        direct_intake = tmp_path / "direct"
        assert voicecall.import_call_transcript(
            simulated, PACK, direct_intake, transcript, conversation_id) == "transcript"
    filename = f"elevenlabs-{conversation_id}.txt"
    assert (webhook_intake / filename).read_bytes() == (direct_intake / filename).read_bytes()


def test_voice_tab_renders_and_ingests(conn, tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    before = db.counts(conn)
    monkeypatch.delenv("LAST_ASK_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "app.py", "--db", str(tmp_path / "chase.db"), "--pack", str(PACK),
        "--intake", str(tmp_path / "intake")])
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    at.button(key="demo-sign-in").click().run()
    at.button(key="case-hughes").click().run()
    assert not at.exception
    assert at.tabs[-1].label == "Call Sam (voice)"
    assert db.counts(conn) == before
    at.selectbox(key="voice-reply").set_value("overclaim").run()
    assert (at.text_area(key="voice-transcript-overclaim").value
            == voicecall.SIMULATED_REPLIES["overclaim"])
    at.button(key="voice-ingest").click().run()
    assert not at.exception
    assert any("No item became verified" in warning.value for warning in at.warning)
