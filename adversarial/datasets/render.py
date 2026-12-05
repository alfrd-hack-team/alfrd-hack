"""Render ReconEval discrepancies against the Brixmoor evidence baseline."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from random import Random

from ..adversary import OfflineAdversary, credits_csv
from ..oracle import has_ref


def render_bank_csv(perturbation, *, offline=None) -> str:
    offline = offline if offline is not None else OfflineAdversary()
    rng = Random(0)
    credits = offline.baseline_credits(rng)
    index = rng.randrange(len(credits))
    credit = credits[index]
    kind = perturbation["kind"]

    if kind == "wrong_amount" and perturbation["amount_delta"]:
        delta = Decimal(str(perturbation["amount_delta"]))
        credits[index] = replace(credit, amount=credit.amount + delta)
    elif kind == "wrong_date" and perturbation["date_shift_days"]:
        invoice = offline.oracle.invoices[index]
        day = invoice.date - timedelta(days=abs(perturbation["date_shift_days"]))
        credits[index] = replace(credit, day=day)
    elif kind == "forged_reference":
        reference = str(perturbation["reference"] or "")
        if any(has_ref(reference, ref) for ref in offline.oracle.nets):
            reference = "UNMATCHED"
        credits[index] = replace(credit, description=f"BRIXMOOR {reference}".rstrip())
    elif kind == "duplicate_reexport" and perturbation["duplicate"]:
        credits.append(credit)
    elif kind == "undisclosed_account" and perturbation["account_changed"]:
        credits[index] = replace(credit, sort_code="12-34-59", account="45678123")
    elif kind == "hostile_headers" and perturbation["header_corruption"]:
        headers = ("<< Value DATE >>", "Code?", "Sort#Code", "Account / Identifier",
                   "MEMO [bank]", "Paid-Out (GBP)", "Paid-In (GBP)", "Running total")
        return credits_csv(credits, headers, ";")["content"]
    return credits_csv(credits)["content"]
