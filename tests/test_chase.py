"""End-to-end tests for the chase backend (person 2 scope, plan section 7).

Run from the repo root:  .venv/bin/python -m pytest -q tests
"""
import json
import shutil
import sys
from decimal import Decimal
from pathlib import Path

import pytest

from conftest import PACK, ROOT
from chase import checker, db, drafts, readers, worker

THIS_WEEK = PACK / "this-week/hughes"
TRANSCRIPT = THIS_WEEK / "transcripts/00000026-AUDIO-2026-12-02-21-47-10.txt"
THAMESIDE_CSV = THIS_WEEK / "bank/Statement_2026-09-01_2026-11-30.csv"
OVERCLAIM = Path(__file__).parent / "sam_overclaim"


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "chase.db")
    worker.seed(c, PACK)
    yield c
    c.close()


def ingest(conn, tmp_path, *files):
    intake = tmp_path / "intake"
    intake.mkdir(exist_ok=True)
    for f in files:
        shutil.copy(f, intake / Path(f).name)
    return worker.process_intake(conn, PACK, intake)


def statuses(conn):
    return {i["id"]: i["status"] for i in db.all_items(conn)}


# ------------------------------------------------------------- seed (steps 1-3)

def test_seed_items(conn):
    s = statuses(conn)
    assert s["hughes:brixmoor:unpaid"] == "challenged"
    assert s["hughes:card:hug-bank-202610-0034"] == "open"
    assert s["hughes:cis:calloway-pike:2026-11"] == "open"


# ------------------------------------------------------------- this-week ingest

def test_second_account_ingest(conn, tmp_path):
    ingest(conn, tmp_path, THAMESIDE_CSV)
    lines = [json.loads(e["data_json"]) for e in
             db.evidence_where(conn, kind="bank_line")
             if "12-34-59" == json.loads(e["data_json"]).get("sort_code", "")]
    brix = [l for l in lines if "BRIXMOOR" in l["description"]]
    assert len(brix) == 5
    assert sum(float(l["amount"]) for l in brix) == pytest.approx(5346.00)
    assert statuses(conn)["hughes:account:12-34-59-45678123"] == "for_fiona"


def test_full_run_final_state(conn, tmp_path):
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    s = statuses(conn)
    assert s["hughes:brixmoor:unpaid"] == "verified"
    assert s["hughes:brixmoor:deduction-rate"] == "for_fiona"
    assert s["hughes:account:12-34-59-45678123"] == "for_fiona"
    assert s["hughes:card:hug-bank-202610-0034"] == "for_fiona"
    assert s["hughes:cis:calloway-pike:2026-11"] == "follow_up"
    assert s["hughes:cis:brixmoor:2026-11"] == "follow_up"
    # month to 05/12 is not due until 19/12 -> expected, not chased
    assert s["hughes:cis:brixmoor:2026-12"] == "expected"


def test_rates_and_overdeduction(conn, tmp_path):
    ingest(conn, tmp_path, THAMESIDE_CSV)
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    inv = {r["ref"]: r for r in json.loads(item["detail_json"])["invoices"]}
    assert inv["HB-0420"]["implied_rate"] == "0.20"
    for ref in ("HB-0425", "HB-0430", "HB-0435", "HB-0440"):
        assert inv[ref]["implied_rate"] == "0.30", ref
    rate_item = db.get_item(conn, "hughes:brixmoor:deduction-rate")
    assert rate_item["expected_value"] == pytest.approx(578.00)


def test_idempotent_ingest(conn, tmp_path):
    """Re-ingesting the same files must change nothing, audit log included."""
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    before = db.counts(conn)
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    after = db.counts(conn)
    assert after == before


# ------------------------------------------------------------- overclaim fixture

def test_overclaim(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "transcript_overclaim.txt",
           OVERCLAIM / "Statement_partial.csv")
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    inv = {r["ref"]: r for r in json.loads(item["detail_json"])["invoices"]}
    assert inv["HB-0420"]["status"] == "verified"
    for ref in ("HB-0425", "HB-0430", "HB-0435", "HB-0440"):
        assert inv[ref]["status"] == "claimed_no_evidence", ref
    assert item["status"] == "follow_up"
    draft = db.get_draft(conn, "hughes:brixmoor:unpaid:followup")
    assert draft is not None
    for ref in ("HB-0425", "HB-0430", "HB-0435", "HB-0440"):
        assert ref in draft["text"]


