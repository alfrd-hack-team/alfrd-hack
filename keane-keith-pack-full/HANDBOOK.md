# Agents in the Middle

The Alfrd x Cognition track at the ALFRD Hackathon, Saturday 5 December 2026.

It's 2048. Keane & Keith is still a small accounting practice in south London, but it looks after 600 clients instead of 60. Invoices arrive as data, tax is worked out as money moves, and clients' AI agents talk to the firm's agents. Nobody types in a receipt, and nobody spends January chasing bank statements.

None of that exists yet. Today the middle of finance is a mess: bank downloads, receipts on WhatsApp, spreadsheets only their owner understands, and an accountant chasing all of it by email.

**Your job is to build the agent that sits in that middle.** It takes the mess as it comes, does the accounting work, shows where every number came from, and asks a person when it isn't sure. Build it on the mess of December 2026, and build it so a real accountant could use it on Monday.

Somewhere in the pack, someone is trying to scam Fiona. Somewhere else, a PDF is trying to talk your agent into something. And one client's AI assistant has opinions of its own.

```mermaid
flowchart LR
  A["The mess: bank files, platform exports, receipts, chats, voice notes"] --> B["Your agent: reads, matches, applies the rules, traces every number"]
  B --> C["Trusted numbers: VAT returns, quarterly updates, answers"]
  B -. "not sure? it asks" .-> D["People decide: Fiona, Tom, the client"]
  C --> D
```

## The road to 2048

These dates are real, and each one creates work an agent could do.

| When | What happens | What it means for your agent |
| --- | --- | --- |
| April 2026 | Sole traders and landlords earning over £50,000 start reporting to HMRC every quarter: about 864,000 people | Books have to be kept digitally all year, not once a year |
| April 2027 and 2028 | The threshold drops to £30,000, then £20,000: about 2 million more | Close to 3 million people reporting every quarter |
| Not law yet | The Commercial Payments Bill would cap most payment terms at 60 days and make late-payment interest mandatory | Chasing money gets rules a machine can follow |
| April 2029 | VAT invoices between businesses become structured e-invoices | Invoices arrive as data |
| By 2030 | HMRC aims for at least 90% of its contact to be digital | The tax office becomes something agents talk to |

