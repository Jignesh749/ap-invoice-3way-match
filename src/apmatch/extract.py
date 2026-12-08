"""Layout-agnostic field extraction from OCR'd invoice text.

Deterministic patterns handle the common layouts; each field reports whether it
was found so low-confidence documents can be routed to an LLM or a human
(`needs_review`). An optional `llm_fallback` callable can be plugged in."""
from __future__ import annotations

import re
from typing import Callable

D = r"[\dOlS]"  # digits plus common OCR confusions
NUM = r"\$?\s*(" + D + r"[\dOlS,]*\.[\dOlS]{2})"
PATTERNS = {
    "inv_no": [r"Invoice\s+No:\s*(\S+)", r"Ref#\s*(\S+)", r"BILL\s+(\S+)"],
    "po": [r"P\.?O\.?\s*(?:Number)?:?\s*(PO-[\dOlS]+)", r"Your\s+order:\s*(PO-[\dOlS]+)"],
    "subtotal": [r"Subtotal:\s*" + NUM, r"Sub-total\s*" + NUM, r"Net\s+" + NUM],
    "tax": [r"HST(?:\s+13%)?:?\s*" + NUM, r"Tax\s+\(HST\)\s*" + NUM],
    "total": [r"TOTAL\s+DUE:\s*" + NUM, r"Amount\s+Due\s*" + NUM, r"Gross\s+" + NUM],
    "bank": [r"([\dOlS]{5}-[\dOlS]{3}-[\dOlS]{7})"],
}
P = r"([\dOlS][\dOlS,]*\.[\dOlS]{2})"
LINE_PATTERNS = [
    r"(SKU-[\dOlS]+)\s+.+?\s+([\dOlS]+)\s+x\s+" + P,
    r"\|\s+(SKU-[\dOlS]+)\s+\|\s+Qty\s+([\dOlS]+)\s+\|\s+Unit\s+\$" + P,
    r"([\dOlS]+)\s+EA\s+(SKU-[\dOlS]+)\s+.+?\s+@\s+" + P,
]
FIX = str.maketrans({"O": "0", "l": "1", "S": "5"})


def fix_digits(s: str) -> str:
    """Undo OCR letter/digit confusions inside a token known to be numeric."""
    head, sep, tail = s.rpartition("-")
    return (head + sep + tail.translate(FIX)) if sep else s.translate(FIX)


def _num(s: str) -> float:
    return float(fix_digits(s).replace(",", ""))


def extract(text: str, llm_fallback: Callable[[str, list[str]], dict] | None = None) -> dict:
    out: dict = {}
    for field, pats in PATTERNS.items():
        for p in pats:
            m = re.search(p, text)
            if m:
                v = m.group(1)
                out[field] = _num(v) if field in ("subtotal", "tax", "total") else (
                    v.translate(FIX) if field == "bank" else fix_digits(v))
                break
        else:
            out[field] = None
    lines = []
    for i, p in enumerate(LINE_PATTERNS):
        for m in re.finditer(p, text):
            g = m.groups()
            sku, q, price = (g[1], g[0], g[2]) if i == 2 else g
            lines.append((fix_digits(sku), int(fix_digits(q)), _num(price)))
        if lines:
            break
    out["lines"] = lines
    first = text.strip().splitlines()[0]
    out["vendor_raw"] = re.sub(r"^(From:|Tax\s+Invoice\s*-)\s*", "", first).strip()

    missing = [k for k in ("inv_no", "subtotal", "total", "bank") if out[k] is None] + ([] if lines else ["lines"])
    if missing and llm_fallback:
        out.update({k: v for k, v in llm_fallback(text, missing).items() if v is not None})
        missing = [k for k in missing if out.get(k) in (None, [])]
    out["needs_review"] = bool(missing)
    out["missing_fields"] = missing
    return out


def normalize_invoice_no(s: str | None) -> str:
    return re.sub(r"[^0-9]", "", fix_digits(s or ""))