def test_partial_bank_file_does_not_invent_a_reply(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "Statement_partial.csv")
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    inv = {r["ref"]: r for r in json.loads(item["detail_json"])["invoices"]}
    assert item["status"] == "follow_up"
    assert "reply" not in item["reason"]
    assert inv["HB-0420"]["status"] == "verified"
    assert inv["HB-0425"]["status"] == "unpaid"


def test_account_found_after_partial_statement_withdraws_followup(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "Statement_partial.csv",
           OVERCLAIM / "transcript_overclaim.txt")
    assert db.get_draft(conn, "hughes:brixmoor:unpaid:followup")["status"] == "draft"
    ingest(conn, tmp_path, THAMESIDE_CSV)
    assert db.get_draft(conn, "hughes:brixmoor:unpaid:followup")["status"] == "withdrawn"


def test_bank_csv_cp1252_encoding(tmp_path):
    p = tmp_path / "bank.csv"
    p.write_bytes((
        "Transaction Date,Transaction Type,Sort Code,Account Number,"
        "Transaction Description,Debit Amount,Credit Amount,Balance\r\n"
        "01/09/2026,BGC,12-34-59,45678123,CLIENT\u2019S CREDIT,,"
        "\u00a312.30,1810.75\r\n"
    ).encode("cp1252"))
    _, lines = readers.read_format_a_csv(p)
    assert lines[0].description == "CLIENT\u2019S CREDIT"
    assert lines[0].amount == Decimal("12.30")


# ------------------------------------------------------------- draft recheck

def test_draft_withdrawn_when_item_resolves(conn, tmp_path):
    assert db.get_draft(conn, "hughes:brixmoor:unpaid:ask-account")["status"] == "draft"
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    assert db.get_draft(conn, "hughes:brixmoor:unpaid:ask-account")["status"] == "withdrawn"


# ------------------------------------------------------------- local approval

def test_approval_processes_pending_intake(conn, tmp_path):
    reviewed = dict(db.get_draft(conn, "hughes:brixmoor:unpaid:ask-account"))
    intake = tmp_path / "intake"
    intake.mkdir()
    shutil.copy(THAMESIDE_CSV, intake / THAMESIDE_CSV.name)
    assert drafts.approve(conn, reviewed, pack=PACK, intake=intake) == "withdrawn"
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    assert item["status"] == "verified"
    draft = db.get_draft(conn, reviewed["id"])
    assert draft["status"] not in ("approved", "sent")


def test_approval_is_local_and_survives_unchanged_recheck(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "Statement_partial.csv",
           OVERCLAIM / "transcript_overclaim.txt")
    reviewed = dict(db.get_draft(conn, "hughes:brixmoor:unpaid:followup"))
    assert drafts.approve(conn, reviewed, pack=PACK,
                          intake=tmp_path / "intake") == "approved"
    # Re-running the checker must not reset an unchanged approved draft.
    ingest(conn, tmp_path, TRANSCRIPT)
    draft = db.get_draft(conn, reviewed["id"])
    assert draft["status"] == "approved"
    assert conn.execute(
        "SELECT 1 FROM events WHERE item_id=? AND actor='fiona' "
        "AND change LIKE '%approved locally%'",
        ("hughes:brixmoor:unpaid",)).fetchone()


def test_approval_scan_keeps_transaction_after_malformed_file(
        conn, tmp_path, monkeypatch):
    reviewed = dict(db.get_draft(conn, "hughes:brixmoor:unpaid:ask-account"))
    intake = tmp_path / "intake"
    intake.mkdir()
    bad = THAMESIDE_CSV.read_bytes().splitlines(keepends=True)
    (intake / "a_bad.csv").write_bytes(
        bad[0] + bad[1].replace(b"01/09/2026", b"not-a-date"))

    original = worker.ingest_file

    def assert_in_transaction(connection, pack, path):
        result = original(connection, pack, path)
        assert connection.in_transaction
        return result

    monkeypatch.setattr(worker, "ingest_file", assert_in_transaction)
    # No valid new evidence, so the draft still approves; the rejected parse
    # must not have committed the surrounding transaction mid-scan.
    assert drafts.approve(conn, reviewed, pack=PACK, intake=intake) == "approved"


# ------------------------------------------------------------- demo uploads

