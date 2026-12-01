"""The review itself: deterministic checks, plus model-assisted clause comparison.

Every number, sum, date and identifier is checked here in plain Python. The language
model is only asked whether two pieces of contract wording mean the same thing.
"""
from __future__ import annotations

import re
from datetime import timedelta
from typing import Callable, Optional

from .matching import MatchResult, line_amount, match_lines
from .normalize import (close, digits, export_codes, incoterm, is_tbd, locate, money, norm_id,
                        parse_date, same_rev, similarity, split_quote_id, tax_rate)
from .schemas import (SEVERITY_ORDER, Evidence, Finding, ReviewResult, SourceDocument)

Comparer = Callable[[str, str, Optional[str], str, Optional[str]], "object"]


def _pct(rate: float) -> str:
    return f"{rate * 100:.4f}".rstrip("0").rstrip(".") + "%"


class Review:
    def __init__(self, po: Optional[SourceDocument], so: Optional[SourceDocument],
                 quote: Optional[SourceDocument], comparer: Optional[Comparer] = None):
        self.po, self.so, self.quote = po, so, quote
        self.docs = [d for d in (po, so, quote) if d is not None]
        self.comparer = comparer
        self.findings: list[Finding] = []
        self.model_errors: list[str] = []

    # ---- helpers --------------------------------------------------------------------
    def ev(self, doc: SourceDocument, field: str, value) -> Evidence:
        shown = money(value) if isinstance(value, float) else re.sub(r"\s+", " ", str(value))
        return Evidence(doc=doc.label, field=field, value=shown, page=locate(doc.pages, value))

    def add(self, severity: str, category: str, title: str, detail: str,
            evidence: Optional[list[Evidence]] = None, method: str = "rule") -> Finding:
        f = Finding(id="", severity=severity, category=category, title=title, detail=detail,
                    evidence=evidence or [], method=method)
        self.findings.append(f)
        return f

    @staticmethod
    def line_name(doc: SourceDocument, i: int) -> str:
        ln = doc.data.lines[i]
        tag = ln.line or str(i + 1)
        pn = f" {ln.part_number}" if ln.part_number else ""
        desc = (ln.description or "").strip().split("\n")[0][:60]
        return f"{doc.label} line {tag}{pn} ({desc})"

    # ---- runner -----------------------------------------------------------------------
    def run(self) -> list[Finding]:
        for d in self.docs:
            self.check_internal_math(d)
            self.check_grounding(d)
            self.check_filename(d)
        self.check_duplicates()
        self.check_references()
        if self.po and self.so:
            self.check_po_vs_so_lines()
            self.check_totals_and_tax()
        if self.quote and (self.so or self.po):
            self.check_quote_coverage()
        self.check_dates()
        self.check_payment_terms()
        self.check_delivery_terms()
        self.check_terms_conditions()
        self.check_export()
        self.findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.category))
        for n, f in enumerate(self.findings, start=1):
            f.id = f"F{n:02d}"
        return self.findings

    # ---- per-document checks ----------------------------------------------------------
    def check_internal_math(self, d: SourceDocument):
        data = d.data
        for i, ln in enumerate(data.lines):
            if None not in (ln.unit_price, ln.quantity, ln.extended_price):
                if not close(ln.unit_price * ln.quantity, ln.extended_price, 0.02):
                    self.add("medium", "pricing", f"{d.label} line math does not add up",
                             f"{self.line_name(d, i)}: {ln.quantity:g} × {money(ln.unit_price)} ≠ "
                             f"{money(ln.extended_price)}.",
                             [self.ev(d, "extended_price", ln.extended_price)])
        base = [line_amount(l) for l in data.lines if not l.optional]
        if base and all(a is not None for a in base):
            s = round(sum(base), 2)
            targets = [data.subtotal]
            if data.total is not None:
                targets.append(data.total - (data.tax_total or 0) - (data.freight or 0))
                if d.doc_type == "quote":
                    targets.append(data.total)  # quotes often total equipment + services
            targets = [t for t in targets if t is not None]
            if targets and not any(close(s, t, 0.02) for t in targets):
                self.add("medium", "pricing", f"{d.label} lines do not add up to its stated total",
                         f"Sum of {d.label} line amounts is {money(s)}; the document states "
                         f"subtotal {money(data.subtotal)}, total {money(data.total)}. "
                         "Either a line was missed during extraction or the document has an error.",
                         [self.ev(d, "subtotal", data.subtotal)] if data.subtotal else [])
        if None not in (data.subtotal, data.total) and data.tax_total is not None:
            expect = data.subtotal + (data.tax_total or 0) + (data.freight or 0)
            if not close(expect, data.total, 0.02) and d.doc_type != "quote":
                self.add("medium", "pricing", f"{d.label} subtotal + tax + freight ≠ total",
                         f"{money(data.subtotal)} + {money(data.tax_total)} + {money(data.freight or 0)} = "
                         f"{money(expect)}, but the total reads {money(data.total)}.",
                         [self.ev(d, "total", data.total)])

    def check_grounding(self, d: SourceDocument):
        """Flag extracted values that do not appear anywhere in the source text."""
        if not d.pages or not any(p.strip() for p in d.pages):
            return
        data, missing = d.data, []
        checks = [("number", data.number), ("subtotal", data.subtotal), ("total", data.total),
                  ("tax_total", data.tax_total)]
        for i, ln in enumerate(data.lines):
            checks += [(f"line {ln.line or i + 1} part_number", ln.part_number),
                       (f"line {ln.line or i + 1} price", line_amount(ln))]
        for field, value in checks:
            if value in (None, "", 0):
                continue
            if locate(d.pages, value) is None:
                missing.append(f"{field} = {money(value) if isinstance(value, float) else value}")
        if missing:
            self.add("low", "extraction", f"{d.label}: some extracted values were not found in the text",
                     "Check these against the document (the model may have misread them): "
                     + "; ".join(missing) + ".")

    def check_filename(self, d: SourceDocument):
        num = digits(d.data.number)
        if len(num) < 5 or not d.filename:
            return
        for tok in re.findall(r"\d+", d.filename):
            if len(tok) == len(num) and tok != num:
                if sorted(tok) == sorted(num):
                    self.add("low", "identifiers", f"{d.label} number in file name looks transposed",
                             f"File name '{d.filename}' shows {tok}, the document says {d.data.number}.",
                             [self.ev(d, "number", d.data.number)])
                return

    def check_duplicates(self):
        seen: dict[str, SourceDocument] = {}
        for d in self.docs:
            if d.sha256 and d.sha256 in seen:
                self.add("medium", "identifiers", "Same file loaded twice",
                         f"The {seen[d.sha256].label} and {d.label} files are byte-identical.")
            seen.setdefault(d.sha256, d)

    # ---- cross-document checks ---------------------------------------------------------
    def check_references(self):
        po, so, q = self.po, self.so, self.quote
        if po and so and so.data.customer_po_ref and po.data.number:
            if norm_id(so.data.customer_po_ref) != norm_id(po.data.number):
                self.add("high", "identifiers", "SO does not reference this PO number",
                         f"SO customer reference is {so.data.customer_po_ref}; PO number is {po.data.number}.",
                         [self.ev(so, "customer_po_ref", so.data.customer_po_ref),
                          self.ev(po, "number", po.data.number)])
        if q and q.data.number:
            q_base, q_rev = split_quote_id(q.data.number, q.data.revision)
            for d in (po, so):
                if not d or not d.data.quote_ref:
                    continue
                base, rev = split_quote_id(d.data.quote_ref)
                ev = [self.ev(d, "quote_ref", d.data.quote_ref), self.ev(q, "number", q.data.number)]
                if norm_id(base) != norm_id(q_base):
                    if digits(base) and digits(base) == digits(q_base):
                        self.add("low", "identifiers", f"Quote number written differently on {d.label}",
                                 f"{d.label} cites {d.data.quote_ref}; the quote itself is {q.data.number}. "
                                 "Same digits, different prefix — likely a typo, but keep documents consistent.",
                                 ev)
                    else:
                        self.add("high", "identifiers", f"{d.label} references a different quote",
                                 f"{d.label} cites {d.data.quote_ref}; the quote loaded is {q.data.number}.", ev)
                        continue
                if rev and q_rev and not same_rev(rev, q_rev):
                    extra = ""
                    dd, qd = parse_date(d.data.date), parse_date(q.data.date)
                    if dd and qd and dd < qd:
                        extra = (f" The {d.label} ({dd.isoformat()}) is dated before quote rev {q_rev} "
                                 f"({qd.isoformat()}), so it was placed against the older revision.")
                    self.add("high", "identifiers", f"{d.label} references quote rev {rev}, quote loaded is rev {q_rev}",
                             f"Terms that changed between revisions may not be agreed by the buyer.{extra}", ev)
        elif po and so and po.data.quote_ref and so.data.quote_ref:
            a, b = split_quote_id(po.data.quote_ref), split_quote_id(so.data.quote_ref)
            if norm_id(a[0]) != norm_id(b[0]) or not same_rev(a[1], b[1]):
                self.add("high", "identifiers", "PO and SO reference different quotes/revisions",
                         f"PO: {po.data.quote_ref}; SO: {so.data.quote_ref}.",
                         [self.ev(po, "quote_ref", po.data.quote_ref), self.ev(so, "quote_ref", so.data.quote_ref)])
        if q and po:
            valid, placed = parse_date(q.data.valid_until), parse_date(po.data.date)
            if valid and placed and placed > valid:
                self.add("medium", "identifiers", "PO placed after the quote expired",
                         f"Quote valid until {valid}; PO dated {placed}.",
                         [self.ev(q, "valid_until", q.data.valid_until)])

    def check_po_vs_so_lines(self):
        po, so = self.po, self.so
        a, b = po.data.lines, so.data.lines
        if not a or not b:
            return
        res = match_lines(a, b)
        self._po_so = res
        mapping = []
        for m in res.matches:
            left = " + ".join(self.line_name(po, i) for i in m.a)
            right = " + ".join(self.line_name(so, j) for j in m.b)
            mapping.append(f"{left} ↔ {right} [{m.method.replace('_', ' ')}]")
            if m.method == "bundle":
                self.add("info", "pricing", "One line on one document equals several on the other",
                         f"{left} = {right} (amounts add up exactly). Confirm the split is intended; "
                         "invoices and receiving will reference different line numbers.",
                         [self.ev(po, "line amount", line_amount(a[i])) for i in m.a]
                         + [self.ev(so, "line amount", line_amount(b[j])) for j in m.b])
                continue
            i, j = m.a[0], m.b[0]
            la, lb = a[i], b[j]
            if (m.method in ("part_number", "description") and None not in (line_amount(la), line_amount(lb))
                    and not close(line_amount(la), line_amount(lb))):
                self.add("high", "pricing", "Line price differs between PO and SO",
                         f"{self.line_name(po, i)}: {money(line_amount(la))} vs {self.line_name(so, j)}: "
                         f"{money(line_amount(lb))}.",
                         [self.ev(po, "line amount", line_amount(la)), self.ev(so, "line amount", line_amount(lb))])
            if la.quantity is not None and lb.quantity is not None and not close(la.quantity, lb.quantity):
                self.add("high", "pricing", "Quantity differs between PO and SO",
                         f"{self.line_name(po, i)} qty {la.quantity:g} vs {self.line_name(so, j)} qty {lb.quantity:g}.")
            if m.method == "price" and similarity(la.description, lb.description) < 0.3:
                self.add("low", "pricing", "Same price, different description",
                         f"{self.line_name(po, i)} and {self.line_name(so, j)} match only by amount "
                         f"({money(line_amount(la))}). Confirm they are the same item.",
                         [self.ev(po, "description", la.description[:40]), self.ev(so, "description", lb.description[:40])])
        for i in res.unmatched_a:
            self.add("high", "scope", "PO line not found on SO",
                     f"{self.line_name(po, i)}, {money(line_amount(a[i]))}.",
                     [self.ev(po, "line amount", line_amount(a[i]))])
        for j in res.unmatched_b:
            self.add("high", "scope", "SO line not found on PO",
                     f"{self.line_name(so, j)}, {money(line_amount(b[j]))}.",
                     [self.ev(so, "line amount", line_amount(b[j]))])
        if mapping:
            self.add("info", "pricing", "How PO lines map to SO lines", "\n".join(mapping))

    def check_totals_and_tax(self):
        po, so = self.po.data, self.so.data
        P, S = self.po, self.so
        if po.subtotal is not None and so.subtotal is not None and not close(po.subtotal, so.subtotal):
            self.add("high", "pricing", "Subtotals differ",
                     f"PO {money(po.subtotal)} vs SO {money(so.subtotal)} "
                     f"(difference {money(so.subtotal - po.subtotal)}).",
                     [self.ev(P, "subtotal", po.subtotal), self.ev(S, "subtotal", so.subtotal)])
        tax_diff = None
        if po.tax_total is not None and so.tax_total is not None and not close(po.tax_total, so.tax_total, 0.5):
            tax_diff = so.tax_total - po.tax_total

            def rates(doc) -> str:
                groups: dict[str, list[float]] = {}
                for ln in doc.lines:
                    amt = line_amount(ln)
                    if ln.tax is not None and amt:
                        groups.setdefault(_pct(tax_rate(ln.tax, amt)), []).append(amt)
                if groups:
                    return ", ".join(f"{r} on {len(v)} line{'s' * (len(v) > 1)} ({money(sum(v))})"
                                     for r, v in groups.items())
                if doc.subtotal:
                    return f"{_pct(tax_rate(doc.tax_total, doc.subtotal))} of subtotal"
                return "rate unknown"

            detail = (f"PO tax {money(po.tax_total)} — {rates(po)}. SO tax {money(so.tax_total)} — {rates(so)}. "
                      f"Difference {money(tax_diff)}. Different rates usually mean an exemption "
                      "(e.g. a manufacturing or resale exemption certificate) is applied on one side only.")
            if po.total is not None and so.total is not None and close(so.total - po.total, tax_diff, 0.02):
                detail += f" This fully explains the {money(so.total - po.total)} gap in order totals."
            self.add("high", "tax", "Sales tax differs between PO and SO", detail,
                     [self.ev(P, "tax_total", po.tax_total), self.ev(S, "tax_total", so.tax_total)])
        if po.total is not None and so.total is not None and not close(po.total, so.total):
            if not (tax_diff is not None and close(so.total - po.total, tax_diff, 0.02)):
                self.add("high", "pricing", "Order totals differ",
                         f"PO {money(po.total)} vs SO {money(so.total)} (difference {money(so.total - po.total)}).",
                         [self.ev(P, "total", po.total), self.ev(S, "total", so.total)])

    def check_quote_coverage(self):
        q = self.quote
        order = self.so or self.po
        res: MatchResult = match_lines(q.data.lines, order.data.lines)
        for m in res.matches:
            if m.method == "bundle":
                continue
            i, j = m.a[0], m.b[0]
            ql, ol = q.data.lines[i], order.data.lines[j]
            if ql.optional:
                self.add("info", "scope", f"Optional quote item ordered on {order.label}",
                         f"{self.line_name(order, j)} matches optional {self.line_name(q, i)} "
                         f"({money(line_amount(ql))}).")
            if ql.part_number and ol.part_number and norm_id(ql.part_number) != norm_id(ol.part_number):
                self.add("medium", "scope", f"{order.label} part number differs from quote",
                         f"Quote lists {ql.part_number} for '{ql.description[:50]}'; {order.label} has "
                         f"{ol.part_number} ('{ol.description[:50]}') at the same price. Confirm the "
                         "configuration (capacity, accessories) matches what was quoted.",
                         [self.ev(q, "part_number", ql.part_number), self.ev(order, "part_number", ol.part_number)])
            if (m.method in ("part_number", "description") and None not in (line_amount(ql), line_amount(ol))
                    and not close(line_amount(ql), line_amount(ol))):
                self.add("high", "pricing", f"{order.label} price differs from quote",
                         f"{self.line_name(q, i)} {money(line_amount(ql))} vs {self.line_name(order, j)} "
                         f"{money(line_amount(ol))}.",
                         [self.ev(q, "line amount", line_amount(ql)), self.ev(order, "line amount", line_amount(ol))])
        missing = [i for i in res.unmatched_a if not q.data.lines[i].optional]
        if missing:
            # Is the item on the other order document either?
            other = self.po if order is self.so else None
            other_res = match_lines([q.data.lines[i] for i in missing], other.data.lines) if other else None
            names = []
            for k, i in enumerate(missing):
                on_other = other_res and any(k in m.a for m in other_res.matches)
                where = f"not on {order.label}" + ("" if not other else (f", but on {other.label}" if on_other
                                                                         else f" or {other.label}"))
                names.append(f"{self.line_name(q, i)} {money(line_amount(q.data.lines[i]))} — {where}")
            total = sum(line_amount(q.data.lines[i]) or 0 for i in missing)
            hint = ""
            terms = " ".join(filter(None, [(self.po.data.payment_terms if self.po else None),
                                           (self.so.data.payment_terms if self.so else None)]))
            terms += " ".join(m.trigger for d in (self.po, self.so) if d for m in d.data.payment_milestones)
            if re.search(r"install|SAT|site accept", terms, re.I):
                hint = (" Note: the payment terms refer to installation/site acceptance, "
                        "so confirm who is buying the installation.")
            self.add("medium", "scope", "Quoted items not on the order",
                     "\n".join(names) + f"\nTotal not ordered: {money(total)}.{hint}",
                     [self.ev(q, "line amount", line_amount(q.data.lines[i])) for i in missing])
        for j in res.unmatched_b:
            self.add("medium", "scope", f"{order.label} line not found in quote",
                     f"{self.line_name(order, j)}, {money(line_amount(order.data.lines[j]))}.")

    def check_dates(self):
        po, so, q = self.po, self.so, self.quote
        if not (po and so):
            return
        res = getattr(self, "_po_so", None)
        slips = []
        if res:
            for m in res.matches:
                need = min(filter(None, (parse_date(po.data.lines[i].date) for i in m.a)), default=None)
                ship = max(filter(None, (parse_date(so.data.lines[j].date) for j in m.b)), default=None)
                if need and ship and ship > need:
                    slips.append((ship - need).days)
        need = parse_date(po.data.required_date) or min(
            filter(None, (parse_date(l.date) for l in po.data.lines)), default=None)
        ship = parse_date(so.data.required_date) or max(
            filter(None, (parse_date(l.date) for l in so.data.lines)), default=None)
        if (slips or (need and ship and ship > need)) and need and ship:
            days = max(slips) if slips else (ship - need).days
            self.add("high", "dates", "SO ship date is later than the PO due date",
                     f"PO due {need}; SO ship {ship} ({days} days late"
                     f"{', on ' + str(len(slips)) + ' matched line(s)' if slips else ''}).",
                     [self.ev(po, "due date", need.strftime("%m/%d/%y")),
                      self.ev(so, "ship date", f"{ship.month}/{ship.day}/{ship.year}")])
        if q and po.data.date and ship and q.data.lead_time_weeks_max:
            placed = parse_date(po.data.date)
            if placed:
                latest = placed + timedelta(weeks=q.data.lead_time_weeks_max)
                if ship > latest:
                    self.add("medium", "dates", "SO ship date is beyond the quoted lead time",
                             f"PO {placed} + {q.data.lead_time_weeks_max:g} weeks = {latest}; SO ships {ship}.")

    def _milestones(self, d: SourceDocument) -> str:
        ms = d.data.payment_milestones
        parts = [f"{m.percent:g}% {m.trigger}" for m in ms]
        return "; ".join(parts) if parts else ""

    def _terms_text(self, d: SourceDocument) -> str:
        # Compare the wording as printed; the milestone list is only a fallback summary.
        return (d.data.payment_terms or self._milestones(d) or "").strip()

    def _compare(self, topic: str, a: SourceDocument, a_text: str, b: SourceDocument, b_text: str,
                 severity: str, category: str) -> bool:
        """Ask the model; returns True if it produced a verdict."""
        if not self.comparer:
            return False
        try:
            r = self.comparer(topic, a.label, a_text, b.label, b_text)
        except Exception as exc:  # model down or bad output: fall back to rules only
            self.model_errors.append(f"{topic} ({a.label} vs {b.label}): {exc}")
            return False
        if r.verdict == "different":
            self.add(severity, category, f"{topic.capitalize()} differ: {a.label} vs {b.label}",
                     "\n".join(f"• {x}" for x in r.differences) or "The model judged them different.",
                     [Evidence(doc=a.label, field=topic, value=a_text[:300]),
                      Evidence(doc=b.label, field=topic, value=b_text[:300])], method="model")
        elif r.verdict == "unclear":
            self.add("low", category, f"Check {topic}: {a.label} vs {b.label}",
                     "The model could not tell whether these say the same thing.\n"
                     + "\n".join(f"• {x}" for x in r.differences),
                     [Evidence(doc=a.label, field=topic, value=a_text[:300]),
                      Evidence(doc=b.label, field=topic, value=b_text[:300])], method="model")
        return True

    def check_payment_terms(self):
        pairs = [(self.po, self.so), (self.quote, self.so if self.so else self.po)]
        for a, b in pairs:
            if not a or not b:
                continue
            pa = sorted(m.percent for m in a.data.payment_milestones)
            pb = sorted(m.percent for m in b.data.payment_milestones)
            if pa and pb and pa != pb:
                self.add("high", "terms", f"Payment split differs: {a.label} vs {b.label}",
                         f"{a.label}: {self._milestones(a)}\n{b.label}: {self._milestones(b)}")
                continue
            ta, tb = self._terms_text(a), self._terms_text(b)
            if not ta or not tb:
                continue
            if self._compare("payment terms", a, ta, b, tb, "high" if a is self.po else "medium", "terms"):
                continue
            if similarity(ta, tb) < 0.9:
                self.add("medium", "terms", f"Payment terms worded differently: {a.label} vs {b.label}",
                         f"{a.label}: {ta}\n{b.label}: {tb}\n(Run with a model to judge whether the "
                         "obligations differ, or review manually.)")

    def check_delivery_terms(self):
        po, so = self.po, self.so
        if not (po and so):
            return
        ia, ib = incoterm(po.data.delivery_terms), incoterm(so.data.delivery_terms)
        if ia and ib and ia != ib:
            self.add("high", "terms", "Delivery terms (Incoterms) differ",
                     f"PO: {po.data.delivery_terms}; SO: {so.data.delivery_terms}.",
                     [self.ev(po, "delivery_terms", po.data.delivery_terms),
                      self.ev(so, "delivery_terms", so.data.delivery_terms)])
        elif po.data.delivery_terms and so.data.delivery_terms and (ia is None) != (ib is None):
            self.add("low", "terms", "Delivery terms stated differently",
                     f"PO: '{po.data.delivery_terms}'; SO: '{so.data.delivery_terms}'. "
                     "Only one names an Incoterm; confirm where title and risk transfer.")
        if po.data.ship_via and not is_tbd(po.data.ship_via) and is_tbd(so.data.ship_via):
            self.add("low", "terms", "PO shipping instructions not carried to SO",
                     f"PO: '{po.data.ship_via}'; SO ship via: '{so.data.ship_via or 'blank'}'.",
                     [self.ev(po, "ship_via", po.data.ship_via)])

    def check_terms_conditions(self):
        po, so = self.po, self.so
        if po:
            reqs = po.data.special_requirements
            if reqs:
                self.add("info", "terms", "PO requirements to confirm on the acknowledgement",
                         "\n".join(f"• {r}" for r in reqs[:25]))
        if po and so:
            po_text, so_text = " ".join(po.pages), " ".join(so.pages)
            rejects = re.search(r"(conflicting|additional or different)[^.]{0,120}(rejected|not accepted)",
                                po_text, re.I | re.S)
            seller_terms = None
            for pat in (r"(general terms[^.]{0,60})", r"(terms and conditions (?:of|for the) sale[^.]{0,40})",
                        r"(subject to (?:the )?(?:seller|vendor|supplier)[^.]{0,60}terms)"):
                seller_terms = re.search(pat, so_text, re.I | re.S)
                if seller_terms:
                    break
            if rejects and seller_terms:
                self.add("medium", "terms", "Each side claims its own terms and conditions",
                         "The PO rejects conflicting seller terms, and the SO states it is subject to the "
                         "seller's terms. Resolve which terms govern before acknowledging.",
                         [Evidence(doc="PO", field="T&C", value=re.sub(r"\s+", " ", rejects.group(0))[:160],
                                   page=locate(po.pages, rejects.group(1))),
                          Evidence(doc="SO", field="T&C", value=re.sub(r"\s+", " ", seller_terms.group(0))[:160],
                                   page=locate(so.pages, seller_terms.group(1)[:20]))])

    def check_export(self):
        codes: dict[str, tuple[SourceDocument, set[str], list[str]]] = {}
        for d in self.docs:
            found = export_codes(d.data.export_classification)
            tbd = []
            for i, ln in enumerate(d.data.lines):
                found |= export_codes(ln.export_class)
                if ln.export_class and re.search(r"TBD", ln.export_class, re.I):
                    tbd.append(f"{self.line_name(d, i)}: '{ln.export_class}'")
            codes[d.label] = (d, found, tbd)
            if tbd:
                self.add("low", "export", f"Export classification marked TBD on {d.label}", "\n".join(tbd))
        if "Quote" in codes:
            qd, qc, _ = codes["Quote"]
            for label in ("SO", "PO"):
                if label in codes:
                    d, c, _ = codes[label]
                    if qc and c and not c <= qc:
                        self.add("medium", "export", f"Export classification differs: Quote vs {label}",
                                 f"Quote: {', '.join(sorted(qc))}; {label}: {', '.join(sorted(c))}. "
                                 "Confirm with trade compliance before shipping.",
                                 [Evidence(doc="Quote", field="ECCN", value=", ".join(sorted(qc)),
                                           page=locate(qd.pages, sorted(qc)[0])),
                                  Evidence(doc=label, field="ECCN", value=", ".join(sorted(c)),
                                           page=locate(d.pages, sorted(c)[0]))])


def review(po: Optional[SourceDocument], so: Optional[SourceDocument], quote: Optional[SourceDocument],
           comparer: Optional[Comparer] = None, model_name: Optional[str] = None) -> ReviewResult:
    r = Review(po, so, quote, comparer)
    findings = r.run()
    if r.model_errors:
        findings.append(Finding(id=f"F{len(findings) + 1:02d}", severity="info", category="model",
                                title="Model comparison skipped",
                                detail="Rule-based checks still ran. " + " | ".join(r.model_errors)[:800]))
    docs = {d.doc_type: d for d in (po, so, quote) if d}
    return ReviewResult(findings=findings, documents=docs, model=model_name)
