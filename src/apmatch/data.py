"""Synthetic AP world: vendor master, purchase orders, goods receipts and invoice
documents rendered as text in several vendor layouts (as an OCR engine would
return them), with injected real-world exceptions."""
from __future__ import annotations

import random
from dataclasses import dataclass, field

import pandas as pd

HST = 0.13  # Ontario harmonized sales tax
ITEMS = {"SKU-100": ("Nitrile gloves (box of 100)", 14.50), "SKU-220": ("A4 copy paper (case)", 48.00),
         "SKU-310": ("Toner cartridge TN-760", 89.99), "SKU-415": ("Safety vest hi-vis", 22.75),
         "SKU-520": ("USB-C dock", 179.00), "SKU-640": ("Pallet wrap 18in", 31.20),
         "SKU-777": ("Hard hat class E", 27.40), "SKU-880": ("Laptop stand", 54.95)}
VENDORS = ["Northline Supply Inc.", "Lakeshore Office Ltd.", "Maple Industrial Co.", "Gta Safety Products",
           "Bayview Tech Distribution", "Huron Packaging Corp."]
EXCEPTIONS = ["price_variance", "over_billed_qty", "duplicate", "no_po", "tax_error", "bank_change"]


@dataclass
class Invoice:
    doc_id: str
    text: str
    truth: dict
    injected: list = field(default_factory=list)


def _render(layout: int, h: dict, lines: list[tuple]) -> str:
    money = lambda x: f"{x:,.2f}"
    body = "\n".join(
        (f"{sku}  {desc:<30} {q:>4} x {money(p):>8} = {money(q * p):>10}" if layout == 0 else
         f"{desc} | {sku} | Qty {q} | Unit ${money(p)} | Line ${money(q * p)}" if layout == 1 else
         f"{q} EA {sku} {desc} @ {money(p)} ... {money(q * p)}")
        for sku, desc, q, p in lines)
    if layout == 0:
        return (f"{h['vendor'].upper()}\nINVOICE\nInvoice No: {h['inv_no']}\nDate: {h['date']:%Y-%m-%d}\n"
                f"PO Number: {h['po'] or 'N/A'}\n\n{body}\n\nSubtotal: {money(h['subtotal'])}\nHST 13%: {money(h['tax'])}\n"
                f"TOTAL DUE: {money(h['total'])}\nRemit to: Account {h['bank']}\n")
    if layout == 1:
        return (f"Tax Invoice - {h['vendor']}\nRef# {h['inv_no']}    Issued {h['date']:%d/%m/%Y}\n"
                f"Your order: {h['po'] or ''}\n{body}\nSub-total ${money(h['subtotal'])}\nTax (HST) ${money(h['tax'])}\n"
                f"Amount Due ${money(h['total'])}\nEFT: {h['bank']}\n")
    return (f"From: {h['vendor']}\nBILL {h['inv_no']} dated {h['date']:%b %d, %Y}\nP.O. {h['po'] or '-'}\n{body}\n"
            f"Net {money(h['subtotal'])}  HST {money(h['tax'])}  Gross {money(h['total'])}\nPay to acct {h['bank']}\n")


def ocr_noise(text: str, rnd: random.Random, rate: float = 0.04) -> str:
    """Typical OCR confusions inside numbers (0->O, 1->l, 5->S) and spacing jitter."""
    swap = {"0": "O", "1": "l", "5": "S"}
    out = []
    for i, ch in enumerate(text):
        in_number = ch in swap and i > 0 and (text[i - 1].isdigit() or text[i - 1] in ",.")
        out.append(swap[ch] if in_number and rnd.random() < rate else ch)
        if ch == " " and rnd.random() < rate:
            out.append(" ")
    return "".join(out)


def _scanned_layout(h: dict, lines) -> str:
    """A layout the parser has never seen (e.g. a scanned, hand-keyed bill)."""
    items = "; ".join(f"{q} of {sku}" for sku, _, q, _ in lines)
    return f"{h['vendor']}\nThank you for your business!\nItems: {items}\nPlease pay {h['total']:.2f} CAD\n"


