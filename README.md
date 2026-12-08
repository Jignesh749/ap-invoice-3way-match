# AP Invoice Intelligence: Extraction, 3-Way Match & Payment Controls

Automates the accounts-payable "touchless invoice" workflow: read invoice text from any vendor layout, match it against the purchase order and goods receipt, and **auto-approve clean invoices while holding the risky ones with a reason and a dollar amount**.

## The business problem

AP teams spend most of their time keying invoices and chasing mismatches, and AP is a top target for payment fraud (a vendor's "new bank details" email is the classic business-email-compromise attack). Duplicate payments alone typically leak 0.1–0.5% of spend. This project shows the core logic an AP automation platform runs on every invoice:

1. **Extract** header fields and line items from OCR text across vendor layouts, repairing common OCR digit confusions (`O→0`, `l→1`, `S→5`). Unknown layouts are **routed to a human, never guessed**, with a hook for an LLM fallback.
2. **Resolve the vendor** against the vendor master with fuzzy matching.
3. **3-way match**: invoice ↔ PO (price, items, vendor) ↔ goods receipt (quantity actually received), with a 2% price tolerance.
4. **Payment-integrity controls**: remittance-account change vs vendor master, duplicates (normalised invoice numbers such as `INV-40102` vs `INV/40102`, or same vendor and amount), Ontario HST (13%) recalculation, missing PO.

Every held invoice gets an exception code, a plain-English reason and an **amount at risk**, so the queue can be worked highest-dollar first.

## Results (synthetic month: 300 POs, 312 invoices, 25% with injected problems, OCR noise on)

| Metric | Value |
|---|---|
| Invoices auto-approved (touchless) | **76%** |
| Header field accuracy on parsed documents | 100% |
| Line-item accuracy on parsed documents | 100% |
| Unparseable layouts routed to a human | 3.5% |
| Clean invoices wrongly held | 1 of 244 |
| Dollars held for review | $117,877 |

| Exception | Injected | Caught | Routed to human | Missed |
|---|---|---|---|---|
| Price variance | 12 | 11 | 1 | 0 |
| Billed qty > received | 4 | 4 | 0 | 0 |
| Duplicate invoice | 12 | 11 | 0 | 1* |
| No PO | 16 | 15 | 1 | 0 |
| HST error | 11 | 10 | 1 | 0 |
| Bank account change | 13 | 11 | 2 | 0 |

\*The missed duplicate's original came in as a scanned document that went to manual review, so it never entered the duplicate index. In production the reviewer's keyed values would be written back to close this gap.

Sample exception queue rows (`reports/exception_queue.csv`):

| doc | code | at risk | reason |
|---|---|---|---|
| DOC00018 | duplicate | $9,030 | Possible duplicate of DOC00017 (same vendor, number or amount) |
| DOC00164 | bank_change | $7,529 | Remittance account differs from vendor master — verify by phone before paying |

## Run it

```bash
pip install -e ".[dev]"
ap-invoice-3way-match --pos 300 --out reports
pytest -q
```

## Plugging in real documents

- Feed `extract()` the text from any OCR engine (Tesseract, AWS Textract, Azure Document Intelligence).
- Pass `llm_fallback=` a function that asks an LLM for the missing fields as JSON; the router only calls it for low-confidence documents, which keeps cost and hallucination risk down.
- Swap the synthetic vendor/PO/GR tables for ERP extracts (SAP `EKPO`/`MSEG`, Oracle, Dynamics).

## Tech

Python · regex-based layout-agnostic parsing · RapidFuzz entity resolution · pandas · pytest · GitHub Actions
