"""Small, dependency-free normalizers used by the rules engine."""
from __future__ import annotations

import re
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Iterable, Optional

_MONTHS = {m.lower(): i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], start=1)}

_DATE_FORMATS = [
    "%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%m-%d-%y", "%d-%b-%Y", "%d-%b-%y",
    "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y", "%Y/%m/%d",
]


def parse_date(value: Optional[str]) -> Optional[date]:
    """Parse the date formats commonly printed on POs, SOs and quotes."""
    if not value:
        return None
    s = re.sub(r"\bSept\b", "Sep", str(value).strip()).replace(".", "")
    s = re.sub(r"\s+", " ", s)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    return None


def iso(value: Optional[str]) -> Optional[str]:
    d = parse_date(value)
    return d.isoformat() if d else value


def money(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"${value:,.2f}"


def close(a: Optional[float], b: Optional[float], tol: float = 0.01) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def norm_id(value: Optional[str]) -> str:
    """Uppercase and drop everything except letters and digits."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def digits(value: Optional[str]) -> str:
    return re.sub(r"\D", "", value or "")


_REV_RE = re.compile(r"^(?P<base>.+?)[\s\-_/]*(?:REV(?:ISION)?\.?\s*)?(?P<rev>[0-9]{1,2}|[A-Z])$", re.I)


def split_quote_id(value: Optional[str], revision: Optional[str] = None) -> tuple[str, Optional[str]]:
    """Split 'QT-4410-0021-02' into ('QT-4410-0021', '02').

    A trailing 1-2 digit or single-letter segment after a separator is treated as the
    revision. An explicit `revision` argument wins.
    """
    s = (value or "").strip().upper()
    s = re.sub(r"\s*(REV(ISION)?\.?\s*)", "-", s)  # "Q123 Rev 3" -> "Q123-3"
    parts = [p for p in re.split(r"[\-_/\s]+", s) if p]
    base, rev = s, None
    if len(parts) >= 2 and re.fullmatch(r"[0-9]{1,2}|[A-Z]", parts[-1]):
        base, rev = "-".join(parts[:-1]), parts[-1]
    else:
        base = "-".join(parts)
    if revision:
        rev = str(revision).strip().upper()
        if base.endswith("-" + rev):
            base = base[: -(len(rev) + 1)]
    return base, rev


def same_rev(a: Optional[str], b: Optional[str]) -> bool:
    if a is None or b is None:
        return True
    if a.isdigit() and b.isdigit():
        return int(a) == int(b)
    return a.upper() == b.upper()


def tax_rate(tax: float, amount: float) -> float:
    """Smallest-precision rate (as a fraction) that reproduces the printed tax to the cent."""
    exact = tax / amount
    for digits_ in (2, 3, 4, 5):
        r = round(exact * 100, digits_) / 100
        if abs(round(amount * r + 1e-9, 2) - tax) <= 0.011:
            return r
    return exact


def similarity(a: Optional[str], b: Optional[str]) -> float:
    a_t = " ".join(sorted(set(re.findall(r"[a-z0-9]+", (a or "").lower()))))
    b_t = " ".join(sorted(set(re.findall(r"[a-z0-9]+", (b or "").lower()))))
    if not a_t or not b_t:
        return 0.0
    return SequenceMatcher(None, a_t, b_t).ratio()


_INCOTERMS = ["EXW", "FCA", "FAS", "FOB", "CFR", "CIF", "CPT", "CIP", "DAP", "DPU", "DDP", "DAT"]


def incoterm(text: Optional[str]) -> Optional[str]:
    t = re.sub(r"EX[\s\-]?W(ORKS)?", "EXW", (text or "").upper())
    for term in _INCOTERMS:
        if re.search(rf"\b{term}\b", t):
            return term
    return None


_ECCN_RE = re.compile(r"\b(EAR99|\d[A-E]\d{3}(?:\.[A-Z0-9.]+)?)\b", re.I)


def export_codes(text: Optional[str]) -> set[str]:
    return {m.upper() for m in _ECCN_RE.findall(text or "")}


def value_variants(value) -> list[str]:
    """Text forms a value could take in a PDF (used to find it in page text)."""
    if value is None:
        return []
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        v = float(value)
        out = [f"{v:,.2f}", f"{v:.2f}"]
        if v.is_integer():
            out += [f"{v:,.0f}", f"{v:.0f}"]
        return [o for o in dict.fromkeys(out) if o not in ("0", "0.00")]
    s = str(value).strip()
    return [s] if len(s) >= 3 else []


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text).upper()


def locate(pages: Iterable[str], value) -> Optional[int]:
    """1-based page number where `value` appears in the source text, else None."""
    variants = [_squash(v) for v in value_variants(value)]
    if not variants:
        return None
    for i, page in enumerate(pages, start=1):
        sq = _squash(page)
        if any(v and v in sq for v in variants):
            return i
    return None


def is_tbd(text: Optional[str]) -> bool:
    return not text or bool(re.fullmatch(r"\s*(TBD|TO BE DETERMINED|N/?A|NONE|-)\s*", text, re.I))
