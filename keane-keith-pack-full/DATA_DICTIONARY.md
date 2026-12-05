# Data Dictionary

Specifications for every file type in the Keane & Keith data pack: the real UK export or API it mirrors, its columns or fields, encodings, units and real-world quirks.

---

## 1. Bank Format A (Lloyds Business CSV Layout)

- **Used by:** Larkhall current account (`clients/larkhall/bank/`, `worked-examples/larkhall/bank/`), Marram & Moth current account (`clients/marram-moth/bank/`, `worked-examples/marram-moth/bank/`), and Sam Hughes's second account in `this-week/hughes/`.
- **Real layout copied:** [Lloyds Bank business CSV download](https://www.lloydsbank.com/help-guidance/customer-support/payment-codes.asp) (under fictional bank name Thameside Bank).
- **Encoding and line endings:** Windows-1252 (`cp1252`), CRLF (`\r\n`). The starter script `starter/read_bank_a.py` handles this encoding automatically.
- **Columns:**
  - `Transaction Date`: `DD/MM/YYYY`, oldest first.
  - `Transaction Type`: Official UK/Lloyds payment code (`BGC`, `DEB`, `DD`, `SO`, `FPI`, `FPO`, `CHG`, `CPT`, `DEP`, `FEE`, `PAY`, `TFR`).
  - `Sort Code`: `XX-XX-XX`.
  - `Account Number`: 8 digits.
  - `Transaction Description`: Upper-case bank-truncated description.
  - `Debit Amount`: Two decimal places, no `£` or commas, blank on credits.
  - `Credit Amount`: Two decimal places, no `£` or commas, blank on debits.
  - `Balance`: Running balance after each line, two decimal places, no `£` or commas.

## 2. Bank Format B (UK Open Banking API v3.1.5 JSON)

- **Used by:** Hughes Build & Renovate main account (`clients/hughes/bank/`) and Jordan Lee pound account (`clients/jordan-lee/bank/` and `this-week/jordan-lee/bank/`).
- **Real layout copied:** [UK Open Banking Account and Transaction API v3.1.5](https://openbankinguk.github.io/read-write-api-site3/v3.1.5/profiles/account-and-transaction-api-profile.html) (`GET /accounts` saved as `accounts.json` and `GET /accounts/{AccountId}/transactions` saved monthly as `transactions-YYYY-MM.json`).
- **Encoding:** UTF-8 JSON without BOM.
- **Key fields inside `Data.Transaction[]`:**
  - `AccountId`, `TransactionId`, `TransactionReference`
  - `Amount`: `{"Amount": "123.45", "Currency": "GBP"}` (always positive string)
  - `CreditDebitIndicator`: `"Credit"` or `"Debit"`
  - `Status`: `"Booked"` or `"Pending"`. **Quirk:** Pending card transactions in an end-of-month snapshot have no `Balance` object and may settle days later in a refreshed feed with a new `TransactionId`, updated merchant description and occasionally a different final settled amount.
  - `BookingDateTime`, `ValueDateTime`: ISO 8601 timestamps with London offset (`+01:00` before 25 October 2026, `+00:00` after).
  - `TransactionInformation`, `ProprietaryBankTransactionCode`, optional `MerchantDetails`, and `Balance` (`InterimBooked`) on Booked lines.

## 3. Bank Format C and Foreign/Card PDF Statements

- **Used by:** Helen Carter's Hartwell Bank property account (`clients/carter/bank/`), Larkhall's Thameside Business Credit Card (`clients/larkhall/card/`, `worked-examples/larkhall/card/`), and Jordan Lee's Creekway FX USD account (`clients/jordan-lee/usd/`).
- **Format:** Text-extractable A4 PDFs with opening balance, transaction table (`Date`, `Description`, `Money out`, `Money in`, `Balance`) and closing balance.
- **Credit card quirk:** Larkhall's business credit card statement closes on the 20th of each month and the full statement balance is collected by Direct Debit from the current account on the 5th of the next month (or next working day).

## 4. Stripe Reports (Larkhall)

- **Used by:** `clients/larkhall/stripe/` and `worked-examples/larkhall/stripe/`.
- **Real layout copied:** [Stripe Itemized Payout Reconciliation](https://docs.stripe.com/reports/payout-reconciliation) and [Itemized Balance Change from Activity](https://docs.stripe.com/reports/balance).
- **Encoding:** UTF-8 without BOM, LF.
- **Payout reconciliation columns:** `automatic_payout_effective_at,automatic_payout_id,available_on,balance_transaction_id,created,currency,description,fee,gross,net,reporting_category`.
- **Activity columns:** `available_on,balance_transaction_id,created,currency,description,fee,gross,net,reporting_category`.
- **Quirks:**
  - All timestamps are **UTC** (`YYYY-MM-DD HH:MM:SS`). A charge at 00:30 London time on 1 October (BST) appears as `2026-09-30 23:30:00` UTC.
  - Weekly payouts run Friday to Thursday and settle on Fridays. Charges captured after a month's final payout appear in that month's **activity** report before their payout lands in the following month.
  - `net = gross - fee`. Refunds and disputes carry negative `gross`; Stripe dispute fees appear as positive `fee`.

## 5. Card Reader Item Export (TillPoint / Square Layout)

- **Used by:** Larkhall Saturday market stall (`clients/larkhall/till/`, `worked-examples/larkhall/till/`).
- **Real layout copied:** [Square UK Item Details CSV](https://squareup.com/help/gb/en/article/8362-print-export-or-email-your-reports) under the fictional name TillPoint.
- **Encoding:** UTF-8 without BOM.
- **Key columns:** `Date`, `Time`, `Time Zone` (`Europe/London`), `Category` (`Hot Drinks` vs `Coffee Beans`), `Item`, `Qty`, `SKU`, `Gross Sales`, `Discounts`, `Net Sales`, `Tax`, `Transaction ID`, `Payment ID`, `Card Brand`, `PAN Suffix`.
- **Quirks:** Covers card takings only (cash goes into the stall tin). Settlements arrive in the bank on the next working day net of card-present processing fees (1.75%).

## 6. Shopify Exports (Marram & Moth)

- **Used by:** `clients/marram-moth/shopify/` and `worked-examples/marram-moth/shopify/`.
- **Real layouts copied:** [Shopify Orders Export](https://help.shopify.com/en/manual/fulfillment/managing-orders/exporting-orders) (`orders_export_1.csv`), [Shopify Payments Transactions Export](https://help.shopify.com/en/manual/payments/shopify-payments/payouts/view-details) (`payment_transactions_export_1.csv`), and Payouts Export (`payouts_export_1.csv`).
- **Encoding:** UTF-8 without BOM.
- **Quirks:**
  - `orders_export_1.csv` has **one row per line item**; order-level totals (`Subtotal`, `Shipping`, `Taxes`, `Total`) appear only on the first row of an order and are blank on subsequent line items of that order.
  - `payment_transactions_export_1.csv` has 17 columns (`Transaction Date` through `Currency`). `Type` includes `charge`, `refund`, `chargeback` and `adjustment` (chargeback fee).
  - Payouts settle on working days; a negative payout balance debits the linked bank account (`Status = withdrawn`).

## 7. Etsy Monthly Statement CSV (Marram & Moth)

- **Used by:** `clients/marram-moth/etsy/` and `worked-examples/marram-moth/etsy/`.
- **Real layout copied:** [Etsy Monthly Statement CSV](https://help.etsy.com/hc/en-us/articles/360016389113-How-to-Calculate-Your-Etsy-Payments-Deposit-Amount).
- **Encoding:** **UTF-8 with BOM** (`utf-8-sig`).
- **Columns:** `Date,Type,Title,Info,Currency,Amount,Fees & Taxes,Net,Tax Details`.
- **Quirks:**
  - Empty money cells are literally `--`.
  - Currency symbol is included in money cells (`£25.00`, `-£1.63`).
  - Fee credits appear as positive amounts in `Fees & Taxes`.
  - Weekly Monday deposits appear as `Type = Deposit`, `Title = "£xxx.xx sent to your bank account"`, with `--` in all numeric columns.
  - Because Ellie's UK VAT number is registered on Etsy, Etsy Ireland UC does not charge VAT rows on seller fees; monthly reverse-charge VAT invoices sit alongside the CSVs.

## 8. Peppol BIS Billing 3.0 UBL 2.1 E-Invoices

- **Used by:** Bluebell Coffee Imports Ltd bills to Larkhall (`clients/larkhall/bills/e-invoices/`).
- **Real layout copied:** [Peppol BIS Billing 3.0 (UBL 2.1 Invoice)](https://docs.peppol.eu/poacc/billing/3.0/).
- **Identifiers:** `CustomizationID` = `urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0`, `ProfileID` = `urn:fdc:peppol.eu:2017:poacc:billing:01:1.0`, `InvoiceTypeCode` = `380`, UK VAT EndpointID `schemeID="9932"`. Zero-rated goods use VAT category `Z` with `0.00%`.

## 9. WhatsApp Chat Exports and Voice Notes

- **Real layout copied:** [WhatsApp export chat with media](https://faq.whatsapp.com/1180414079177245).
- **iPhone style (Maya, Sam, Helen, Jordan):** Folder `WhatsApp Chat - <Name>/` holding `_chat.txt` and sequentially numbered media (`00000023-PHOTO-2026-09-02-22-41-50.jpg`, `00000044-AUDIO-2026-12-02-21-47-10.opus`). Lines formatted `[DD/MM/YYYY, HH:MM:SS] Sender: text`; attachment markers carry a leading Unicode left-to-right mark (`U+200E`) before `<attached: ...>`. Firm messages appear as `Fiona Keane`.
- **Android style (Ellie Marsh):** Folder `WhatsApp Chat with Ellie Marsh/` holding `WhatsApp Chat with Ellie Marsh.txt` and media (`IMG-YYYYMMDD-WANNNN.jpg`, `PTT-YYYYMMDD-WANNNN.opus`). Lines formatted `DD/MM/YYYY, HH:MM - Sender: text`; attachments end with `(file attached)`. Firm messages appear as `Keane & Keith`.
- **Full-history quirk:** WhatsApp always exports a chat from its very first message. Quarter exports were taken at about 08:30 on Tuesday 1 December 2026; `this-week/` exports were taken at about 17:00 on Friday 4 December 2026 and repeat the pre-1 December history word for word before continuing with new messages.
- **Voice notes:** Mono Ogg Opus at ~24 kbps with no metadata tags; plain-text transcripts sit in `this-week/<client>/transcripts/<audio_stem>.txt`.

## 10. Emails (`.eml`)

- **Used by:** `firm/inbox/`, `clients/<client>/email/`, and `this-week/<client>/email/`.
- **Format:** Standard RFC 5322 MIME files with `Message-ID`, `In-Reply-To`, `References`, `Date` (London offset `+0100` in BST before 25 October 2026 and `+0000` in GMT after), `X-Synthetic-Data: Alfrd Hackathon 2026`, and embedded attachments. No remote images or tracking pixels.

## 11. HMRC MTD API JSON Files (`firm/hmrc-api/`)

- **Real layouts copied:** [HMRC VAT (MTD) API v1.0](https://developer.service.hmrc.gov.uk/api-documentation/docs/api/service/vat-api/1.0) and [HMRC Obligations (MTD) API v3.0](https://developer.service.hmrc.gov.uk/api-documentation/docs/api/service/obligations-api/3.0).
- **Mapping VAT API fields to the 9-box UK VAT return:**

| API field | UK VAT return box | Unit |
| --- | --- | --- |
| `vatDueSales` | Box 1: VAT due on sales and other outputs | Pounds and pence |
| `vatDueAcquisitions` | Box 2: VAT due on acquisitions from EU member states (NI) | Pounds and pence |
| `totalVatDue` | Box 3: Total VAT due (Box 1 + Box 2) | Pounds and pence |
| `vatReclaimedCurrPeriod` | Box 4: VAT reclaimed on purchases and other inputs | Pounds and pence |
| `netVatDue` | Box 5: Net VAT to pay or reclaim (unsigned abs(Box 3 - Box 4)) | Pounds and pence |
| `totalValueSalesExVAT` | Box 6: Total value of sales and outputs excluding VAT | Whole pounds (pence dropped) |
| `totalValuePurchasesExVAT` | Box 7: Total value of purchases and inputs excluding VAT | Whole pounds (pence dropped) |
| `totalValueGoodsSuppliedExVAT` | Box 8: Total value of goods supplied to EU (NI) | Whole pounds |
| `totalAcquisitionsExVAT` | Box 9: Total value of acquisitions from EU (NI) | Whole pounds |

- **Using HMRC's sandbox:** Every VAT number in this pack fails HMRC's check-digit tests on purpose so it can never collide with a real trader or work directly in HMRC's API sandbox. If your build submits test returns to HMRC's sandbox, create a sandbox test organisation via HMRC's Create Test User API and map a client to your test VRN.

## 12. Companies House API JSON Files (`firm/companies-house/`)

- **Real layout copied:** [Companies House Public Data API Company Profile](https://developer-specs.company-information.service.gov.uk/companies-house-public-data-api/reference/company-profile/company-profile) (`GET /company/{company_number}`) for Larkhall Coffee Roasters Ltd and Marram & Moth Ltd.

## 13. Spreadsheets (`.xlsx`), Word Checklists (`.docx`) and PDFs

- **Spreadsheets:** OpenXML `.xlsx` workbooks with no macros. All formulas carry cached values recalculated in LibreOffice headless. Client-maintained spreadsheets reflect real habits (mixed date formats, merged headers, text-formatted currency cells, coloured rows, hidden legacy tabs).
- **Word checklists (`firm/checklists/`):** Standard `.docx` files using Geist with Arial fallback.
- **PDFs:** Invoices, bills, remittances, payslips, CIS statements, Hollybush agent statements (periods 26th to 25th), mortgage statements, import customs entries, HMRC PVA statements and C79 certificates (normally available in CDS by the 10th working day of the following month), engagement letters and VAT certificates. Most PDFs are text-extractable; a small proportion (under 10%) are legible 200 DPI scans. All printable documents carry the small grey footer `Synthetic data, Alfrd Hackathon 2026`.