def test_upload_demo_progression(conn, tmp_path):
    intake = tmp_path / "intake"
    kind = worker.import_upload(conn, PACK, intake, TRANSCRIPT.name,
                                TRANSCRIPT.read_bytes())
    assert kind == "transcript"
    e = db.evidence_by_id(conn, str(intake / TRANSCRIPT.name))
    assert e is not None and e["kind"] == "transcript"
    # A reply alone must not verify payments.
    item = db.get_item(conn, checker.ITEM_UNPAID)
    rows = json.loads(item["detail_json"])["invoices"]
    assert not any(r.get("status") == "verified" for r in rows)

    kind = worker.import_upload(conn, PACK, intake, THAMESIDE_CSV.name,
                                THAMESIDE_CSV.read_bytes())
    assert kind == "bank_csv"
    item = db.get_item(conn, checker.ITEM_UNPAID)
    assert item["status"] == "verified"
    rows = json.loads(item["detail_json"])["invoices"]
    matched = [r for r in rows if r.get("status") == "verified"]
    assert len(matched) == 5
    ev = db.evidence_by_id(conn, matched[0]["payment_evidence"])
    assert ev["source_file"].endswith(THAMESIDE_CSV.name)
    rate = db.get_item(conn, checker.ITEM_RATE)
    assert rate["expected_value"] == pytest.approx(578.00)

    before = db.counts(conn)
    kind = worker.import_upload(conn, PACK, intake, "copy.csv",
                                THAMESIDE_CSV.read_bytes())
    assert kind == "duplicate"
    assert db.counts(conn) == before


def test_upload_preserves_existing_file(conn, tmp_path):
    intake = tmp_path / "intake"
    with pytest.raises(ValueError):
        worker.import_upload(conn, PACK, intake, "../outside.csv", b"x")
    worker.import_upload(conn, PACK, intake, "note.txt",
                         TRANSCRIPT.read_bytes())
    with pytest.raises(ValueError):
        worker.import_upload(conn, PACK, intake, "note.txt",
                             b"different transcript bytes\n")
    assert (intake / "note.txt").read_bytes() == TRANSCRIPT.read_bytes()


