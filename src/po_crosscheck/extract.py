"""Document extraction: page text -> ExtractedDocument via the local model."""
from __future__ import annotations

from typing import Optional

from .llm import LLMClient
from .normalize import iso
from .pdftext import select_pages
from .schemas import ClauseComparison, ExtractedDocument, SourceDocument

SYSTEM = (
    "You extract data from purchasing documents into JSON. Copy values exactly as printed; "
    "do not calculate, infer or invent anything. Money values are plain numbers without "
    "currency symbols or commas. Dates are YYYY-MM-DD. Use null for anything not printed."
)

DOC_INSTRUCTIONS = {
    "po": (
        "This is a customer PURCHASE ORDER. `number` is the PO number. `quote_ref` is the supplier "
        "quote/proposal it references (keep the revision suffix). `lines` are the ordered line "
        "items with their printed line tax and due date. `special_requirements` lists notable "
        "obligations placed on the seller (quality clauses, FAT/SAT conditions, invoicing rules, "
        "security, flow-downs, rejection of seller terms) as short phrases."
    ),
    "so": (
        "This is a supplier SALES ORDER / order acknowledgement. `number` is the sales order number. "
        "`customer_po_ref` is the customer's PO number. `quote_ref` is the quote it was entered from. "
        "`lines` are every sales-order line with part number, price and ship date. Text such as "
        "'EAR99', 'TBD EAR99' or an ECCN like '3A001' printed under or beside a line is that line's "
        "export_class — copy it exactly."
    ),
    "quote": (
        "This is a supplier QUOTE / PROPOSAL. `number` is the quote number and `revision` its revision. "
        "Take `lines` from the pricing table or ordering guide. Also add priced optional or "
        "recommended items as lines with optional=true (they are not part of the quoted total), with "
        "their printed price in both unit_price and extended_price and quantity 1. "
        "Put part numbers of optional items in part_number when printed anywhere in the text. "
        "`subtotal` is the equipment subtotal and `total` the grand total as printed. "
        "`export_classification` is any ECCN/export statement."
    ),
}

_DATE_FIELDS = ("date", "valid_until", "required_date")


def format_pages(pages: list[str], indices: list[int]) -> str:
    return "\n\n".join(f"=== Page {i + 1} of {len(pages)} ===\n{pages[i]}" for i in indices)


def postprocess(data: ExtractedDocument) -> ExtractedDocument:
    for f in _DATE_FIELDS:
        setattr(data, f, iso(getattr(data, f)))
    for line in data.lines:
        line.date = iso(line.date)
    return data


def extract_document(client: LLMClient, doc_type: str, pages: list[str], filename: str = "",
                     sha256: str = "", max_chars: int = 24000) -> SourceDocument:
    indices = select_pages(pages, doc_type, max_chars=max_chars)
    user = f"{DOC_INSTRUCTIONS[doc_type]}\n\nDocument text:\n{format_pages(pages, indices)}"
    data = client.chat_model(SYSTEM, user, ExtractedDocument, name=f"{doc_type}_extraction")
    notes = []
    if len(indices) < len(pages):
        notes.append(f"Model read pages {', '.join(str(i + 1) for i in indices)} of {len(pages)}.")
    return SourceDocument(doc_type=doc_type, filename=filename, sha256=sha256, pages=pages,
                          data=postprocess(data), extraction_notes=notes)


COMPARE_SYSTEM = (
    "You compare commercial terms from two purchasing documents. Say 'same' only if the "
    "obligations are identical (percentages, triggers, timing, who pays, where title/risk "
    "passes). Wording or formatting differences alone do not count. List each concrete "
    "difference as one sentence naming both documents. Before listing a difference, check "
    "that the words really are missing or different in the other text; never claim something "
    "is absent if it appears in both. If unsure, answer 'unclear'."
)


def compare_clause(client: LLMClient, topic: str, a_label: str, a_text: Optional[str],
                   b_label: str, b_text: Optional[str]) -> ClauseComparison:
    user = (f"Topic: {topic}\n\n{a_label} says:\n{a_text or '(not stated)'}\n\n"
            f"{b_label} says:\n{b_text or '(not stated)'}")
    return client.chat_model(COMPARE_SYSTEM, user, ClauseComparison, name="clause_comparison")
