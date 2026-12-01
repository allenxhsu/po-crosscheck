"""Data models shared by extraction, the rules engine, the UI and exports.

`ExtractedDocument` is the exact shape the language model fills in. Everything
else (page text, file hash, findings) is added by plain code.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

DocType = Literal["po", "so", "quote"]
DOC_LABELS: dict[str, str] = {"po": "PO", "so": "SO", "quote": "Quote"}


class _Lenient(BaseModel):
    # Models sometimes add keys we did not ask for; ignore them instead of failing.
    model_config = ConfigDict(extra="ignore")


class LineItem(_Lenient):
    line: Optional[str] = Field(None, description="Line number exactly as printed")
    part_number: Optional[str] = Field(None, description="Part number / item code / SKU, if printed")
    description: str = Field("", description="Item description, short")
    quantity: Optional[float] = None
    unit: Optional[str] = Field(None, description="Unit of measure, e.g. EA, DAYS")
    unit_price: Optional[float] = None
    extended_price: Optional[float] = Field(None, description="Line total before tax")
    tax: Optional[float] = Field(None, description="Tax amount printed for this line, if any")
    date: Optional[str] = Field(None, description="Due, need-by or ship date for this line, YYYY-MM-DD")
    export_class: Optional[str] = Field(None, description="ECCN / EAR99 printed for this line")
    optional: bool = Field(
        False,
        description="Quote only: true for optional/recommended items that are NOT part of the quoted total",
    )


class PaymentMilestone(_Lenient):
    percent: float = Field(..., description="Percent of order value, e.g. 40")
    trigger: str = Field(..., description="When it is due, e.g. 'with purchase order', 'after FAT'")


class ExtractedDocument(_Lenient):
    number: Optional[str] = Field(None, description="This document's own number (PO number, sales order number or quote number)")
    revision: Optional[str] = Field(None, description="Revision of this document, if printed")
    date: Optional[str] = Field(None, description="Issue date of this document, YYYY-MM-DD")
    buyer: Optional[str] = Field(None, description="Buying company")
    seller: Optional[str] = Field(None, description="Selling company")
    customer_po_ref: Optional[str] = Field(None, description="Customer PO number referenced (sales orders)")
    quote_ref: Optional[str] = Field(None, description="Quote/proposal number referenced, including revision")
    valid_until: Optional[str] = Field(None, description="Quote expiry date, YYYY-MM-DD")
    currency: Optional[str] = None
    ship_to: Optional[str] = None
    bill_to: Optional[str] = None
    payment_terms: Optional[str] = Field(None, description="Payment terms, copied as written")
    payment_milestones: list[PaymentMilestone] = Field(default_factory=list)
    delivery_terms: Optional[str] = Field(None, description="Incoterms / FOB / EXW terms as written")
    ship_via: Optional[str] = Field(None, description="Carrier, freight method or freight account")
    lead_time_weeks_min: Optional[float] = None
    lead_time_weeks_max: Optional[float] = None
    required_date: Optional[str] = Field(None, description="Header-level due/need/ship date, YYYY-MM-DD")
    subtotal: Optional[float] = None
    tax_total: Optional[float] = None
    freight: Optional[float] = None
    total: Optional[float] = None
    export_classification: Optional[str] = Field(None, description="Document-level ECCN / export control statement")
    special_requirements: list[str] = Field(
        default_factory=list,
        description="Notable obligations or flow-down clauses, one short phrase each",
    )
    lines: list[LineItem] = Field(default_factory=list)


class SourceDocument(BaseModel):
    """An extracted document plus the text it came from (for evidence and page references)."""

    doc_type: DocType
    filename: str = ""
    sha256: str = ""
    pages: list[str] = Field(default_factory=list)
    data: ExtractedDocument = Field(default_factory=ExtractedDocument)
    extraction_notes: list[str] = Field(default_factory=list)

    @property
    def label(self) -> str:
        return DOC_LABELS[self.doc_type]


class Evidence(BaseModel):
    doc: str  # "PO" | "SO" | "Quote"
    field: str
    value: str
    page: Optional[int] = None  # 1-based


Severity = Literal["high", "medium", "low", "info"]
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}


class Finding(BaseModel):
    id: str
    severity: Severity
    category: str
    title: str
    detail: str
    evidence: list[Evidence] = Field(default_factory=list)
    method: Literal["rule", "model"] = "rule"
    status: Literal["open", "accepted", "dismissed"] = "open"
    note: str = ""


class ClauseComparison(_Lenient):
    verdict: Literal["same", "different", "unclear"]
    differences: list[str] = Field(default_factory=list, description="Each concrete difference, one sentence each")


class ReviewResult(BaseModel):
    findings: list[Finding]
    documents: dict[str, SourceDocument]
    model: Optional[str] = None