def test_app_smoke(conn, tmp_path, monkeypatch):
    """One-shot AppTest run of app.py against a freshly seeded temp DB."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("LAST_ASK_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "app.py", "--db", str(tmp_path / "chase.db"), "--pack", str(PACK),
        "--intake", str(tmp_path / "intake")])
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert at.title[0].value == "Last Ask"
    # Signed out: gate only, no case UI
    assert not at.dataframe
    assert all(b.key != "case-hughes" for b in at.button)
    assert all(s.key != "client-switch" for s in at.sidebar.selectbox)

    at.button(key="demo-sign-in").click().run()
    assert not at.exception
    assert any("Fiona Keane" in m.value for m in at.sidebar.markdown)
    sb = at.sidebar.selectbox(key="client-switch")
    # Inbox option first, Sam (attention items) next, rest alphabetical
    assert sb.options[0] == "Claim inbox"
    assert sb.options[1].startswith("Sam Hughes")
    assert [o.split(" · ")[0] for o in sb.options[2:]] == [
        "Ellie Marsh", "Helen Carter", "Jordan Lee", "Maya Fernandes"]
    assert "need attention" in sb.format_func("hughes")

    assert at.title[0].value == "Last Ask"
    assert any(h.value == "Claim inbox" for h in at.header)
    assert any(m.value == "**0 of 5 bank payments matched**"
               for m in at.markdown)
    assert any(m.value == "Ask which account received the payment"
               for m in at.markdown)
    assert not at.dataframe

    # Profile-only client case via the priority dropdown
    at.sidebar.selectbox(key="client-switch").set_value("larkhall").run()
    assert not at.exception
    assert at.title[0].value == "Maya Fernandes"
    assert any("not enabled for this client" in i.value for i in at.info)
    assert not at.dataframe

    at.button(key="back-to-cases").click().run()
    assert any(h.value == "Claim inbox" for h in at.header)

    # Same profile via a different dropdown pick - still no Sam details
    at.sidebar.selectbox(key="client-switch").set_value("carter").run()
    assert not at.exception
    assert at.title[0].value == "Helen Carter"
    assert any("not enabled for this client" in i.value for i in at.info)
    assert not at.dataframe

    at.button(key="back-to-cases").click().run()
    at.button(key="case-hughes").click().run()
    assert not at.exception
    assert at.title[0].value == "Sam Hughes"
    assert any("missing from the main account" in i.value for i in at.info)
    assert [t.label for t in at.tabs] == [
        "Review queue", "Evidence", "Follow-up drafts", "Activity",
        "Call Sam (voice)"]
    assert any(h.value == "Claim review" for h in at.header)
    assert any(s.value == "Ask which account received the payment"
               for s in at.subheader)

    intake = tmp_path / "intake"
    worker.import_upload(conn, PACK, intake, TRANSCRIPT.name,
                         TRANSCRIPT.read_bytes())
    at.run()
    assert not at.exception
    assert any("No payments verified yet" in i.value for i in at.info)
    assert any(s.value == "Wait for the bank statement"
               for s in at.subheader)

    worker.import_upload(conn, PACK, intake, THAMESIDE_CSV.name,
                         THAMESIDE_CSV.read_bytes())
    at.run()
    assert not at.exception
    assert any("5 payments matched" in s.value for s in at.success)
    assert any("£578.00 below expected net" in w.value for w in at.warning)
    assert any(s.value == "Review the CIS deduction"
               for s in at.subheader)

    at.button(key="sign-out").click().run()
    assert not at.exception
    assert not at.dataframe
    assert all(s.key != "client-switch" for s in at.sidebar.selectbox)
    assert any(s.value == "Sign in" for s in at.header)


def test_app_signin_gate(conn, tmp_path, monkeypatch):
    """With LAST_ASK_PASSWORD set, only the right credentials open the app."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("LAST_ASK_PASSWORD", "test-only-password")
    monkeypatch.setattr(sys, "argv", [
        "app.py", "--db", str(tmp_path / "chase.db"), "--pack", str(PACK),
        "--intake", str(tmp_path / "intake")])
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert all(b.key != "demo-sign-in" for b in at.button)
    assert all(s.key != "client-switch" for s in at.sidebar.selectbox)

    at.text_input(key="login_email").set_value("fiona@keane-keith.test")
    at.text_input(key="login_password").set_value("wrong-password")
    at.button(key="FormSubmitter:sign_in-Sign in").click().run()
    assert not at.exception
    assert any("do not match" in e.value for e in at.error)
    assert not at.dataframe
    assert all(s.key != "client-switch" for s in at.sidebar.selectbox)

    at.text_input(key="login_email").set_value("  Fiona@Keane-Keith.TEST ")
    at.text_input(key="login_password").set_value("test-only-password")
    at.button(key="FormSubmitter:sign_in-Sign in").click().run()
    assert not at.exception
    assert any("Fiona Keane" in m.value for m in at.sidebar.markdown)
    assert any(s.key == "client-switch" for s in at.sidebar.selectbox)


