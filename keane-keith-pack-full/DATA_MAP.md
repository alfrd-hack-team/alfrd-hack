# Data Map

How entities, documents, transactions, messages and time periods connect across the Keane & Keith data pack.

## 1. Entity Relationship Overview

```mermaid
flowchart TB
  Firm["Keane & Keith Firm Files<br/>client-list, deadlines-tracker, chart-of-accounts,<br/>hmrc-api, companies-house, inbox, query-lists"]
  Client["Client<br/>PROFILE.md, engagement letter, VAT cert"]
  Counterparty["Counterparty<br/>Cafes, Suppliers, Contractors, Tenants, Agent"]
  Bank["Bank / Card / FX Feed<br/>Format A CSV, Format B Open Banking, Format C PDF"]
  Platform["Platform Export<br/>Stripe, TillPoint, Shopify, Etsy"]
  Doc["Source Document<br/>Invoices, Bills, UBL XML, Receipts, Remittances,<br/>CIS Statements, Agent Statements, PVA / C79"]
  Sheet["Client Spreadsheet / Working Papers<br/>Client .xlsx, Tom's worked-example .xlsx"]
  Msg["Communications<br/>Email .eml, WhatsApp chat + media, Voice notes"]
  Period["Tax & Reporting Period<br/>VAT Quarter, CIS Tax Month, MTD Quarter, Tax Year"]

  Firm --> Client
  Client --> Bank
  Client --> Platform
  Client --> Doc
  Client --> Sheet
  Client --> Msg
  Counterparty --> Doc
  Counterparty --> Msg
  Platform --> Bank
  Doc --> Bank
  Doc --> Sheet
  Msg --> Doc
  Bank --> Period
  Doc --> Period
  Firm --> Period
```

## 2. Join Keys Across Files

| From | To | Join key(s) |
| --- | --- | --- |
| Sales invoice / purchase bill PDF | Bank statement line | Invoice number in bank reference, counterparty name, amount and settlement date window |
| Sales invoice PDF | Remittance advice / email | Invoice number(s), customer name, total remittance amount matching bank credit |
| Bluebell PDF bill | Bluebell Peppol UBL XML e-invoice | Invoice ID (`cbc:ID`), issue date, supplier VAT number, line quantities |
| Stripe charge (`balance_transaction_id`) | Stripe payout (`automatic_payout_id`) -> Bank credit | `automatic_payout_id` + `automatic_payout_effective_at` + exact net sum = `STRIPE PAYMENTS UK LTD` credit |
| TillPoint market item rows | Bank credit (`TILLPOINT SETTLEMENT`) | Saturday date -> next working day settlement, sum of `Net Sales` minus 1.75% fee |
| Shopify order (`Name`) | Shopify transaction (`Order`, `Payout ID`) -> Payout -> Bank | Order `#xxxx`, `Payout ID`, `Payout Date` and `Total` matching `SHOPIFY` bank line |
| Etsy order (`Info` / `Title`) | Etsy fee rows -> Weekly `Deposit` row -> Monday bank credit | Order number, cumulative net between deposits, exact Monday deposit total |
| Overseas supplier invoice | Freight invoice & customs entry -> PVA statement or C79 | Supplier invoice number, customs **MRN** (Movement Reference Number), cleared date |
| CIS subcontractor invoice | Contractor bank credit -> CIS deduction statement | Invoice number, payment date falling in CIS tax month (6th to 5th), contractor employer ref & Sam's UTR |
| Letting agent statement (26th to 25th) | Bank credit (`HOLLYBUSH LETTINGS`) & repair invoices | Statement period end, net payout amount on 26th (or prior working day), contractor invoice numbers |
| Mortgage annual & quarterly printouts | Bank Direct Debits (`THORNMERE MORTGAGES`) | Mortgage account number, monthly payment amount on 1st (or next working day) |
| Payroll summary & payslips | Net wages Faster Payments + HMRC PAYE Direct Debit | Tax month, employee name, net pay on last working day, PAYE/NI due 22nd |
| WhatsApp attachment line | Media file in chat folder & transcript | Exact attachment filename (`000000NN-PHOTO-...`, `PTT-...opus`) and `transcripts/<stem>.txt` |
| Email message | Reply / forwarded thread | `Message-ID`, `In-Reply-To`, `References`, attachment filename |
| Firm query list (`firm/query-lists/`) | Client email / WhatsApp -> `this-week/` replies | Client name, date sent, numbered question text |
| VAT certificate & engagement letter | `firm/hmrc-api/` & `firm/deadlines-tracker.xlsx` | VAT registration number (VRN), `periodKey`, quarter start/end and due date |
| Companies House JSON | `firm/deadlines-tracker.xlsx` & `firm/last-year/` | Company number, accounting reference date, next accounts due date |

## 3. Evidence Chains by Client

