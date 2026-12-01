"""Turn a PDF (or text file) into per-page text, and pick the pages worth sending to the model."""
from __future__ import annotations

import hashlib
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path


class ScannedPDFError(RuntimeError):
    pass


def _tidy(text: str) -> str:
    lines = [re.sub(r" {3,}", "   ", ln.rstrip()) for ln in text.splitlines()]
    out, blank = [], 0
    for ln in lines:
        blank = blank + 1 if not ln.strip() else 0
        if blank <= 1:
            out.append(ln)
    return "\n".join(out).strip()


def _pdfplumber_pages(data: bytes) -> list[str]:
    import pdfplumber  # pure Python, works on every OS

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            try:
                txt = page.extract_text(layout=True) or ""
            except Exception:
                txt = page.extract_text() or ""
            pages.append(_tidy(txt))
    return pages


def _pypdf_pages(data: bytes) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return [_tidy(p.extract_text() or "") for p in reader.pages]


def _pdftotext_pages(data: bytes) -> list[str]:
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("pdftotext not installed")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        out = subprocess.run([exe, "-layout", str(src), "-"], capture_output=True, check=True)
    return [_tidy(p) for p in out.stdout.decode("utf-8", "replace").split("\f") if p.strip()]


def pdf_pages(data: bytes) -> list[str]:
    errors = []
    for fn in (_pdfplumber_pages, _pypdf_pages, _pdftotext_pages):
        try:
            pages = fn(data)
            if pages:
                return pages
        except Exception as exc:  # try the next extractor
            errors.append(f"{fn.__name__}: {exc}")
    raise RuntimeError("Could not read PDF text. " + "; ".join(errors))


def read_document(data: bytes, filename: str) -> tuple[list[str], str]:
    """Return (pages, sha256). Text files become a single page; form feeds split pages."""
    sha = hashlib.sha256(data).hexdigest()
    name = filename.lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        pages = pdf_pages(data)
        chars = sum(len(p.strip()) for p in pages)
        if pages and chars / len(pages) < 10:  # a scan has (almost) no text layer
            raise ScannedPDFError(
                f"{filename} has almost no text layer (it looks scanned). Run OCR first, e.g. "
                "`ocrmypdf in.pdf out.pdf`, or convert it with Docling, then load the result."
            )
        return pages, sha
    text = data.decode("utf-8", "replace")
    return [_tidy(p) for p in text.split("\f")] or [""], sha


# Words that mark the pages that carry commercial content.
_KEYWORDS = {
    "common": ["total", "price", "qty", "quantity", "payment", "terms", "ship", "delivery", "due",
               "tax", "subtotal", "invoice", "order", "line", "part"],
    "quote": ["ordering guide", "quote no", "valid until", "lead time", "revision", "option",
              "eccn", "export", "warranty", "acceptance", "fat", "sat", "installation"],
    "po": ["purchase order", "confirmation", "ship to", "bill to", "conditions", "quote"],
    "so": ["sales order", "acknowledgement", "acknowledgment", "customer reference", "ship date"],
}


def select_pages(pages: list[str], doc_type: str, max_chars: int = 24000) -> list[int]:
    """Indices (0-based) of the pages to send to the model, in document order.

    Short documents are sent whole. Long ones (e.g. a 28-page proposal) are trimmed to
    the pages with prices and commercial terms, so a 4B model stays accurate and fast.
    """
    if sum(len(p) for p in pages) <= max_chars:
        return list(range(len(pages)))
    words = _KEYWORDS["common"] + _KEYWORDS.get(doc_type, [])

    def score(i: int) -> float:
        low = pages[i].lower()
        s = sum(low.count(w) for w in words)
        s += 3 * len(re.findall(r"\$\s?\d", pages[i]))
        if i == 0:
            s += 1000  # cover page carries numbers, dates and parties
        return s

    chosen, used = [], 0
    for i in sorted(range(len(pages)), key=score, reverse=True):
        if score(i) <= 0:
            continue
        if used + len(pages[i]) > max_chars and chosen:
            continue
        chosen.append(i)
        used += len(pages[i])
    return sorted(chosen)
