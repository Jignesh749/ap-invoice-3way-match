"""Run extraction + 3-way match over a synthetic month of invoices and report."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .data import EXCEPTIONS, generate
from .extract import extract
from .match import run


def evaluate(invoices, extracted, result) -> dict:
    fields = ["inv_no", "po", "subtotal", "tax", "total", "bank"]
    parsed = [(d, ex) for d, ex in zip(invoices, extracted) if not ex["needs_review"]]
    correct = sum(ex[f] == doc.truth[f] for doc, ex in parsed for f in fields)
    lines_ok = sum(ex["lines"] == doc.truth["lines"] for doc, ex in parsed)
    m = {"documents": len(invoices), "routed_to_human_pct": round(1 - len(parsed) / len(invoices), 3),
         "field_accuracy_on_parsed": round(correct / (len(fields) * len(parsed)), 4),
         "line_item_accuracy_on_parsed": round(lines_ok / len(parsed), 4),
         "auto_approved_pct": round((result["decision"] == "auto_approve").mean(), 3)}
    per = {}
    for code in EXCEPTIONS:
        truth = result["injected"].apply(lambda x: code in x)
        pred = result["codes"].apply(lambda x: code in x)
        tp = int((truth & pred).sum())
        routed = int((truth & result["needs_review"]).sum())
        per[code] = {"injected": int(truth.sum()), "caught": tp, "routed_to_human": routed,
                     "missed": int(truth.sum()) - tp - routed, "false_alarms": int((~truth & pred).sum())}
    m["exceptions"] = per
    clean_held = ((result["injected"].str.len() == 0) & (result["decision"] == "hold")).sum()
    m["clean_invoices_wrongly_held"] = int(clean_held)
    m["dollars_held_for_review"] = round(float(result["amount_at_risk"].sum()), 2)
    return m


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pos", type=int, default=300)
    p.add_argument("--out", default="reports")
    a = p.parse_args(argv)
    vendors, po, gr, invoices = generate(a.pos)
    extracted = [extract(d.text) for d in invoices]
    result = run(invoices, extracted, vendors, po, gr)
    metrics = evaluate(invoices, extracted, result)
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    result.drop(columns="injected").to_csv(out / "ap_decisions.csv", index=False)
    result[result["decision"] == "hold"].sort_values("amount_at_risk", ascending=False).drop(columns="injected") \
        .to_csv(out / "exception_queue.csv", index=False)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))
    print("\nSample document:\n" + invoices[1].text)


if __name__ == "__main__":
    main()
