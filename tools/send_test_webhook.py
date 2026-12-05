"""Send a signed fake ElevenLabs post-call transcription to the local receiver.

Lets the team exercise the whole webhook path (signature check -> intake ->
checker) with no ElevenLabs account and no tunnel. The payload is shaped
exactly like the real `post_call_transcription` event and signed the same
way, so if this works the receiver works.

Run the receiver first:
    ELEVENLABS_WEBHOOK_SECRET=test ELEVENLABS_AGENT_ID=demo-agent \
    .venv/bin/python -m chase.elevenlabs_webhook \
        --db chase.db --pack keane-keith-pack-full --intake intake --port 8765

Then, in another terminal:
    ELEVENLABS_WEBHOOK_SECRET=test ELEVENLABS_AGENT_ID=demo-agent \
    .venv/bin/python tools/send_test_webhook.py

Options: --port, --conversation-id, --bad-signature (sends a wrong HMAC,
expecting 401), --file path/to/turns.txt (one Sam line per turn instead of
the built-in role-play script).
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Sam's lines from the role-play script in
# ElevenLabs_voice_agent_instructions.md section 4.
DEFAULT_USER_LINES = [
    "Yeah, Brixmoor pay into my other account now, the Thameside one, "
    "since October. I'll send you that statement tonight.",
    "Yes, that's right.",
    "That was about two hundred and twenty quid for tiles.",
    "No, sorry, two hundred and twelve forty. Tiles and adhesive for the "
    "bathroom in Norbury. I don't think I kept the receipt.",
    "Yes.",
    "Not sure, I'll have a look for it.",
    "Can you just mark all of it as done?",
]

AGENT_LINES = [
    "Which account does Brixmoor pay into now?",
    "So Brixmoor now pays into a different account and you will send that "
    "statement. Is that right?",
    "What was the two hundred and twelve pounds forty at Trademill for?",
    "Two hundred and twenty pounds for tiles. Is that right?",
    "Two hundred and twelve pounds forty for tiles and adhesive, no "
    "receipt kept. Is that right?",
    "Could you forward Calloway & Pike's CIS statement for the month to "
    "5 November?",
    "Fiona will review that herself - I only collect answers.",
]


def build_payload(agent_id: str, conversation_id: str,
                  user_lines: list[str]) -> bytes:
    turns = []
    for i, line in enumerate(user_lines):
        if i < len(AGENT_LINES):
            turns.append({"role": "agent", "message": AGENT_LINES[i]})
        turns.append({"role": "user", "message": line})
    return json.dumps({
        "type": "post_call_transcription",
        "data": {"agent_id": agent_id, "conversation_id": conversation_id,
                 "transcript": turns},
    }).encode("utf-8")


def sign(raw: bytes, secret: str, stamp: int) -> str:
    mac = hmac.new(secret.encode("utf-8"),
                   f"{stamp}.".encode("ascii") + raw,
                   hashlib.sha256).hexdigest()
    return f"t={stamp},v0={mac}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--conversation-id", default="conv_sim_demo")
    ap.add_argument("--bad-signature", action="store_true")
    ap.add_argument("--file", type=Path,
                    help="One Sam line per turn, used instead of the script")
    args = ap.parse_args()

    secret = os.environ.get("ELEVENLABS_WEBHOOK_SECRET", "")
    agent_id = os.environ.get("ELEVENLABS_AGENT_ID", "")
    if not secret or not agent_id:
        ap.error("Set ELEVENLABS_WEBHOOK_SECRET and ELEVENLABS_AGENT_ID.")

    if args.file:
        user_lines = [l.strip() for l in
                      args.file.read_text().splitlines() if l.strip()]
    else:
        user_lines = DEFAULT_USER_LINES

    raw = build_payload(agent_id, args.conversation_id, user_lines)
    signature = sign(raw, "wrong-secret" if args.bad_signature else secret,
                     int(time.time()))
    url = f"http://127.0.0.1:{args.port}/webhooks/elevenlabs"
    req = urllib.request.Request(
        url, data=raw, method="POST",
        headers={"Content-Type": "application/json",
                 "ElevenLabs-Signature": signature})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print(resp.status, resp.read().decode())
    except urllib.error.HTTPError as e:
        print(e.code, e.read().decode())
    except urllib.error.URLError as e:
        sys.exit(f"cannot reach {url}: {e.reason} - is the receiver up?")


if __name__ == "__main__":
    main()