- **Larkhall Coffee Roasters Ltd:**
  - Wholesale sales: sales invoice -> bank credit -> remittance advice (where sent) -> `Sales` tab -> `Cafes` tab terms.
  - Online sales: Stripe activity report -> Stripe payout reconciliation -> Friday bank credit -> `Online` tab.
  - Market stall: TillPoint item CSV -> Monday card settlement on bank; cash tin totals -> Tuesday cash deposit -> `Market` tab.
  - Export sales: USD invoice -> Dashline waybill and commercial invoice -> GBP international receipt less £7.00 fee -> HMRC monthly FX rate in `reference/`.
  - Green coffee & suppliers: price list -> supplier bill (and UBL XML for Bluebell) -> payment (with bank FX spread & £9.50 fee on USD wires) -> `Green coffee`, `Costs` and `VAT` tabs.
  - Payroll, loan, insurance, rent & credit card: Payloom summaries/payslips, Alderway loan schedule, Harbourside policy schedule, card statements -> monthly direct debits / standing orders / Faster Payments.
  - Prior quarter bridge: Tom's June to August working papers (`worked-examples/larkhall/tom-working-papers/`) -> `firm/hmrc-api/` submitted VAT return -> 12 October HMRC direct debit.
- **Hughes Build & Renovate:**
  - Contractor jobs: subcontract order or agreement -> sales invoice (splitting labour and materials where applicable) -> Trademill trade receipts and monthly merchant statements -> bank credit (main or second account) -> CIS deduction statement -> Sam's `Income` tab -> MTD quarterly update.
  - Homeowner jobs: deposit invoice -> deposit receipt on bank -> final invoice (`Less deposit paid`) -> balance payment on bank.
  - Costs and van: merchant receipts with trade codes -> monthly Trademill statement -> bank payments -> `Costs` tab; Kestrel agreement -> monthly DD.
- **Helen Carter:**
  - Rental income & agent costs: tenancy summary -> Hollybush monthly statement (26th to 25th, per flat) -> payout on 26th (or prior working day) on Hartwell PDF bank statement -> `Rent` and `Costs` tabs -> `firm/quarterly-updates/`.
  - Repairs & property works: emails -> contractor invoice PDF -> either deducted on Hollybush statement or paid directly on Hartwell statement -> `Costs` tab.
  - Mortgages & insurance: Thornmere mortgage printouts and Hedgefield insurance schedule -> monthly Direct Debits -> `Costs` tab.
  - Tax planning: `firm/last-year/` 2025-26 summary (salary P60 + payments on account) -> `firm/deadlines-tracker.xlsx` -> current-year rent, allowable costs and mortgage interest.
- **Marram & Moth Ltd:**
  - Shopify: `orders_export_1.csv` -> `payment_transactions_export_1.csv` -> `payouts_export_1.csv` -> Thameside bank credits/debits.
  - Etsy: monthly statement CSV sale, fee, marketing and refund rows -> Monday `Deposit` row -> Thameside bank credit -> monthly reverse-charge VAT invoice.
  - Imports & stock: overseas supplier invoice (EUR/USD) -> Seabright Freight invoice and customs entry (MRN, value, duty, VAT method) -> HMRC monthly PVA statement (by MRN) or C79 certificate -> VAT Boxes 1, 4, 7 -> closing stocktake SKU costs.
  - Worked quarter bridge: June to August files and Tom's working papers carry closing balances and prior-period loose ends cleanly into September.
- **Jordan Lee:**
  - UK freelance work: statement of work -> GBP invoice PDF -> `Invoices 2025-26.xlsx` (running from March 2025) -> Foundry Open Banking credit -> rolling 12-month turnover window.
  - US work: Parallax contract (30-day terms) -> USD invoice PDF -> Creekway FX USD statement credit -> GBP transfer to Foundry -> invoice list.
  - Card & personal spending: Foundry November feed (`Pending`) -> `this-week/` refreshed feed (`Booked` with new `TransactionId` and settled amount) -> receipts and communications.
  - Tax & scope: `firm/last-year/` (filed 2024-25 return and draft 2025-26 return) + engagement letter -> queries and replies in `this-week/`.

## 4. Time, Calendars and Statutory Periods

- **Calendar:** England and Wales bank holidays from `reference/bank-holidays.json` (31 August 2026 is a bank holiday; there are none from 1 September to 30 November 2026).
- **Clock change:** British Summer Time (`UTC+1`, `+0100`) ends and Greenwich Mean Time (`UTC+0`, `+0000`) starts at 02:00 BST on **Sunday 25 October 2026**. Email `Date` headers, Open Banking timestamps and Stripe UTC conversions reflect this boundary accurately.
- **Payment rails:** Card (`DEB`) and Faster Payments (`FPI`/`FPO`) post on any day; BACS (`BGC`), Direct Debits (`DD`) and Standing Orders (`SO`) post on working days only (rolled forward to the next working day, except Hollybush payouts which roll back to the working day before when the 26th is a weekend). HMRC collects VAT Direct Debits 3 working days after the VAT due date (Monday 12 October 2026 for the quarter ended 31 August 2026).
- **Non-calendar statutory periods:**
  - UK tax year: 6 April to 5 April.
  - CIS tax months: 6th of one month to 5th of the next; deduction statements due within 14 days (by the 19th).
  - MTD for Income Tax cumulative quarters: 6 April to 5 July (due 7 August), 6 April to 5 October (due 7 November), 6 April to 5 January (due 7 February), 6 April to 5 April (due 7 May).
  - VAT stagger (Larkhall, Hughes, Marram & Moth): quarters ending February, May, August, November; returns due 1 month and 7 days after quarter end.
  - Hollybush Lettings statements: 26th of one month to 25th of the next.
  - Larkhall credit card statements: close on the 20th, paid by Direct Debit on the 5th of the next month.
  - Stripe weekly payouts: Friday to Thursday, paid out Friday.
  - HMRC PVA statements and C79 certificates: normally published in CDS by the 10th working day of the following month.
