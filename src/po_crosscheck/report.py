"""Exports: Excel workbook, Markdown, JSON."""
from __future__ import annotations

import io
from datetime import datetime

from .matching import line_amount
from .schemas import ReviewResult

COLUMNS = ["ID", "Severity", "Category", "Title", "Detail", "Evidence", "Method", "Status", "Note"]


def _evidence(f) -> str:
    return "; ".join(f"{e.doc}{f' p.{e.page}' if e.page else ''} {e.field}: {e.value}" for e in f.evidence)


def to_markdown(result: ReviewResult) -> str:
    docs = result.documents
    head = ["# PO / SO / Quote review", "",
            f"Generated {datetime.now():%Y-%m-%d %H:%M}" + (f" · model: {result.model}" if result.model else " · rules only"), ""]
    for key in ("po", "so", "quote"):
        if key in docs:
            d = docs[key]
            head.append(f"- **{d.label}** {d.data.number or ''} — {d.filename}")
    counts = {s: sum(1 for f in result.findings if f.severity == s) for s in ("high", "medium", "low", "info")}
    head += ["", " · ".join(f"{k}: {v}" for k, v in counts.items()), ""]
    body = []
    for f in result.findings:
        status = "" if f.status == "open" else f" _({f.status})_"
        body += [f"## {f.id} [{f.severity.upper()}] {f.title}{status}", "", f.detail, ""]
        if f.evidence:
            body += [f"Evidence: {_evidence(f)}", ""]
        if f.note:
            body += [f"Note: {f.note}", ""]
        body += [f"_{f.category} · {f.method}_", ""]
    return "\n".join(head + body)


def to_xlsx(result: ReviewResult) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    fills = {"high": "F8D7DA", "medium": "FFF3CD", "low": "E2E3E5", "info": "D1ECF1"}
    wb = Workbook()
    ws = wb.active
    ws.title = "Findings"
    ws.append(COLUMNS)
    for c in ws[1]:
        c.font = Font(bold=True)
    for f in result.findings:
        ws.append([f.id, f.severity, f.category, f.title, f.detail, _evidence(f), f.method, f.status, f.note])
        ws.cell(ws.max_row, 2).fill = PatternFill("solid", fgColor=fills[f.severity])
    for col, width in zip("ABCDEFGHI", (6, 9, 12, 40, 70, 50, 8, 10, 30)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"

    for key in ("po", "so", "quote"):
        d = result.documents.get(key)
        if not d:
            continue
        s = wb.create_sheet(d.label)
        info = d.data
        for k in ("number", "revision", "date", "quote_ref", "customer_po_ref", "payment_terms",
                  "delivery_terms", "ship_via", "required_date", "subtotal", "tax_total", "total"):
            s.append([k, getattr(info, k)])
        s.append([])
        s.append(["Line", "Part number", "Description", "Qty", "Unit", "Unit price", "Amount", "Tax", "Date",
                  "Export", "Optional"])
        for ln in info.lines:
            s.append([ln.line, ln.part_number, ln.description, ln.quantity, ln.unit, ln.unit_price,
                      line_amount(ln), ln.tax, ln.date, ln.export_class, ln.optional])
        s.column_dimensions["A"].width = 18
        s.column_dimensions["C"].width = 50
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_json(result: ReviewResult, include_pages: bool = False) -> str:
    exclude = None if include_pages else {"documents": {"__all__": {"pages"}}}
    return result.model_dump_json(indent=2, exclude=exclude)
