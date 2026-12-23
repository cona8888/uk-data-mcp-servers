"""Score exact issue sets. No empirical reviewer times or costs are assumed."""

import csv
import math
from collections import Counter
from statistics import median

from .protocol import HEADER, RULES


def parse(value):
    if value == "NONE":
        return set()
    codes = value.split()
    if not codes or len(set(codes)) != len(codes) or set(codes) - RULES.keys():
        raise ValueError("Use distinct issue codes or NONE.")
    return set(codes)


def metrics(key, answers):
    if answers.keys() != key.keys():
        raise ValueError("Case set differs from answer key.")
    tp = fp = fn = exact = abstain = clean = alarm = 0
    missed = Counter()
    extra = Counter()
    errors = {}
    for k, v in key.items():
        gold = set(v["expected"])
        if answers[k] is None:
            abstain += 1
        pred = parse(answers[k]) if answers[k] is not None else set()
        tp += len(pred & gold)
        fp += len(pred - gold)
        fn += len(gold - pred)
        clean += int(not gold)
        alarm += int(not gold and bool(pred))
        missed.update(gold - pred)
        extra.update(pred - gold)
        if gold == pred and answers[k] is not None:
            exact += 1
        else:
            errors[k] = {
                "missed": sorted(gold - pred),
                "extra": sorted(pred - gold),
                "abstained": answers[k] is None,
            }

    def ratio(n, d):
        return round(n / d, 6) if d else None

    return dict(
        cases=len(key),
        exact=exact,
        case_accuracy=ratio(exact, len(key)),
        abstentions=abstain,
        clean=clean,
        clean_false_alarms=alarm,
        true_positives=tp,
        false_positives=fp,
        false_negatives=fn,
        precision=ratio(tp, tp + fp),
        recall=ratio(tp, tp + fn),
        f1=ratio(2 * tp, 2 * tp + fp + fn),
        missed_codes=dict(missed),
        extra_codes=dict(extra),
        errors=errors,
    )


def report(key, answers):
    sectors = {}
    for s in sorted({v["sector"] for v in key.values()}):
        part = {k: v for k, v in key.items() if v["sector"] == s}
        sectors[s] = metrics(part, {k: answers[k] for k in part})
    return {"overall": metrics(key, answers), "sectors": sectors}


def score(key, path):
    answers = {}
    times = []
    costs = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = csv.DictReader(f, strict=True)
        if rows.fieldnames != HEADER:
            raise ValueError("Use the original response header.")
        for row in rows:
            k = row["case_id"]
            if k not in key or k in answers or None in row or None in row.values():
                raise ValueError("Unknown, malformed or repeated case.")
            status = row["status"].strip()
            value = row["codes"].strip()
            if status not in {"complete", "abstain"} or (status == "abstain" and value):
                raise ValueError(f"Check response status for {k}.")
            if not row["evidence_and_next_action"].strip():
                raise ValueError(f"Supply an evidence note for {k}.")
            answers[k] = value if status == "complete" else None
            sec = float(row["seconds"])
            if not math.isfinite(sec) or sec <= 0:
                raise ValueError("Invalid time.")
            times.append(sec)
            if row["cost_gbp"].strip():
                amount = float(row["cost_gbp"])
                if not math.isfinite(amount) or amount < 0:
                    raise ValueError("Invalid cost.")
                costs.append(amount)
    if answers.keys() != key.keys():
        raise ValueError("Missing responses. Use explicit abstentions.")
    return {
        **report(key, answers),
        "elapsed_seconds": sum(times),
        "median_seconds": median(times),
        "cost_gbp": round(sum(costs), 2) if len(costs) == len(times) else None,
    }
