import pytest

from conftest import make_pdf
from po_crosscheck.pdftext import ScannedPDFError, read_document, select_pages


def test_reads_pdf_pages():
    pages, sha = read_document(make_pdf([["Hello PO 123 total $1,000.00"], ["Second page"]]), "a.pdf")
    assert len(pages) == 2 and "1,000.00" in pages[0] and len(sha) == 64


def test_scanned_pdf_detected():
    with pytest.raises(ScannedPDFError):
        read_document(make_pdf([[""], [""]]), "scan.pdf")


def test_text_file():
    pages, _ = read_document(b"page one\fpage two", "a.txt")
    assert pages == ["page one", "page two"]


def test_select_pages_keeps_cover_and_priced_pages():
    filler = "lorem ipsum " * 400
    pages = ["Quote No. Q-1 cover"] + [filler] * 10 + ["ORDERING GUIDE Price $ 1,000 Total $ 2,000 payment terms"]
    idx = select_pages(pages, "quote", max_chars=6000)
    assert 0 in idx and len(pages) - 1 in idx and len(idx) < len(pages)
