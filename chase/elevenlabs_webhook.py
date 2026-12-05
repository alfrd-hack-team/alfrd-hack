"""Signed ElevenLabs post-call webhook receiver (stdlib only).

ElevenLabs signs deliveries with a `ElevenLabs-Signature` header of the form
`t=<unix timestamp>,v0=<hex HMAC-SHA256>` computed over the timestamp, a
literal dot and the raw request body. Only `post_call_transcription` events
for the configured demo agent are accepted; the caller's messages are
imported as transcript evidence through the normal intake path, so the
checker still decides what (if anything) is verified.

Run: .venv/bin/python -m chase.elevenlabs_webhook --db chase.db \
     --pack ../keane-keith-pack-full --intake intake --port 8765
Requires ELEVENLABS_WEBHOOK_SECRET and ELEVENLABS_AGENT_ID in the receiver's
environment. Binds to 127.0.0.1 only - the provider needs HTTPS forwarding
to this port, not to the Streamlit app.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import json
import os
import re
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import checker, db, worker

BODY_LIMIT = 1024 * 1024
SIGNATURE_AGE = 1800
PATH = "/webhooks/elevenlabs"


def valid_signature(raw: bytes, signature: str, secret: str, *,
                    now: float) -> bool:
    parts = [part.strip().partition('=') for part in signature.split(',')]
    timestamps = [value for key, sep, value in parts if key == 't' and sep]
    if len(timestamps) != 1 or not re.fullmatch(r'[0-9]{1,12}', timestamps[0]):
        return False
    stamp = timestamps[0]
    if not secret or abs(now - int(stamp)) > SIGNATURE_AGE:
        return False
    expected = hmac.new(secret.encode('utf-8'),
                        stamp.encode('ascii') + b'.' + raw,
                        hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, value)
               for key, sep, value in parts
               if key == 'v0' and sep and re.fullmatch(r'[0-9a-f]{64}', value))


def receive(conn, pack: Path, intake: Path, raw: bytes, signature: str, *,
            secret: str, agent_id: str,
            now: float | None = None) -> tuple[int, str]:
    """Validate one signed delivery and import it via the intake path.

    Returns (HTTP status, result tag). Never raises on bad input.
    """
    if len(raw) > BODY_LIMIT:
        return 413, 'payload_too_large'
    if not valid_signature(raw, signature, secret,
                           now=time.time() if now is None else now):
        return 401, 'invalid_signature'
    try:
        event = json.loads(raw.decode('utf-8'))
    except (UnicodeError, ValueError, RecursionError):
        return 400, 'invalid_payload'
    if not isinstance(event, dict) or not isinstance(event.get('type'), str):
        return 400, 'invalid_payload'
    if event['type'] != 'post_call_transcription':
        return 200, 'ignored_event'
    data = event.get('data')
    if not isinstance(data, dict):
        return 400, 'invalid_payload'
    if not agent_id or data.get('agent_id') != agent_id:
        return 200, 'ignored_agent'
    conversation_id = data.get('conversation_id')
    turns = data.get('transcript')
    if not isinstance(conversation_id, str) \
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', conversation_id) \
            or not isinstance(turns, list):
        return 400, 'invalid_payload'
    messages = [turn['message'].strip() for turn in turns
                if isinstance(turn, dict) and turn.get('role') == 'user'
                and isinstance(turn.get('message'), str)
                and turn['message'].strip()]
    if not messages:
        return 200, 'no_client_speech'
    content = ('\n'.join(messages) + '\n').encode('utf-8', errors='replace')
    if db.get_item(conn, checker.ITEM_UNPAID) is None:
        return 503, 'case_not_seeded'
    try:
        result = worker.import_upload(conn, pack, intake,
                                      f'elevenlabs-{conversation_id}.txt',
                                      content)
    except ValueError:
        return 409, 'intake_conflict'
    except (OSError, sqlite3.Error):
        return 503, 'intake_unavailable'
    return 200, 'imported' if result == 'transcript' else result


def _handler(db_path: Path, pack: Path, intake: Path, secret: str,
             agent_id: str):
    class WebhookHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            pass  # never log request URLs, headers or bodies

        def _send(self, status: int, result: str) -> None:
            body = json.dumps({'status': result}).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if self.path != PATH:
                self._send(404, 'not_found')
                return
            self.connection.settimeout(10)
            length = self.headers.get('Content-Length')
            if length is None:
                self._send(411, 'length_required')
                return
            if len(length) > 10 or not length.isascii() or not length.isdigit():
                self._send(400, 'invalid_length')
                return
            if int(length) > BODY_LIMIT:
                self._send(413, 'payload_too_large')
                return
            try:
                raw = self.rfile.read(int(length))
            except TimeoutError:
                self._send(408, 'request_timeout')
                return
            if len(raw) != int(length):
                self._send(400, 'invalid_length')
                return
            signature = self.headers.get('ElevenLabs-Signature', '')
            now = time.time()
            # Authenticate before opening SQLite; receive() re-checks.
            if not valid_signature(raw, signature, secret, now=now):
                self._send(401, 'invalid_signature')
                return
            try:
                with contextlib.closing(db.connect(db_path)) as conn:
                    status, result = receive(conn, pack, intake, raw, signature,
                                             secret=secret, agent_id=agent_id,
                                             now=now)
            except (OSError, sqlite3.Error):
                self._send(503, 'service_unavailable')
                return
            self._send(status, result)

    return WebhookHandler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--db', type=Path, required=True)
    ap.add_argument('--pack', type=Path, required=True)
    ap.add_argument('--intake', type=Path, required=True)
    ap.add_argument('--port', type=int, default=8765)
    args = ap.parse_args()
    secret = os.environ.get('ELEVENLABS_WEBHOOK_SECRET', '')
    agent_id = os.environ.get('ELEVENLABS_AGENT_ID', '')
    if not secret:
        ap.error('ELEVENLABS_WEBHOOK_SECRET is not set in the environment.')
    if not agent_id:
        ap.error('ELEVENLABS_AGENT_ID is not set in the environment.')
    server = ThreadingHTTPServer(
        ('127.0.0.1', args.port),
        _handler(args.db, args.pack, args.intake, secret, agent_id))
    print(f'Listening on 127.0.0.1:{args.port}{PATH} (Ctrl-C to stop)',
          file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
