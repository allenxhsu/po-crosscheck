import copy

from po_crosscheck.examples import example_documents
from po_crosscheck.matching import match_lines
from po_crosscheck.rules import review
from po_crosscheck.schemas import LineItem


def titles(result):
    return {f.title: f for f in result.findings}


def test_example_catches_planted_problems():
    d = example_documents()
    r = review(d["po"], d["so"], d["quote"])
    t = titles(r)
    assert t["SO ship date is later than the PO due date"].severity == "high"
    assert t["PO references quote rev 01, quote loaded is rev 02"].severity == "high"
    tax = t["Sales tax differs between PO and SO"]
    assert "3.5% on 3 lines" in tax.detail and "8.25% of subtotal" in tax.detail
    assert "fully explains" in tax.detail
    assert "Delivery terms (Incoterms) differ" in t
    assert "SO ship date is beyond the quoted lead time" in t
    assert "Export classification differs: Quote vs SO" in t
    assert "SO part number differs from quote" in t
    missing = t["Quoted items not on the order"]
    assert "SV-100-01" in missing.detail and "$6,000.00" in missing.detail
    assert "Each side claims its own terms and conditions" in t
    assert "SO number in file name looks transposed" in t
    assert "One line on one document equals several on the other" in t
    assert [f.id for f in r.findings] == [f"F{i:02d}" for i in range(1, len(r.findings) + 1)]
    sev = [f.severity for f in r.findings]
    assert sev == sorted(sev, key=["high", "medium", "low", "info"].index)


def test_identical_po_and_so_have_no_high_findings():
    d = example_documents()
    po = d["po"]
    so = copy.deepcopy(po)
    so.doc_type, so.sha256, so.filename = "so", "other", "so.pdf"
    so.data.customer_po_ref = po.data.number
    r = review(po, so, None)
    assert not [f for f in r.findings if f.severity == "high"], [f.title for f in r.findings]


def test_bundle_matching_both_directions():
    a = [LineItem(description="System", extended_price=129700)]
    b = [LineItem(description="Cell", extended_price=88500), LineItem(description="Press", extended_price=41200)]
    res = match_lines(a, b)
    assert res.matches[0].method == "bundle" and res.matches[0].b == [0, 1]
    res = match_lines(b, a)
    assert res.matches[0].method == "bundle" and res.matches[0].a == [0, 1]


def test_price_match_beats_misleading_description():
    a = [LineItem(description="ASSEMBLY CELL SYSTEM", extended_price=129700),
         LineItem(description="WORKCELL FRAME", extended_price=61400)]
    b = [LineItem(description="Custom Assembly Cell System", extended_price=61400),
         LineItem(description="Robot module", extended_price=88500),
         LineItem(description="Servo press", extended_price=41200)]
    res = match_lines(a, b)
    by_a = {tuple(m.a): (m.b, m.method) for m in res.matches}
    assert by_a[(1,)] == ([0], "price")
    assert by_a[(0,)] == ([1, 2], "bundle")


def test_model_comparer_used_and_failure_is_soft():
    from po_crosscheck.schemas import ClauseComparison

    d = example_documents()
    calls = []

    def comparer(topic, a, at, b, bt):
        calls.append((topic, a, b))
        return ClauseComparison(verdict="different", differences=["PO pays 60% at shipment; SO after acceptance."])

    r = review(d["po"], d["so"], d["quote"], comparer, "fake")
    assert ("payment terms", "PO", "SO") in calls
    assert any(f.method == "model" for f in r.findings)

    def broken(*args):
        raise RuntimeError("server down")

    r = review(d["po"], d["so"], d["quote"], broken, "fake")
    assert any(f.title == "Model comparison skipped" for f in r.findings)


def test_missing_price_is_not_reported_as_a_price_difference():
    d = example_documents()
    q = d["quote"]
    opt = next(l for l in q.data.lines if l.part_number == "SA-720-11")
    opt.extended_price = opt.unit_price = None   # the model failed to read the option's price
    r = review(d["po"], d["so"], q)
    assert not [f for f in r.findings if f.title == "SO price differs from quote"]


def test_payment_terms_compare_uses_text_as_printed():
    d = example_documents()
    seen = []

    def comparer(topic, a, at, b, bt):
        seen.append((at, bt))
        from po_crosscheck.schemas import ClauseComparison
        return ClauseComparison(verdict="same")

    review(d["po"], d["so"], d["quote"], comparer)
    assert seen and seen[0][0] == d["po"].data.payment_terms
