from datetime import date

from po_crosscheck.normalize import (export_codes, incoterm, locate, parse_date, same_rev, split_quote_id,
                                     tax_rate)


def test_dates():
    assert parse_date("03/11/27") == date(2027, 3, 11)
    assert parse_date("3/26/2027") == date(2027, 3, 26)
    assert parse_date("September 24, 2026") == date(2026, 9, 24)
    assert parse_date("19-MAY-2026") == date(2026, 5, 19)
    assert parse_date("2026-09-10") == date(2026, 9, 10)
    assert parse_date("soon") is None


def test_quote_ids():
    assert split_quote_id("QT-4410-0021-02") == ("QT-4410-0021", "02")
    assert split_quote_id("Q-1234 Rev B") == ("Q-1234", "B")
    assert split_quote_id("Q-1234", revision="2") == ("Q-1234", "2")
    assert split_quote_id("12345") == ("12345", None)
    assert same_rev("02", "2") and not same_rev("02", "03")


def test_tax_rate_snaps_to_printed_precision():
    assert round(tax_rate(78.38, 950) * 100, 4) == 8.25
    assert round(tax_rate(3350.00, 80000) * 100, 4) == 4.1875


def test_terms_and_codes():
    assert incoterm("EX-W Springfield") == "EXW"
    assert incoterm("FOB Origin") == "FOB"
    assert incoterm("Springfield, IL") is None
    assert export_codes("ECCN: 3A001 WITH 5A992") == {"3A001", "5A992"}
    assert export_codes("TBD EAR99") == {"EAR99"}


def test_locate_finds_money_in_layout_text():
    pages = ["header", "Line 1   $88,500.0\n0   Tax $12,325.50"]
    assert locate(pages, 88500.0) == 2
    assert locate(pages, 12325.50) == 2
    assert locate(pages, 1.5) is None
