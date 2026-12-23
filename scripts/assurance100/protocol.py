"""Common review vocabulary and blinded human response format."""

import csv
import io
import random

RULES = {
    "REV": "Returned drawing cites a different revision from the order.",
    "REG": "Unique register value differs from the issued drawing before changes.",
    "TAG": "Inspection identifies another asset.",
    "CERT": "Required test certificate missing.",
    "SIGN": "Inspection lacks a positive signed declaration.",
    "DATE": "Register snapshot postdates work order issue.",
    "BAS": "Return uses another measurement basis.",
    "DUP": "More than one exact asset match in the register.",
    "UNIT": "Register measurement lacks a unit.",
    "LINK": "Survey reference on the return does not match the survey.",
    "CHANGE": "Change reference omitted or incorrect on the return.",
    "EARLY": "Survey predates approval of the changed dimension.",
    "DRAW": "Contractor cites another drawing number.",
    "SV": "Survey disagrees with the target or a comparable return. Count once.",
    "PHOTO": "Required photo index missing.",
    "RETURN": "Comparable return differs from the target.",
}
HEADER = ["case_id", "status", "codes", "evidence_and_next_action", "seconds", "cost_gbp"]
GUIDE = (
    """# Manual asset handback review

Use a PDF reader, CSV viewer and calculator. Work independently without AI,
web searches, scripts or automated checking. All records and dates are fictional.
Never authorise work or edit source records. Use an anonymous response file.
Keep your responses private and do not commit them.

Follow the assigned sequence. For each case open order.json, register.csv and
every supplied PDF. Use only the exact matching asset ID. Compare the register
with the issued drawing. Compare the submission and survey with the issued
dimensions as amended only by an owner-approved change. Convert m, mm and km
exactly. Any nonzero difference counts. Do not compare a return with a different
drawing number or measurement basis. A revision discrepancy alone still allows
a numerical comparison. A missing change citation does not cancel the change.
Score an invalid register once for each listed defect and skip the numerical
register comparison for that record. Check the required records, dates,
identifiers, declarations and reference links. Use every applicable code below.

Start timing before opening a case and stop once you record your findings.
Include evidence checking and writing. Exclude breaks and training. Use one
row per case in responses.csv. Enter complete or abstain in status. Enter
space-separated codes or NONE if no issue. For abstention leave codes empty.
Record the source document and field, observed value, expected value and next
action, or a reason for abstaining. Include elapsed seconds even for abstentions.
Leave cost_gbp empty unless actual cost is known. Preserve CSV headers.

Before starting, practise on an unrelated record. For example, 2.1 m and
2,100 mm agree. A return of 2,080 mm against a 2.1 m target and a 2.1 m survey
requires RETURN and SV. Submit your response file to the coordinator.

## Codes

"""
    + "\n".join(f"- {k} — {v}" for k, v in RULES.items())
    + "\n"
)


def sheet(ids, seed):
    order = list(ids)
    random.Random(seed).shuffle(order)
    f = io.StringIO(newline="")
    w = csv.writer(f)
    w.writerow(HEADER)
    for i in order:
        w.writerow([i, "", "", "", "", ""])
    return f.getvalue()


def expected(faults):
    # One altered return can cause two reportable disagreements.
    return sorted(faults | ({"SV"} if "RETURN" in faults else set()))
