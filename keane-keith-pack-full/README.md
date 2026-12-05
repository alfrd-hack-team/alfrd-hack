# Keane & Keith Synthetic Accounting Data Pack

Synthetic accounting files for five fictional clients of **Keane & Keith** (a fictional UK accounting practice in Clapham, south London), built for the **Alfrd x Cognition: Agents in the Middle** track at the ALFRD Hackathon on Saturday 5 December 2026.

**Everything in this repository is synthetic.** All people, businesses, banks, addresses, phone numbers, email domains (`.test`), VAT numbers, company numbers, tax references and transactions are fabricated. Nothing refers to any real person or live organisation.

## Five-minute start

Requires Python 3.10 or later (standard library only, works on Windows, macOS and Linux):

```bash
python starter/hello_world.py larkhall
python starter/check.py
```

Available client slugs: `larkhall`, `hughes`, `carter`, `marram-moth`, `jordan-lee`.

## Read these first

- [HANDBOOK.md](HANDBOOK.md): Participant brief, routes (Close, Chase, Advise), side quests and judging guide.
- [GLOSSARY.md](GLOSSARY.md): Plain-English definitions of UK accounting and tax terms (VAT, CIS, MTD, PVA, C79, FRS 105).
- [DATA_DICTIONARY.md](DATA_DICTIONARY.md): Every file format in the pack, its real-world source, columns, encodings and quirks.
- [DATA_MAP.md](DATA_MAP.md): How entities, join keys, evidence chains and time windows connect across folders.
- [starter/README.md](starter/README.md): Common JSON transaction shape, ID scheme and how to add new readers.

## Folder map

```text
keane-keith-pack/
  README.md                 This file
  HANDBOOK.md               Participant brief
  GLOSSARY.md               UK accounting and tax glossary
  DATA_DICTIONARY.md        Format specifications, encodings and quirks
  DATA_MAP.md               Entities, join keys, chains and temporal rules
  LICENSE                   CC BY 4.0 license for the data pack
  reference/                HMRC monthly exchange rates, UK bank holidays, UK tax rates
  schema/                   JSON Schema (draft 2020-12) for transactions, documents and messages
  starter/                  MIT-licensed Python starter, pre-loaded bank lines and validator
  firm/                     Keane & Keith practice files, client list, deadlines, checklists,
                            engagement letters, VAT certificates, prior-year summaries,
                            quarterly updates, query lists, HMRC API & Companies House JSONs,
                            and Fiona's inbox (.eml)
  worked-examples/          Closed June to August 2026 quarter for Larkhall and Marram & Moth,
                            including Tom Harlow's working papers (.xlsx and .pdf)
  clients/                  September to November 2026 raw files for all five clients
                            (larkhall, hughes, carter, marram-moth, jordan-lee); each opens
                            with a one-page PROFILE.md
  this-week/                What arrived between 1 and 4 December 2026 (emails, updated chat
                            exports, five Ogg Opus voice notes with transcripts, late
                            statements and refreshed feeds)
```

## Credit and licences

- **Data pack:** Licensed under Creative Commons Attribution 4.0 International (**CC BY 4.0**). See [LICENSE](LICENSE). Please credit **"Keane & Keith synthetic data, Alfrd"** when reusing or sharing.
- **Starter code (`starter/`):** Licensed under the **MIT License**. See [starter/LICENSE](starter/LICENSE).
