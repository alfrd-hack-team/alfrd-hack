"""Unit tests for chase/readers.py: intake classification and CSV parsing.

These use synthetic files in tmp_path, so they pin the parsing contract
without needing the data pack.
"""
import json
from decimal import Decimal

import pytest

from conftest import PACK, ROOT
from chase import readers

HEADER = ("Transaction Date,Transaction Type,Sort Code,Account Number,"
          "Transaction Description,Debit Amount,Credit Amount,Balance\n")
ROW = "02/10/2026,BGC,12-34-59,45678123,BRIXMOOR DEV LTD HB-0420,,1120.00,2656.50\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text)
    return p


# ------------------------------------------------------------- classify

def test_classify_matrix(tmp_path):
    assert readers.classify(write(tmp_path, "s.csv", HEADER + ROW)) == "bank_csv"
    assert readers.classify(write(tmp_path, "x.csv", "a,b,c\n1,2,3\n")) == "other"
    assert readers.classify(write(tmp_path, "note.txt", "hi\n")) == "transcript"
    assert readers.classify(write(tmp_path, "doc.pdf", "%PDF-1.4\n")) == "document"
    assert readers.classify(write(tmp_path, "readme.md", "# t\n")) == "other"
    assert readers.classify(write(tmp_path, "bin.opus", "")) == "other"


# ------------------------------------------------------------- read_format_a_csv

def test_format_a_basic(tmp_path):
    meta, lines = readers.read_format_a_csv(write(tmp_path, "s.csv", HEADER + ROW))
    assert meta == {"sort_code": "12-34-59", "account": "45678123"}
    assert len(lines) == 1
    ln = lines[0]
    assert (ln.date.year, ln.date.month, ln.date.day) == (2026, 10, 2)
    assert ln.amount == Decimal("1120.00")      # credit positive
    assert ln.balance == Decimal("2656.50")
    assert ln.row == 1                          # first data row


def test_format_a_header_aliases_and_reorder(tmp_path):
    """Alias headers for the non-gate columns, in a different order."""
    text = ("Sortcode,Account,Transaction Type,Transaction Date,Paid In,"
            "Paid Out,Transaction Description,Balance\n"
            "22-33-44,99887766,BGC,03/11/2026,50.00,,CALLOWAY PIKE,700.00\n")
    meta, lines = readers.read_format_a_csv(write(tmp_path, "s.csv", text))
    assert meta == {"sort_code": "22-33-44", "account": "99887766"}
    assert lines[0].amount == Decimal("50.00")
    assert lines[0].description == "CALLOWAY PIKE"


def test_format_a_gate_accepts_alias_headers(tmp_path):
    """The gate accepts any date+description alias pair (ISO/simplified
    exports) - columns it does not recognise are ignored."""
    p = write(tmp_path, "s.csv", "Date,Description,Amount\n01/01/2026,x,1\n")
    assert readers.classify(p) == "bank_csv"
    meta, lines = readers.read_format_a_csv(p)
    assert lines[0].description == "x"
    assert meta["account"] == ""      # no account column -> blank meta


def test_format_a_debit_is_negative(tmp_path):
    text = HEADER + "14/10/2026,CPT,12-34-58,34567812,CARD 2345 TRADEMILL,212.40,,1500.00\n"
    _, lines = readers.read_format_a_csv(write(tmp_path, "s.csv", text))
    assert lines[0].amount == Decimal("-212.40")


def test_format_a_amount_formatting(tmp_path):
    """Pound signs and thousand separators (quoted) are stripped."""
    text = (HEADER + '05/10/2026,BGC,12-34-58,34567812,TEST REF,"£1,234.56",'
            '"£2,345.67","£9,999.99"\n')
    _, lines = readers.read_format_a_csv(write(tmp_path, "s.csv", text))
    assert lines[0].amount == Decimal("2345.67") - Decimal("1234.56")
    assert lines[0].balance == Decimal("9999.99")


def test_format_a_skips_blank_rows_and_numbers_rows(tmp_path):
    text = HEADER + ROW + ",,,,,,,\n" + ROW.replace("HB-0420", "HB-0425")
    _, lines = readers.read_format_a_csv(write(tmp_path, "s.csv", text))
    assert [ln.row for ln in lines] == [1, 3]
    assert lines[1].description.endswith("HB-0425")


def test_format_a_not_a_bank_csv(tmp_path):
    p = write(tmp_path, "s.csv", "name,amount\nx,1\n")
    assert readers.classify(p) == "other"
    with pytest.raises(ValueError, match="missing columns"):
        readers.read_format_a_csv(p)


def test_format_a_bad_amount_raises(tmp_path):
    """The parse error the worker must survive (test_malformed_files regression)."""
    with pytest.raises(Exception):
        readers.read_format_a_csv(write(
            tmp_path, "s.csv", HEADER +
            "not-a-date,BAC,12-34-59,45678123,BRIXMOOR,,£abc,1.00\n"))


# ------------------------------------------------------------- accounts

def test_known_accounts_parses_obie_shape(tmp_path):
    pack = tmp_path / "pack"
    acc_dir = pack / "clients/hughes/bank"
    acc_dir.mkdir(parents=True)
    (acc_dir / "accounts.json").write_text(json.dumps({
        "Data": {"Account": [{"Account": [
            {"Identification": "12345834567812"},
            {"SchemeName": "IBAN"},
        ]}]}}))
    assert readers.known_accounts(pack, "hughes") == {"12345834567812"}


def test_known_accounts_missing_file(tmp_path):
    assert readers.known_accounts(tmp_path / "nope", "hughes") == set()


def test_account_id_strips_dashes():
    assert readers.account_id("12-34-58", "34567812") == "12345834567812"


def test_pack_accounts_json_lists_only_main_account():
    """Regression pin: the Foundry account is known, Thameside is not."""
    known = readers.known_accounts(PACK, "hughes")
    assert readers.account_id("12-34-58", "34567812") in known
    assert readers.account_id("12-34-59", "45678123") not in known


# ------------------------------------------------------------- transcript

def test_read_transcript_bad_bytes(tmp_path):
    p = tmp_path / "t.txt"
    p.write_bytes(b"hi \xff\xfe there")
    text = readers.read_transcript(p)
    assert "hi" in text and "there" in text    # errors="replace", no crash
