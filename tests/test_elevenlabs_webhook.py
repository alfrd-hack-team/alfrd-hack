"""Tests for the signed ElevenLabs post-call webhook receiver."""
import hashlib
import hmac
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from conftest import PACK, ROOT
from chase import checker, db, worker
from chase.elevenlabs_webhook import PATH, _handler, receive

SECRET = "whsec_test_only_secret"
AGENT = "agent_demo_sam"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "chase.db")
    worker.seed(c, PACK)
    yield c
    c.close()


def sign(raw: bytes, stamp: int | None = None) -> str:
    stamp = int(time.time()) if stamp is None else stamp
    mac = hmac.new(SECRET.encode("utf-8"), f"{stamp}.".encode("ascii") + raw,
                   hashlib.sha256).hexdigest()
    return f"t={stamp},v0={mac}"


def payload(event_type="post_call_transcription", agent_id=AGENT,
            conversation_id="conv_abc123", turns=None):
    if turns is None:
        turns = [
            {"role": "agent", "message": "Brixmoor paid everything, right?"},
            {"role": "user", "message": "Brixmoor pays my other account."},
        ]
    return json.dumps({
        "type": event_type,
        "data": {"agent_id": agent_id, "conversation_id": conversation_id,
                 "transcript": turns},
    }).encode("utf-8")


def test_good_event_imports_user_speech_only(conn, tmp_path):
    raw = payload()
    status, result = receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                             secret=SECRET, agent_id=AGENT)
    assert (status, result) == (200, "imported")

    transcripts = db.evidence_where(conn, kind="transcript",
                                    client=checker.CLIENT)
    assert len(transcripts) == 1
    text = json.loads(transcripts[0]["data_json"])["text"]
    assert "Brixmoor pays my other account." in text
    # the agent's words are not the client's claims
    assert "Brixmoor paid everything" not in text

    # no all-paid claim was extracted, so nothing is verified
    item = db.get_item(conn, checker.ITEM_UNPAID)
    rows = json.loads(item["detail_json"])["invoices"]
    assert not any(r.get("status") == "verified" for r in rows)

    # a signed retry of the same delivery is a no-op
    before = db.counts(conn)
    status, result = receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                             secret=SECRET, agent_id=AGENT)
    assert (status, result) == (200, "duplicate")
    assert db.counts(conn) == before


def test_unsigned_and_stale_deliveries_write_nothing(conn, tmp_path):
    raw = payload()
    before = db.counts(conn)
    assert receive(conn, PACK, tmp_path / "intake", raw,
                   "t=1,v0=" + "0" * 64,
                   secret=SECRET, agent_id=AGENT) == (401, "invalid_signature")
    stale = sign(raw, stamp=int(time.time()) - 7200)
    assert receive(conn, PACK, tmp_path / "intake", raw, stale,
                   secret=SECRET, agent_id=AGENT) == (401, "invalid_signature")
    assert db.counts(conn) == before


def test_wrong_agent_and_other_events_are_ignored(conn, tmp_path):
    before = db.counts(conn)
    raw = payload(agent_id="agent_someone_else")
    assert receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                   secret=SECRET, agent_id=AGENT) == (200, "ignored_agent")
    raw = payload(event_type="post_call_audio")
    assert receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                   secret=SECRET, agent_id=AGENT) == (200, "ignored_event")
    raw = payload(turns=[{"role": "agent", "message": "Hello?"}])
    assert receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                   secret=SECRET, agent_id=AGENT) == (200, "no_client_speech")
    assert db.counts(conn) == before


def test_malformed_payloads(conn, tmp_path):
    raw = b"not json"
    assert receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                   secret=SECRET, agent_id=AGENT) == (400, "invalid_payload")
    raw = payload(conversation_id="../escape")
    assert receive(conn, PACK, tmp_path / "intake", raw, sign(raw),
                   secret=SECRET, agent_id=AGENT) == (400, "invalid_payload")


def test_loopback_server_smoke(tmp_path):
    """End-to-end POST over loopback against a temp seeded db."""
    db_path = tmp_path / "chase.db"
    c = db.connect(db_path)
    worker.seed(c, PACK)
    c.close()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        _handler(db_path, PACK, tmp_path / "intake", SECRET, AGENT))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}{PATH}"
        raw = payload(conversation_id="conv_loop1")
        req = urllib.request.Request(
            url, data=raw, method="POST",
            headers={"Content-Length": str(len(raw)),
                     "ElevenLabs-Signature": sign(raw)})
        with urllib.request.urlopen(req, timeout=10) as resp:
            assert resp.status == 200
            assert json.loads(resp.read()) == {"status": "imported"}
        bad = urllib.request.Request(
            url, data=raw, method="POST",
            headers={"Content-Length": str(len(raw)),
                     "ElevenLabs-Signature": "t=1,v0=" + "0" * 64})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(bad, timeout=10)
        assert exc.value.code == 401
    finally:
        server.shutdown()
        thread.join(timeout=5)