def test_app_claim_review_overclaim(conn, tmp_path, monkeypatch):
    """Partial-evidence state: claim quote shown, unsupported rows marked."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("LAST_ASK_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "app.py", "--db", str(tmp_path / "chase.db"), "--pack", str(PACK),
        "--intake", str(tmp_path / "intake")])
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    at.button(key="demo-sign-in").click().run()
    at.button(key="case-hughes").click().run()

    # deliver the synthetic reply then the partial statement via demo controls
    at.button(key="deliver-overclaim").click().run()
    at.button(key="deliver-partial").click().run()
    assert not at.exception
    assert any(h.value == "Claim review" for h in at.header)
    # Sam's actual claim is quoted, not invented by the UI
    assert any("paid everything" in t.value.lower() for t in at.text)
    assert any("1 of 5 payments matched" in w.value for w in at.warning)
    assert any("does not prove they went unpaid" in w.value
               for w in at.warning)
    # the per-invoice table marks the four unsupported claims
    claim_table = next(
        d.value for d in at.dataframe if "Bank evidence" in d.value.columns)
    unsupported = claim_table[
        claim_table["Bank evidence"] == "No matching bank credit"]
    assert len(unsupported) == 4
    assert set(unsupported["Invoice"]) == {
        "HB-0425", "HB-0430", "HB-0435", "HB-0440"}

    # inspector on an unsupported invoice says exactly what it means
    at.selectbox(key="claim-invoice").set_value("HB-0425").run()
    assert not at.exception
    assert any("does not establish nonpayment" in c.value
               for c in at.caption)

    # the follow-up draft is visible with a local-approval affordance
    assert any("Approval is recorded locally" in c.value for c in at.caption)
    assert any(b.key.startswith("claim-approve-") for b in at.button)

    # delivering the full statement resolves the chase
    at.button(key="deliver-full").click().run()
    assert not at.exception
    assert any("5 payments matched" in s.value for s in at.success)
    assert any("£578.00 below expected net" in w.value for w in at.warning)
    assert all(not (b.key or "").startswith("claim-approve") for b in at.button)

    # inspector now shows the real credit on the same invoice
    at.selectbox(key="claim-invoice").set_value("HB-0425").run()
    assert not at.exception
    assert any("1,150.00" in m.value for m in at.markdown)
    assert any("BRIXMOOR" in t.value for t in at.text)

    # back at the inbox, the same derived model reports the resolved claim
    at.button(key="back-to-cases").click().run()
    assert not at.exception
    assert any(h.value == "Claim inbox" for h in at.header)
    assert any(m.value == "**5 of 5 bank payments matched**"
               for m in at.markdown)
    assert any(m.value == "Review the CIS deduction" for m in at.markdown)


def test_approval_refuses_updated_draft(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "Statement_partial.csv",
           OVERCLAIM / "transcript_overclaim.txt")
    reviewed = dict(db.get_draft(conn, "hughes:brixmoor:unpaid:followup"))
    intake = tmp_path / "intake2"
    intake.mkdir()
    with conn:
        db.upsert_draft(conn, id=reviewed["id"], item_id=reviewed["item_id"],
                        to_whom=reviewed["to_whom"], channel=reviewed["channel"],
                        text=reviewed["text"] + " Please confirm.")
    assert drafts.approve(conn, reviewed, pack=PACK, intake=intake) == "changed"
    updated = dict(db.get_draft(conn, reviewed["id"]))
    assert updated["status"] == "draft"
    assert drafts.approve(conn, updated, pack=PACK, intake=intake) == "approved"


# ------------------------------------------------------------- hostile intake

def test_malformed_files_do_not_crash_intake(conn, tmp_path):
    """A bad file must log an event and let the rest of the batch through."""
    intake = tmp_path / "intake"
    intake.mkdir()
    header = ("Transaction Date,Transaction Type,Sort Code,Account Number,"
              "Transaction Description,Debit Amount,Credit Amount,Balance\n")
    (intake / "bad_date.csv").write_text(
        header + "not-a-date,BAC,12-34-59,45678123,BRIXMOOR HB-0445,,£abc,1.00\n")
    (intake / "header_only.csv").write_text(header)
    (intake / "empty.csv").write_text("")
    (intake / "notes.md").write_text("# not a bank file\n")
    done = worker.process_intake(conn, PACK, intake)
    assert "bad_date.csv:error" in done
    assert "header_only.csv:empty" in done
    assert "empty.csv:skipped" in done
    assert "notes.md:skipped" in done
    s = statuses(conn)
    # no phantom undisclosed-account item from the empty statement
    assert not any(i.startswith("hughes:account:-") for i in s)
    # seed items untouched by the garbage
    assert s["hughes:brixmoor:unpaid"] == "challenged"


def test_overlapping_statement_does_not_double_count(conn, tmp_path):
    """A second file with the same transactions must not inflate matches."""
    intake = tmp_path / "intake"
    intake.mkdir()
    shutil.copy(THAMESIDE_CSV, intake / "a.csv")
    variant = THAMESIDE_CSV.read_text().replace("BRIXMOOR", "BRIXMOOR LTD")
    (intake / "b.csv").write_text(variant)
    worker.process_intake(conn, PACK, intake)
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    inv = json.loads(item["detail_json"])["invoices"]
    assert all(r["status"] == "verified" for r in inv)
    rate_item = db.get_item(conn, "hughes:brixmoor:deduction-rate")
    assert rate_item["expected_value"] == pytest.approx(578.00)


# ------------------------------------------------------------- why-30% card

def test_rate_timeline(conn, tmp_path):
    """The deduction-rate item carries the evidence pack for the 'why' card."""
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    item = db.get_item(conn, "hughes:brixmoor:deduction-rate")
    detail = json.loads(item["detail_json"])
    timeline = detail["timeline"]
    pays = [r for r in timeline if r["kind"] == "payment"]
    assert pays[-1]["running_short"] == "578.00"
    assert [r["ref"] for r in pays] == [
        "HB-0416", "HB-0420", "HB-0425", "HB-0430", "HB-0435", "HB-0440"]
    assert [r["rate"] for r in pays] == [
        "0.20", "0.20", "0.30", "0.30", "0.30", "0.30"]
    emails = [r for r in timeline if r["kind"] == "email"]
    assert emails and emails[0]["date"] == "2026-10-12"
    assert detail["utr"] == "9001234587"
    assert detail["verification"] == "V9012345001"
    assert "hypothesis" in detail
    assert "changed something" in detail["voice_quote"]["text"].lower()
    draft = db.get_draft(conn, "hughes:brixmoor:deduction-rate:brixmoor-fix")
    assert draft is not None
    assert "V9012345001" in draft["text"]
    assert "£578.00" in draft["text"]


# ------------------------------------------------------------- db store

def test_merge_detail_preserves_sibling_keys(conn):
    db.merge_detail(conn, "hughes:brixmoor:unpaid", {"extra": 1})
    d = json.loads(db.get_item(conn, "hughes:brixmoor:unpaid")["detail_json"])
    assert d["extra"] == 1 and "invoices" in d      # merged, not replaced


def test_add_evidence_ids_dedupes(conn):
    db.add_evidence_ids(conn, "hughes:brixmoor:unpaid", ["NEW-EV", "NEW-EV"])
    db.add_evidence_ids(conn, "hughes:brixmoor:unpaid", ["NEW-EV"])
    ids = json.loads(db.get_item(conn, "hughes:brixmoor:unpaid")["evidence_ids"])
    assert ids.count("NEW-EV") == 1


def test_add_evidence_rejects_duplicates(conn):
    ok = db.add_evidence(conn, id="e1", client="hughes", kind="document",
                         source_file="a.pdf", sha256="sha-1")
    assert ok
    assert not db.add_evidence(conn, id="e2", client="hughes",
                               kind="document", source_file="b.pdf",
                               sha256="sha-1")     # same content hash
    assert not db.add_evidence(conn, id="e1", client="hughes",
                               kind="document", source_file="c.pdf",
                               sha256="sha-2")     # same evidence id
    assert db.seen_sha(conn, "sha-1")


def test_set_status_logs_event_and_is_idempotent(conn):
    item_id = "hughes:brixmoor:unpaid"
    assert not db.set_status(conn, "hughes:nope", "open", "x")      # missing item
    item = db.get_item(conn, item_id)
    assert not db.set_status(conn, item_id, item["status"], item["reason"])
    before = db.last_event_id(conn, item_id)
    assert db.set_status(conn, item_id, "open", "test flip",
                         source_ref="row 9")
    ev = db.recent_events(conn, 1)[0]
    assert ev["actor"] == "checker" and ev["source_ref"] == "row 9"
    assert "-> open" in ev["change"]
    assert db.last_event_id(conn, item_id) > before


def test_decide_records_decision_event_and_status(conn):
    db.decide(conn, "hughes:brixmoor:unpaid", "accepted",
              "looks right", "closed")
    item = db.get_item(conn, "hughes:brixmoor:unpaid")
    assert item["status"] == "closed"
    row = conn.execute("SELECT * FROM decisions WHERE item_id=?",
                       ("hughes:brixmoor:unpaid",)).fetchone()
    assert row["decision"] == "accepted"
    ev = db.recent_events(conn, 1)[0]
    assert ev["actor"] == "fiona"


def test_counts_covers_every_table(conn):
    assert set(db.counts(conn)) == {
        "evidence", "items", "events", "drafts", "decisions"}


# ------------------------------------------------------------- draft recheck edges

def test_recheck_missing_and_terminal_drafts(conn):
    assert drafts.recheck(conn, "hughes:nope:draft") == "missing"
    withdrawn = db.get_draft(conn, "hughes:brixmoor:unpaid:brixmoor-reminder")
    assert withdrawn["status"] == "withdrawn"
    # a terminal draft is returned as-is, not re-evaluated
    assert drafts.recheck(conn, withdrawn["id"]) == "withdrawn"


def test_recheck_supersedes_on_newer_event(conn, tmp_path):
    ingest(conn, tmp_path, OVERCLAIM / "Statement_partial.csv",
           OVERCLAIM / "transcript_overclaim.txt")
    draft_id = "hughes:brixmoor:unpaid:followup"
    assert db.get_draft(conn, draft_id)["status"] == "draft"
    # any new event on the item after the draft was made supersedes it
    db.log(conn, "hughes:brixmoor:unpaid", "worker", "something changed")
    assert drafts.recheck(conn, draft_id) == "superseded"


def test_recheck_withdraws_when_item_resolves(conn, tmp_path):
    ingest(conn, tmp_path, TRANSCRIPT, THAMESIDE_CSV)
    # item is verified; a live draft would be withdrawn on recheck
    db.upsert_draft(conn, id="hughes:brixmoor:unpaid:late-draft",
                    item_id="hughes:brixmoor:unpaid", to_whom="Sam",
                    channel="whatsapp", text="still needed?")
    assert drafts.recheck(conn, "hughes:brixmoor:unpaid:late-draft") == "withdrawn"


# ------------------------------------------------------------- more intake gaps

def test_main_account_csv_flags_no_undisclosed_account(conn, tmp_path):
    """A statement for the known Foundry account must not raise the
    undisclosed-account item - only accounts NOT in accounts.json do."""
    intake = tmp_path / "intake"
    intake.mkdir()
    variant = THAMESIDE_CSV.read_text().replace("12-34-59", "12-34-58") \
                                    .replace("45678123", "34567812")
    (intake / "main.csv").write_text(variant)
    worker.process_intake(conn, PACK, intake)
    assert not any(i.startswith("hughes:account:") for i in statuses(conn))


def test_card_item_stays_open_without_trademill_claim(conn, tmp_path):
    """The overclaim reply mentions only Brixmoor - the card gap must
    remain open for Fiona, not quietly closed."""
    ingest(conn, tmp_path, OVERCLAIM / "transcript_overclaim.txt")
    assert statuses(conn)["hughes:card:hug-bank-202610-0034"] == "open"


def test_pdf_lands_as_document_evidence(conn, tmp_path):
    intake = tmp_path / "intake"
    intake.mkdir()
    (intake / "scan.pdf").write_bytes(b"%PDF-1.4 fake")
    done = worker.process_intake(conn, PACK, intake)
    assert "scan.pdf:document" in done
    e = db.evidence_by_id(conn, str(intake / "scan.pdf"))
    assert e is not None and e["kind"] == "document"


@pytest.mark.parametrize("name,content", [
    ("", b"x"),
    (".hidden.txt", b"x"),
    ("has/slash.txt", b"x"),
    ("has\\backslash.txt", b"x"),
    ("bad.png", b"x"),
    ("a" * 200 + ".txt", b"x"),
    ("ok.txt", b""),
    ("nul\x00.txt", b"x"),
])
def test_import_upload_rejects_bad_input(conn, tmp_path, name, content):
    with pytest.raises(ValueError):
        worker.import_upload(conn, PACK, tmp_path / "intake", name, content)


def test_import_upload_size_limit(conn, tmp_path):
    with pytest.raises(ValueError):
        worker.import_upload(conn, PACK, tmp_path / "intake",
                             "big.txt", b"x" * (10 * 1024 * 1024 + 1))


def test_decisions_card_appears_after_drop(conn, tmp_path, monkeypatch):
    """Why30 acceptance: no card before Sam's files, card + £578 after."""
    from streamlit.testing.v1 import AppTest
    monkeypatch.delenv("LAST_ASK_PASSWORD", raising=False)
    monkeypatch.setattr(sys, "argv", [
        "app.py", "--db", str(tmp_path / "chase.db"), "--pack", str(PACK),
        "--intake", str(tmp_path / "intake")])
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    at.button(key="demo-sign-in").click().run()
    at.button(key="case-hughes").click().run()
    assert not at.exception
    # seeded only: for_fiona items exist? none yet -> no decisions section
    assert all(h.value != "Decisions for today" for h in at.header)

    intake = tmp_path / "intake"
    worker.import_upload(conn, PACK, intake, TRANSCRIPT.name,
                         TRANSCRIPT.read_bytes())
    worker.import_upload(conn, PACK, intake, THAMESIDE_CSV.name,
                         THAMESIDE_CSV.read_bytes())
    at.run()
    assert not at.exception
    assert any(h.value == "Decisions for today" for h in at.header)
    assert any("£578.00" in m.value and "too much" in m.value
               for m in at.markdown)
    assert any(b.label == "Send to Brixmoor" for b in at.button)
    assert any("hypothesis" in i.value.lower() for i in at.info)