def generate(n_po: int = 300, exception_rate: float = 0.25, seed: int = 11, noise: bool = True):
    rnd = random.Random(seed)
    vendors = pd.DataFrame({"vendor_id": [f"V{i:03d}" for i in range(len(VENDORS))], "vendor": VENDORS,
                            "bank_account": [f"{rnd.randint(10000,99999)}-{rnd.randint(100,999)}-{rnd.randint(1000000,9999999)}" for _ in VENDORS]})
    pos, grs, invoices = [], [], []
    for i in range(n_po):
        v = vendors.iloc[rnd.randrange(len(vendors))]
        po_no = f"PO-{26000 + i}"
        date = pd.Timestamp("2026-03-01") + pd.Timedelta(days=rnd.randint(0, 200))
        skus = rnd.sample(list(ITEMS), rnd.randint(1, 4))
        lines = [(s, ITEMS[s][0], rnd.randint(1, 40), ITEMS[s][1]) for s in skus]
        for s, _, q, p in lines:
            pos.append({"po": po_no, "vendor_id": v.vendor_id, "sku": s, "qty": q, "unit_price": p})
            grs.append({"po": po_no, "sku": s, "qty_received": q, "received": date + pd.Timedelta(days=rnd.randint(1, 7))})
        inv_lines, injected = list(lines), []
        bank, po_ref, tax_factor = v.bank_account, po_no, HST
        if rnd.random() < exception_rate:
            kind = rnd.choice(EXCEPTIONS)
            injected.append(kind)
            j = rnd.randrange(len(inv_lines))
            s, d, q, p = inv_lines[j]
            if kind == "price_variance":
                inv_lines[j] = (s, d, q, round(p * rnd.uniform(1.08, 1.3), 2))
            elif kind == "over_billed_qty":
                inv_lines[j] = (s, d, q + rnd.randint(2, 10), p)
            elif kind == "no_po":
                po_ref = None
            elif kind == "tax_error":
                tax_factor = rnd.choice([0.15, 0.05, 0.14])
            elif kind == "bank_change":
                bank = f"{rnd.randint(10000,99999)}-{rnd.randint(100,999)}-{rnd.randint(1000000,9999999)}"
        subtotal = round(sum(q * p for _, _, q, p in inv_lines), 2)
        tax = round(subtotal * tax_factor, 2)
        inv_no = f"INV-{rnd.randint(10000, 99999)}"
        h = {"vendor": v.vendor, "inv_no": inv_no, "date": date + pd.Timedelta(days=rnd.randint(3, 20)), "po": po_ref,
             "subtotal": subtotal, "tax": tax, "total": round(subtotal + tax, 2), "bank": bank}
        layout = rnd.randrange(3)
        truth = {k: h[k] for k in ("vendor", "inv_no", "po", "subtotal", "tax", "total", "bank")}
        truth["lines"] = [(s, q, p) for s, _, q, p in inv_lines]
        text = _scanned_layout(h, inv_lines) if noise and rnd.random() < 0.04 else _render(layout, h, inv_lines)
        invoices.append(Invoice(f"DOC{len(invoices):05d}", ocr_noise(text, rnd) if noise else text, truth, injected))
        if "duplicate" in injected:  # resubmitted with a reformatted invoice number and a new layout
            dup_no = inv_no.replace("INV-", rnd.choice(["INV", "INV/", "IN-"]))
            h2 = dict(h, inv_no=dup_no, date=h["date"] + pd.Timedelta(days=rnd.randint(10, 30)))
            invoices[-1].injected = []
            t2 = dict(truth, inv_no=dup_no)
            invoices.append(Invoice(f"DOC{len(invoices):05d}", _render((layout + 1) % 3, h2, inv_lines), t2, ["duplicate"]))
    return vendors, pd.DataFrame(pos), pd.DataFrame(grs), invoices
