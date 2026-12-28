"""Measure how reliable the collector is, using labels a person filled in.

    python -m civic_library.evaluate reports/collector_labels_<time>.csv

The CSV comes from the collector. For each row, a person writes yes / no /
unsure in the "human_label" column: is this really an AI agent used by or
built for the public sector?

Reported:
  precision  of the candidates the filter accepted, how many were real (yes)?
  missed     of the real ones (yes), how many did the filter wrongly reject?
"""

from __future__ import annotations

import csv
import sys
from collections import Counter


def evaluate(path: str) -> str:
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    label_col = next(k for k in rows[0] if k.startswith("human_label"))
    labeled = [r for r in rows if r[label_col].strip().lower() in ("yes", "no")]
    unsure = sum(r[label_col].strip().lower() == "unsure" for r in rows)
    if not labeled:
        return "No rows labeled yes/no yet. Fill in the human_label column first."

    def real(r):
        return r[label_col].strip().lower() == "yes"

    def accepted(r):
        return r["passed_filter"] == "yes"

    tp = sum(real(r) and accepted(r) for r in labeled)
    fp = sum(not real(r) and accepted(r) for r in labeled)
    fn = sum(real(r) and not accepted(r) for r in labeled)
    tn = sum(not real(r) and not accepted(r) for r in labeled)

    def pct(n, d):
        return f"{100 * n / d:.0f}%" if d else "n/a"

    by_source = Counter((r["source"], real(r)) for r in labeled)
    sources = sorted({r["source"] for r in labeled})
    out = [
        f"Labeled rows: {len(labeled)} (plus {unsure} unsure, {len(rows) - len(labeled) - unsure} unlabeled)",
        "",
        f"Labeled yes: {tp + fn} of {len(labeled)} ({pct(tp + fn, len(labeled))} of this sample; if the sample was split between filter matches and non-matches, this is not the rate in the whole source)",
        "",
        "Keyword filter:",
        f"  accepted {tp + fp}: {tp} real, {fp} not real  -> precision {pct(tp, tp + fp)}",
        f"  rejected {fn + tn}: {fn} real (missed), {tn} not real",
        f"  share of real agents the filter kept (recall): {pct(tp, tp + fn)}",
        "",
        "By source (real / labeled):",
    ]
    for s in sources:
        yes, no = by_source[(s, True)], by_source[(s, False)]
        out.append(f"  {s}: {yes} / {yes + no} ({pct(yes, yes + no)})")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    print(evaluate(sys.argv[1]))