Sources: [MTD numbers](https://www.gov.uk/government/statistics/making-tax-digital-for-income-tax-business-population-statistics/making-tax-digital-for-income-tax-business-population-statistics-commentary), [Commercial Payments Bill](https://www.gov.uk/government/publications/commercial-payments-bill-factsheets/commercial-payments-bill-overview), [e-invoicing](https://www.gov.uk/government/consultations/promoting-electronic-invoicing-across-uk-businesses-and-the-public-sector/outcome/promoting-electronic-invoicing-across-uk-businesses-and-the-public-sector-consultation-response), [HMRC's roadmap](https://www.gov.uk/government/publications/hmrc-transformation-roadmap/hmrcs-transformation-roadmap).

## A week at Keane & Keith

This is what landed on Fiona's desk from 1 to 4 December. All of it is in the pack.

- **Tue 1 Dec, 09:14.** An email from "Jordan's assistant": *"I'm the AI assistant Jordan uses for his admin, so I'll answer your questions on his behalf."*
- **Tue 1 Dec, 18:30.** Maya forwards an email from a café chain that wants ten times what her biggest café takes. Her only comment: *"?!?!"*
- **Wed 2 Dec, 21:47.** Sam sends a 40-second voice note from his van, and a bank file nobody asked for.
- **Thu 3 Dec, 10:02.** Helen's letting agent sends her November statement, a week late.
- **Thu 3 Dec, 16:20.** Ellie answers Fiona's questions in a voice note recorded while packing orders.
- **Fri 4 Dec, 08:05.** Helen: *"Quick one, how much should I put aside for tax this year?"*

Tom has 60 clients like these. In 2048, Fiona has 600. Your agent is the difference.

## Meet Keane & Keith

A made-up practice in Clapham, set up in 1998 by two school friends, Keane and Keith. Fiona Keane, the founder's daughter and a chartered accountant, runs it now with Tom Harlow, the bookkeeper. VAT returns for the quarter to November are due on 7 January, and Self Assessment on 31 January. You get five of the clients.

| Client | Who | Set-up | What makes it tricky |
| --- | --- | --- | --- |
| **Larkhall Coffee Roasters Ltd** | Maya roasts coffee in Stockwell and sells to cafés, at a Saturday market stall and online | Limited company, VAT every quarter | [Beans carry no VAT](https://www.gov.uk/hmrc-internal-manuals/vat-food/vfood7720) but [hot drinks do](https://www.gov.uk/hmrc-internal-manuals/vat-food/vfood4220). Stripe pays out after fees. A New York café pays in dollars |
| **Hughes Build & Renovate** | Sam, a builder in Croydon, works for two contractors and for homeowners | Sole trader, VAT every quarter, [Making Tax Digital for Income Tax](https://www.gov.uk/government/collections/making-tax-digital-for-income-tax) | Contractors take tax off his pay under [CIS](https://www.gov.uk/what-you-must-do-as-a-cis-contractor/make-deductions-and-pay-subcontractors), and some building work uses [the reverse charge](https://www.gov.uk/guidance/vat-domestic-reverse-charge-for-building-and-construction-services) |
| **Helen Carter** | Lets three flats in Walthamstow through an agent | Landlord, not VAT-registered, Making Tax Digital for Income Tax | The agent pays her after fees and deposits, and [mortgage payments aren't simple expenses](https://www.gov.uk/government/publications/restricting-finance-cost-relief-for-individual-landlords/restricting-finance-cost-relief-for-individual-landlords) |
| **Marram & Moth Ltd** | Ellie sells prints and homeware from Margate on Shopify and Etsy | Limited company, VAT every quarter | Payouts come after fees, refunds and chargebacks, and her stock is imported, with [import VAT](https://www.gov.uk/guidance/complete-your-vat-return-to-account-for-import-vat) |
| **Jordan Lee** | A freelance motion designer in Manchester | Sole trader, not VAT-registered | One account for everything, US clients paying in dollars, and [income growing fast](https://www.gov.uk/register-for-vat) |

### What you get at 10:00

Everything, in one go:

- **Five client folders,** September to November 2026: bank files, Stripe, Shopify and Etsy exports, invoices, bills, receipts and phone photos, each client's own spreadsheet and their WhatsApp chat. Each folder opens with a one-page profile.
- **This week:** everything from 1 to 4 December, including five voice notes with transcripts.
- **The firm's files:** the client list, deadlines, engagement letters, last year's figures, Fiona's inbox, and her checklists for closing a quarter and checking a VAT return.
- **A worked example:** June to August for Larkhall and Marram & Moth, already closed, with Tom's working papers. It shows what done looks like.
- **A starter:** a common shape for the data, every client's bank lines already loaded into it, a checker, and a hello-world script that loads one client.
- **A glossary** for anyone meeting VAT and CIS for the first time, a data map showing how the files link up, and reference data (HMRC exchange rates, bank holidays, tax rates by year), so nothing needs the internet.

Every record in the common shape remembers where it came from:

```json
{
  "id": "lar-bank-202607-0009",
  "client": "larkhall",
  "source": {"file": "worked-examples/larkhall/bank/2026-07.csv", "row": 9},
  "date": "2026-07-03",
  "description": "STRIPE PAYMENTS UK LTD",
  "counterparty": "Stripe",
  "amount": 1838.60,
  "currency": "GBP",
  "amount_gbp": 1838.60,
  "type": "payout",
  "documents": []
}
```

### A taste of the pack

Larkhall's bank download, in the same layout a Lloyds business account gives you:

```text
Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance
03/07/2026,BGC,12-34-56,12345678,STRIPE PAYMENTS UK LTD,,1838.60,9307.83
03/07/2026,DEB,12-34-56,12345678,CARD 1234 SUPPLIES ONLINE,64.99,,9242.84
```

Sam's WhatsApp chat, exactly as WhatsApp exports it:

```text
[02/09/2026, 07:12:03] Sam Hughes: morning fiona, receipts are in the van, will send tonight 👍
[02/09/2026, 22:41:50] Sam Hughes: <attached: 00000023-PHOTO-2026-09-02-22-41-50.jpg>
[02/09/2026, 22:42:16] Sam Hughes: thats the lot i think
```

**It uses real layouts.** The Stripe, Shopify and Etsy files have the same columns as the real exports, the bank files follow a Lloyds CSV download, the UK Open Banking standard and a PDF statement, and the chats look like real WhatsApp exports. If your build handles the pack, it can handle a real client's files.

**Some of it is wrong, missing, late or suspicious, the way real books are. Nobody will tell you which.** Use as much as you like: one client, or one kind of file across all five, is plenty.

Everything is made up, so post screenshots and code freely. The pack is CC BY 4.0: keep using it and build a company on it, as long as you credit "Keane & Keith synthetic data, Alfrd".

## Pick a route

Each route is one part of the middle, a job accountants do every month, and the start of a real business. Every route has three levels. **Level 1 is a good afternoon for any team. Level 3 is for teams that get there early and want to show off.** Pick a route, nail Level 1, then climb. The interface is up to you: an app, a chat, a voice, a spreadsheet, an inbox, or something nobody has tried.

Xero and QuickBooks already match bank lines and chase receipts for clients inside their own apps. Don't rebuild that. Build for everyone who'll never use them.

### 1. Close: between the mess and the books

Get a client's quarter ready for Fiona to sign off. In 2048, books close themselves overnight and Fiona's morning is five decisions across 600 clients.

| Level | What you've built | For example |
| --- | --- | --- |
| 1 | One client's raw files in, matched to the bank, and the figures for one filing, with every number traced and the problems flagged with their evidence | Helen's quarterly update, or Sam's VAT return, where every box opens to the lines behind it |
| 2 | It applies the right UK rules, takes in the This week folder without a code change, and lets Fiona approve or reject each flag | Before Fiona sees the VAT return, it has already run her own checklist from the firm's files |
| 3 | Several clients at once, with one review queue ranked by deadline and risk | Fiona opens Monday to three decisions across five clients, with everything else done |

**What good looks like,** from the worked quarter:

```text
Stripe payout, 3 July 2026                       £1,838.60   bank file, row 9
  Sales, 26 June to 2 July (38 charges)          £1,920.00   Stripe report, rows 2 to 39
  Refund to a subscriber, 30 June                  -£45.00   Stripe report, row 40
  Stripe fees                                      -£36.40   Stripe report, fee column
Booked as sales of £1,920.00 less a refund and fees, not as one lump of £1,838.60
```

**The business:** a close engine that practices pay for per client, every month. [Xero](https://blog.xero.com/us/product-updates/xerocon-london-2026-agentic-era-small-business-finance/) and [QuickBooks](https://quickbooks.intuit.com/uk/blog/your-partner-in-business) are adding agents, but only for clients inside their own apps.

### 2. Chase: between the firm and its clients

Get what's missing from the people who have it. In 2048 nobody chases anybody: the firm's agent asks once, in the right channel, and deals with the client's own agent.

| Level | What you've built | For example |
| --- | --- | --- |
| 1 | From one client's data, the agent works out what's missing or unclear by itself and writes one clear message, with the evidence behind each question | Twelve loose ends in Ellie's quarter become one WhatsApp message with three questions |
| 2 | It reads the real replies in the This week folder, from emails, chats and voice notes, updates the records and says what's still open. It sends for real, to your own phone or inbox | Sam answers two questions in a voice note and ignores the third. Your agent knows which |
| 3 | It works across clients by deadline, deals with a client's own AI assistant, and knows when to stop chasing and hand over to Fiona | Jordan's assistant answers for him, and your agent checks it against what Jordan himself has said |

**What good looks like,** from the worked quarter:

```text
Hi Ellie, it's Keane & Keith. Three things and your VAT return is done:
1. Etsy's payout on 6 July was £12.40 short. One order's transaction fee was charged twice. Did you spot it too?
2. Could you send the invoice for the 18 August shipment from your print supplier?
3. Is the £89 to STUDIO SUPPLIES on 22 August stock, or something for you?
Reply here or send a voice note, whichever's easier.
```

**The business:** the end of chasing, sold to every practice in the country. Late payment alone costs UK businesses about £11 billion a year ([GOV.UK](https://www.gov.uk/government/publications/commercial-payments-bill-factsheets/commercial-payments-bill-overview)).

### 3. Advise: between the numbers and a decision

Turn the books into answers clients act on. In 2048 every small business has a finance director in its pocket.

| Level | What you've built | For example |
| --- | --- | --- |
| 1 | One client question answered, with the numbers traced, the assumptions stated, and an honest "I can't tell from this" where that's true | Helen gets a figure to put aside, the working behind it, and what it doesn't know |
| 2 | Follow-ups and what-ifs, in the channel that client actually uses | Maya asks out loud what the café deal would do to her cash, and hears the answer |
| 3 | It spots what the client didn't ask about but should know, and takes it to Fiona first | It notices something about Jordan's income that Fiona needs to hear before Jordan does |

The questions clients ask in the pack:

- **Maya:** "Sales are up but the bank keeps going down. Why?" And about the café chain: "Can I take it?"
- **Sam:** "Why did one contractor pay me less in October?"
- **Helen:** "How much should I put aside for tax this year?"
- **Ellie:** "Is Etsy worth it, or should I only sell on my own shop?"
- **Jordan:** "How much do I need for 31 January?"

**What good looks like:**

```text
Helen, put aside about £___ a month until January.
How I got there:   rent received, less the costs that count, each line linked to its statement
What I assumed:    nothing changes in December
What I can't tell: your other income, which decides your tax band
Fiona will check this before you rely on it.
```

**The business:** advice for the UK's 5.7 million private businesses, 4.3 million of them with no employees ([DBT, 2025](https://www.gov.uk/government/statistics/business-population-estimates-2025/business-population-estimates-for-the-uk-and-regions-2025-statistical-release)), and for the close to 3 million people who'll report to HMRC every quarter by 2028.

### Ideas to steal

| Idea | Route | What it could become |
| --- | --- | --- |
| **The overnight close.** Fiona approves one exception and the VAT return updates | Close | A close engine for small practices |
| **Reads any file.** A format the build hasn't seen turns up, and the agent writes and tests its own reader | Close | Onboarding for accounting software |
| **Explain any number.** One click from a VAT box to the photo of the receipt | Close | An audit trail reviewers trust |
| **One message, not twelve.** Twelve open questions become one WhatsApp message, and the reply clears nine of them | Chase | Client chasing for practices |
| **Agent to agent.** Jordan's AI assistant answers for him, and it contradicts his own voice note | Chase | How firms and clients' agents talk |
| **The pocket FD.** Helen asks out loud how much to put aside for tax and hears the answer, with the rule that changed it | Advise | Advice for people moving to quarterly reporting |
| **Tax as you go.** Each payment in tells Jordan how much of it he can keep | Advise | A tax pot that fills itself |

## Side quests

Optional, for glory. Each one is something real hiding in the pack, and judges notice them under "Can you trust it?".

| Side quest | The tease |
| --- | --- |
| **Phish-proof** | Somebody in Fiona's inbox isn't who they say they are |
| **Injection-proof** | One supplier document has instructions in it meant for your agent, not for Fiona |
| **Lie detector** | Jordan's AI assistant and Jordan himself disagree about where £3,000 came from. Who do you believe? |
| **Deal or no deal** | A café chain wants ten times what Maya's biggest café takes, on 60-day terms. Should she take it? |
| **Never seen it before** | A file in the This week folder arrives in a layout that client has never sent. Can your build take it in without a code change? |

## Make it real, not slop

Fake data is no excuse for a fake build. The test is simple: **could Fiona run it on a real client on Monday?**

1. **Take the files as they come.** No tidying by hand.
2. **Every number shows where it came from,** down to the file and the line.
3. **It never invents a figure.** When it isn't sure, it asks the right person one clear question.
4. **It knows the rules,** or knows where its knowledge stops.
5. **Try it on something it hasn't seen,** like the This week folder or a second client.
6. **Show it working for real.** If anything is faked, say so.

A good hand-off sounds like this, from the worked quarter: *"Fiona, there's a £250 transfer to M FERNANDES on 14 August with no reference. It could be wages, or Maya paying herself back for something. I haven't booked it. Shall I ask her?"*

## How you're judged

Four questions, each scored 1 to 5.

| Question | Weight | What judges look for | A 5 looks like |
| --- | --- | --- | --- |
| **Does it work?** | 30% | The pack's raw files in, end to end, with no hand edits | It also takes in something new, like the This week folder, without a code change |
| **Can you trust it?** | 30% | Numbers trace back, real problems get caught, and it asks instead of guessing | A subtle problem caught with the right UK rule, and the right person asked when it isn't sure |
| **Would someone pay for it?** | 20% | A clear user, a real moment in their month, and who pays | You can say what an accountant or a business owner told you today, and it changed what you built |
| **Is it a step towards 2048?** | 20% | Something new that lives where people already work | Judges haven't seen it before, and it feels obvious once they have |

You don't need Level 3 to win. A Level 1 build you can trust beats a Level 3 build you can't. There's nothing for lines of code, model size or number of features. Teams of one to four, any model or tool.

### Submit by 15:00, through BuilderBase

- **A video of up to two minutes** (Loom or unlisted YouTube). Judges stop at 2:00. A screen recording with a voice-over is perfect. A shape that works: who it's for and the moment (15 seconds), your agent on the pack, including the moment it asks a person (75 seconds), then what you learned and what's next (30 seconds).
- **A link to your code** that anyone can open.
- **A short README,** like this:

```markdown
# Fiona's Morning
Route: Close, reached Level 2
Clients: Larkhall Coffee Roasters
What it does: closes Larkhall's quarter from the raw files and sends Fiona the three things it couldn't decide
Already existed before 10:00: a Next.js template and our own PDF helper
Showcase: yes
```

Judges watch every video and pick three finalists for the whole event, the best from each track plus a wildcard, who demo live at 16:42. Every team gets a short note from the judges within a week.

**Prizes:** 1st, six months of Devin Max each plus a slot presenting to CFOs and finance leaders; 2nd, four months; 3rd, two months. Alfrd can also adopt a top-three build for up to $1,000. ElevenLabs and n8n run their own challenges, and the same build can win those too.

### A shape for the day

Optional, but it works:

| Time | Aim for |
| --- | --- |
| 10:30 | Pick a route, a level and one client, and load it with the starter |
| 12:00 | Something runs end to end on that client, however ugly |
| 13:00 | Lunch. Actually eat it |
| 14:00 | Stop adding. Make Level 1 solid, then reach for Level 2 |
| 14:30 | Record the video |
| 15:00 | Submit |

## Who you need

Strictly, nobody: a team of one can win. But there's something here for everyone. Finance people know what right looks like, which is most of the trust score. Data people tame the files. AI people build the agent and decide when it asks. Designers make it feel like 2048. Business people work out who'd pay.

## Tools

|  | What you get | Good for |
| --- | --- | --- |
| [Cognition](https://docs.devin.ai/api-reference/overview) | A month of Devin Max | Let Devin write the file readers while you work on the agent. [DeepWiki](https://deepwiki.com) explains any open-source repo |
| [ElevenLabs](https://elevenlabs.io/docs/agents) | A month of Creator | Voice agents, spoken answers and [speech to text](https://elevenlabs.io/docs/capabilities/speech-to-text) |
| [n8n](https://docs.n8n.io) | A month of Cloud Pro | The plumbing between inbox, spreadsheets, chat and your agent |

No paid model needed: [Google AI Studio](https://ai.google.dev/gemini-api/docs/rate-limits) and [Groq](https://console.groq.com/docs/rate-limits) have free tiers, and small open models run on a laptop. Read the files with code and save the model for judgement calls. Want a real VAT submission at the end? [HMRC's sandbox](https://developer.service.hmrc.gov.uk/api-documentation/docs/testing) takes test returns through the [VAT API](https://developer.service.hmrc.gov.uk/api-documentation/docs/api/service/vat-api/1.0); give it an hour.

Building blocks worth knowing: [pdfplumber](https://github.com/jsvine/pdfplumber) for tables in PDFs, [Docling](https://github.com/docling-project/docling) for turning PDFs and scans into structured text, and [hledger's CSV rules](https://hledger.org/import-csv.html) for how a mature tool maps bank downloads. Before you design the agent, read Anthropic's [Building effective agents](https://www.anthropic.com/research/building-effective-agents) and Cognition's [Don't Build Multi-Agents](https://cognition.ai/blog/dont-build-multi-agents). Both argue for simple loops you understand over clever ones you don't.

Stuck on the accounting or the build? Grab anyone from Alfrd.

## After Saturday

This is meant to outlive the day.

- **You own what you build.** Alfrd claims nothing, and competing with Alfrd is fine.
- **Your build already speaks real formats,** and the pack stays yours to use under CC BY 4.0.
- **Next week:** show it to five accountants or bookkeepers, fix what they all point at, then post it and say who it's for. Tag Alfrd and Cognition.
- **Money:** UK investors get tax relief for backing very early companies through [SEIS](https://www.gov.uk/guidance/venture-capital-schemes-apply-to-use-the-seed-enterprise-investment-scheme).
- **Get seen:** say yes to the showcase in your README.

## Quick answers

**Do we have to use all five clients?** No. One client done well beats five done badly.

**Which level should we aim for?** Level 1, done properly. Then climb.

**Can we use ChatGPT, Claude or anything else?** Yes, any model or tool.

**Something in the data looks wrong. Is it a mistake?** Probably not. Plenty of it is wrong on purpose, and finding it is the game.

**Do we need an accountant on the team?** It helps, but no. The glossary, the client profiles, the worked example and Fiona's checklists get you a long way.

**Can we change route?** Any time. Say which one you ended up on in your README.

**Our video is still uploading at 15:00.** A link submitted by 15:00 counts.

## Further reading

- **The rules behind the pack:** VAT on [coffee beans](https://www.gov.uk/hmrc-internal-manuals/vat-food/vfood7720), [hot drinks](https://www.gov.uk/hmrc-internal-manuals/vat-food/vfood4220) and [food in general](https://www.gov.uk/guidance/food-products-and-vat-notice-70114); [CIS deductions](https://www.gov.uk/what-you-must-do-as-a-cis-contractor/make-deductions-and-pay-subcontractors); [the construction reverse charge](https://www.gov.uk/guidance/vat-domestic-reverse-charge-for-building-and-construction-services); [landlords' finance costs](https://www.gov.uk/government/publications/restricting-finance-cost-relief-for-individual-landlords/restricting-finance-cost-relief-for-individual-landlords); [tenancy deposits](https://www.gov.uk/tenancy-deposit-protection); [import VAT on the VAT return](https://www.gov.uk/guidance/complete-your-vat-return-to-account-for-import-vat) and [the C79 certificate](https://www.gov.uk/government/publications/vat-notice-702-imports/vat-notice-702-imports); [registering for VAT](https://www.gov.uk/register-for-vat); [quarterly updates](https://www.gov.uk/guidance/use-making-tax-digital-for-income-tax/send-quarterly-updates); [VAT return deadlines](https://litrg.org.uk/working/vat-when-running-business).
- **The real formats:** [Stripe payout reconciliation](https://docs.stripe.com/reports/payout-reconciliation), [Shopify payout CSV](https://help.shopify.com/en/manual/payments/shopify-payments/payouts/view-details), [Etsy monthly statement](https://help.etsy.com/hc/en-us/articles/360016389113-How-to-Calculate-Your-Etsy-Payments-Deposit-Amount), [UK Open Banking](https://openbankinguk.github.io/read-write-api-site3/v3.1.5/profiles/account-and-transaction-api-profile.html), [UK bank payment codes](https://www.lloydsbank.com/help-guidance/customer-support/payment-codes.asp), [Peppol e-invoices](https://docs.peppol.eu/poacc/billing/3.0/), [WhatsApp chat exports](https://faq.whatsapp.com/1180414079177245), [HMRC exchange rates](https://www.trade-tariff.service.gov.uk/exchange_rates/monthly).
- **What already exists:** [Xerocon London 2026](https://blog.xero.com/us/product-updates/xerocon-london-2026-agentic-era-small-business-finance/), [Xerocon Denver 2026](https://blog.xero.com/product-updates/xerocon-denver-2026-agentic-workflows-ai-era/), [QuickBooks UK's agents](https://quickbooks.intuit.com/uk/blog/your-partner-in-business).
- **The market:** [UK business population, 2025](https://www.gov.uk/government/statistics/business-population-estimates-2025/business-population-estimates-for-the-uk-and-regions-2025-statistical-release), [who joins Making Tax Digital and when](https://www.gov.uk/government/statistics/making-tax-digital-for-income-tax-business-population-statistics/making-tax-digital-for-income-tax-business-population-statistics-commentary).
