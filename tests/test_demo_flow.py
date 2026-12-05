"""E2E test of the exact demo flow on a scratch db.

Mirrors the video script: seed -> Sync now (voice note + bank CSV) ->
verified + decision cards -> Send to Brixmoor (recheck-gated approve) ->
voice asset present.
"""
import json, shutil, sqlite3, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "keane-keith-pack-full"

UNPAID = "hughes:brixmoor:unpaid"
RATE = "hughes:brixmoor:deduction-rate"


def test_demo_flow(tmp_path):
    db, intake = tmp_path / "chase.db", tmp_path / "intake"
    intake.mkdir()

    def worker_once():
        r = subprocess.run([sys.executable, "-m", "chase.worker",
                            "--pack", str(PACK), "--db", str(db),
                            "--intake", str(intake), "--once"],
                           cwd=ROOT, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    def items(conn):
        return {r["id"]: dict(r) for r in
                conn.execute("SELECT * FROM items").fetchall()}

    def drafts_all(conn):
        return {r["id"]: dict(r) for r in
                conn.execute("SELECT * FROM drafts").fetchall()}

    # Step 1: seed (before sync)
    worker_once()
    conn = sqlite3.connect(db); conn.row_factory = sqlite3.Row
    it = items(conn)
    assert UNPAID in it and it[UNPAID]["status"] != "verified"
    assert RATE not in it

    # Step 2: Sync now (voice note transcript + bank statement)
    for src in [
        PACK / "this-week/hughes/transcripts/00000026-AUDIO-2026-12-02-21-47-10.txt",
        PACK / "this-week/hughes/bank/Statement_2026-09-01_2026-11-30.csv",
    ]:
        shutil.copy(src, intake / src.name)
    worker_once()

    it = items(conn)
    assert it[UNPAID]["status"] == "verified"

    rate = it.get(RATE, {})
    assert rate.get("status") == "for_fiona"
    d = json.loads(rate.get("detail_json", "{}"))
    assert f"{rate.get('expected_value'):.0f}" == "578"
    tl = d.get("timeline", [])
    pays = [t for t in tl if t.get("kind") == "payment"]
    assert len(pays) == 6  # 2 baseline @20% + 4 @30%
    assert any(t.get("kind") == "email" for t in tl)
    assert d.get("hypothesis") and d.get("verification")
    assert "changed something" in json.dumps(d)

    acct_items = [v for k, v in it.items() if "account" in k]
    assert len(acct_items) == 1 and acct_items[0]["status"] == "for_fiona"
    card_items = [v for k, v in it.items() if ":card:" in k]
    assert len(card_items) == 1 and card_items[0]["status"] == "for_fiona"

    dr = drafts_all(conn)
    fix_id = f"{RATE}:brixmoor-fix"
    assert dr[fix_id]["status"] == "draft"
    assert dr[f"{UNPAID}:ask-account"]["status"] == "withdrawn"

    # Step 3: Send to Brixmoor (recheck-gated approve)
    from chase import drafts
    res = drafts.approve(conn, dict(dr[fix_id]), pack=PACK, intake=intake)
    assert res == "approved"
    assert drafts_all(conn)[fix_id]["status"] == "approved"
    ev = conn.execute("SELECT change FROM events WHERE item_id=? "
                      "ORDER BY id DESC LIMIT 1", (RATE,)).fetchone()
    assert ev and "approved" in ev[0].lower()

    # Step 4: voice asset for playback
    opus = (PACK / "this-week/hughes/whatsapp/WhatsApp Chat - Sam Hughes"
            / "00000026-AUDIO-2026-12-02-21-47-10.opus")
    assert opus.exists() and opus.stat().st_size > 1000
    assert "opus" in json.dumps(d)

    conn.close()
