"""3-way match (PO ↔ goods receipt ↔ invoice) plus payment-integrity controls."""
from __future__ import annotations

import pandas as pd
from rapidfuzz import process, fuzz

from .extract import normalize_invoice_no

HST = 0.13
PRICE_TOL = 0.02     # 2% unit-price tolerance
TAX_TOL = 0.02       # dollars of rounding allowed on tax


def resolve_vendor(raw: str, vendors: pd.DataFrame) -> tuple[str | None, float]:
    m = process.extractOne(raw, vendors["vendor"].tolist(), scorer=fuzz.token_sort_ratio, processor=str.lower)
    if not m or m[1] < 80:
        return None, m[1] if m else 0.0
    return vendors.iloc[m[2]]["vendor_id"], m[1]


def check_invoice(inv: dict, vendors: pd.DataFrame, po: pd.DataFrame, gr: pd.DataFrame, seen: dict) -> list[dict]:
    issues = []
    add = lambda code, detail, amount=0.0: issues.append({"code": code, "detail": detail, "amount_at_risk": round(amount, 2)})
    vid, conf = resolve_vendor(inv["vendor_raw"], vendors)
    if vid is None:
        add("unknown_vendor", f"Vendor '{inv['vendor_raw']}' not in vendor master (best match {conf:.0f})", inv["total"] or 0)
        return issues
    vrow = vendors.set_index("vendor_id").loc[vid]

    if inv["bank"] and inv["bank"] != vrow.bank_account:
        add("bank_change", f"Remittance account {inv['bank']} differs from vendor master — verify by phone before paying", inv["total"] or 0)

    key = (vid, normalize_invoice_no(inv["inv_no"]))
    amt_key = (vid, inv["total"])
    if key in seen or amt_key in seen:
        add("duplicate", f"Possible duplicate of {seen.get(key) or seen.get(amt_key)} (same vendor, number or amount)", inv["total"] or 0)
    seen.setdefault(key, inv["doc_id"])
    seen.setdefault(amt_key, inv["doc_id"])

    if inv["subtotal"] is not None and inv["tax"] is not None and abs(inv["tax"] - round(inv["subtotal"] * HST, 2)) > TAX_TOL:
        add("tax_error", f"HST charged {inv['tax']:.2f} vs expected {inv['subtotal'] * HST:.2f}", inv["tax"] - inv["subtotal"] * HST)

    if not inv["po"]:
        add("no_po", "Invoice has no PO reference — route to requester for approval", inv["total"] or 0)
        return issues
    po_lines = po[po["po"] == inv["po"]].set_index("sku")
    if po_lines.empty:
        add("po_not_found", f"{inv['po']} does not exist", inv["total"] or 0)
        return issues
    if po_lines["vendor_id"].iloc[0] != vid:
        add("vendor_mismatch", f"{inv['po']} was issued to a different vendor", inv["total"] or 0)
    received = gr[gr["po"] == inv["po"]].groupby("sku")["qty_received"].sum()
    for sku, qty, price in inv["lines"]:
        if sku not in po_lines.index:
            add("item_not_on_po", f"{sku} billed but not ordered", qty * price)
            continue
        exp_p = po_lines.loc[sku, "unit_price"]
        if price > exp_p * (1 + PRICE_TOL):
            add("price_variance", f"{sku}: billed ${price:.2f} vs PO ${exp_p:.2f}", (price - exp_p) * qty)
        rq = int(received.get(sku, 0))
        if qty > rq:
            add("over_billed_qty", f"{sku}: billed {qty}, received {rq}", (qty - rq) * price)
    return issues


def run(invoices, extracted: list[dict], vendors, po, gr) -> pd.DataFrame:
    seen: dict = {}
    rows = []
    for doc, ex in zip(invoices, extracted):
        ex = dict(ex, doc_id=doc.doc_id)
        issues = [] if ex["needs_review"] else check_invoice(ex, vendors, po, gr, seen)
        rows.append({"doc_id": doc.doc_id, "inv_no": ex["inv_no"], "po": ex["po"], "total": ex["total"],
                     "needs_review": ex["needs_review"], "codes": [i["code"] for i in issues],
                     "amount_at_risk": round(sum(i["amount_at_risk"] for i in issues), 2),
                     "details": " | ".join(i["detail"] for i in issues),
                     "decision": "review" if ex["needs_review"] else ("hold" if issues else "auto_approve"),
                     "injected": doc.injected})
    return pd.DataFrame(rows)
