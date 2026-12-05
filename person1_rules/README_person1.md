# Person 1: finance rules (steps 1 to 3)

`person1_rules.py` reads Sam Hughes's invoices, CIS statements and main bank lines from the Keane & Keith pack and outputs the seed queue as JSON.

    python3 -m venv .venv && .venv/bin/pip install pypdf pytest
    .venv/bin/python person1_rules.py path/to/alfrd-keane-keith-pack > items.json
    PACK=path/to/alfrd-keane-keith-pack .venv/bin/python -m pytest -q tests

Output today: 3 items.
1. Brixmoor: 5 invoices (HB-0420 to HB-0440) with no payment in the main account, expected £5,924.00 at 20% CIS. Status `challenged`: Brixmoor's CIS statement shows HB-0420 paid on 02/10/2026, so the reminder to Brixmoor is withdrawn and the question goes to Sam.
2. £212.40 Trademill card payment on 14/10/2026 with no receipt (materiality threshold £150).
3. Calloway & Pike CIS statement for the month ended 05/11/2026 missing (due 19/11/2026).

Hand-off to Person 2: each item has a stable `id`, `status`, `reason`, `expected_note`, `evidence` and `draft_text`. Person 2's checker updates `status` and `reason` when new evidence arrives.

Data: Keane & Keith synthetic data, Alfrd (CC BY 4.0). Drafted with Claude; reviewed and tested by the team.
