from apmatch.cli import evaluate
from apmatch.data import generate
from apmatch.extract import extract, normalize_invoice_no
from apmatch.match import resolve_vendor, run


def test_extraction_all_layouts():
    _, _, _, invoices = generate(n_po=60, exception_rate=0.0, noise=False)
    for doc in invoices:
        ex = extract(doc.text)
        assert ex["total"] == doc.truth["total"], doc.text
        assert ex["lines"] == doc.truth["lines"], doc.text


def test_invoice_number_normalization():
    assert normalize_invoice_no("INV-00123") == normalize_invoice_no("INV/00123") == "00123"


def test_vendor_fuzzy_resolution():
    vendors, *_ = generate(n_po=1)
    vid, score = resolve_vendor("NORTHLINE SUPPLY INC.", vendors)
    assert vid == "V000" and score >= 80


def test_clean_invoices_auto_approve():
    vendors, po, gr, invoices = generate(n_po=80, exception_rate=0.0, noise=False)
    res = run(invoices, [extract(d.text) for d in invoices], vendors, po, gr)
    assert (res["decision"] == "auto_approve").all()


def test_injected_exceptions_are_caught():
    vendors, po, gr, invoices = generate(n_po=300, exception_rate=0.4, noise=False)
    ex = [extract(d.text) for d in invoices]
    m = evaluate(invoices, ex, run(invoices, ex, vendors, po, gr))
    for code, r in m["exceptions"].items():
        assert r["caught"] == r["injected"] and r["missed"] == 0, code


def test_ocr_noise_is_repaired():
    _, _, _, invoices = generate(n_po=150, exception_rate=0.0, noise=True)
    parsed = [(d, extract(d.text)) for d in invoices]
    ok = [d.truth["total"] == ex["total"] for d, ex in parsed if not ex["needs_review"]]
    assert sum(ok) / len(ok) > 0.97
    assert any(ex["needs_review"] for _, ex in parsed)  # unseen layout is routed, not guessed
