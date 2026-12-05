# Keane & Keith Starter Kit

Python 3.10+ standard library only (runs on Windows, macOS and Linux with zero installs).
Licensed under the MIT License (see `LICENSE` in this directory).

## Quick start

```bash
python starter/hello_world.py larkhall
python starter/check.py
```

## What is inside

- `read_bank_a.py`: Reads any Bank Format A file (Lloyds-layout CSV in Windows-1252 with CRLF) into the common JSON transaction shape.
- `data/bank_lines.jsonl`: Every client's bank lines from `clients/` and `worked-examples/` already parsed into the common shape (Format A CSV, Format B Open Banking JSON including Pending lines, and Helen's Format C PDF statements). Files in `this-week/` are intentionally not pre-loaded so your agent can ingest new files as they arrive.
- `check.py`: Verifies row counts against source bank files, checks for duplicate or dropped lines, and validates every record against `schema/transaction.schema.json`.
- `hello_world.py`: Loads one client from `data/bank_lines.jsonl`, prints monthly money in, money out and net movement, and displays the first five lines.

## ID scheme

Every record carries a stable ID pointing back to its exact source:

- Monthly bank files: `<prefix>-<source>-<yyyymm>-<row:04d>`
  Prefixes: `lar` (Larkhall), `hug` (Hughes), `car` (Helen Carter), `mam` (Marram & Moth), `jor` (Jordan Lee).
  Example: `lar-bank-202607-0009` is row 9 (counting the header as row 1) of `worked-examples/larkhall/bank/2026-07.csv`.
- PDF bank statements: `<prefix>-bank-<yyyymm>-p<page>l<line>` (page and line index).
- Non-monthly files: `<prefix>-<source>-<filekey>-<row:04d>`.

## Adding a new reader

1. Read your source format (e.g. Stripe CSV, Shopify export, Etsy monthly statement, or a new bank file from `this-week/`).
2. Emit one JSON object per line conforming to `schema/transaction.schema.json`, preserving `source.file` and `source.row` (or `page` and `line`).
3. Re-run `python starter/check.py` to confirm schema validity and row counts.
