"""A built-in, fully fictional PO / SO / quote set for demos and tests.

Companies, people, part numbers and prices are invented. The set deliberately contains
the problems the tool is meant to catch: an old quote revision on the PO, a bundled line,
a tax difference, a late ship date, unordered installation, a swapped part number,
inconsistent export classification and conflicting payment / delivery terms.
"""
from __future__ import annotations

from .schemas import ExtractedDocument, LineItem, PaymentMilestone, SourceDocument

PO_TEXT = """\
PURCHASE ORDER EX-55120                         Page 1 of 2
Example Labs LLC, 100 Sample Way, Springfield, IL 62701
Order To: Sample Automation Inc, 9 Demo Road, Springfield, IL 62702
Order Date: 08/05/2026   Buyer: Pat Example   Ship Via: UPS Freight on Example Labs acct# 000-TEST
Delivery Terms: FOB Springfield, IL
Referencing quote# QT-4410-0021-01 dated 22-JUL-2026
Payment Terms:
  30% Down Payment with Purchase Order
  60% - At shipment, shipping only after FAT approved by Example Labs
  10% - N30 from Example Labs approval of SAT
Line Item/Description            Due Date   Qty U/M   Net Unit      Extended     Tax
1   ASSEMBLY CELL SYSTEM          12/16/26    1  EA   129,700.00   $129,700.00  $4,539.50
    Assembly Cell Configuration CFG-021. See quote for details.
2   VISION KIT                    12/16/26    1  EA    12,300.00    $12,300.00    $430.50
3   CRATING                       12/16/26    1  EA       950.00       $950.00     $78.38
4   DUST COLLECTOR                12/16/26    1  EA     6,450.00     $6,450.00    $225.75
"""

PO_TEXT_2 = """\
PURCHASE ORDER EX-55120                         Page 2 of 2
ISO 9001 quality clauses apply. Seller's invoice will have parts and labor separately itemized.
The complete purchase order number must appear on all invoices and packing slips.
This Purchase Order is subject to the Example Labs Terms and Conditions. To the extent any other
document submitted by Supplier contains conflicting, inconsistent, additional or different terms
and conditions, such terms are expressly rejected and not accepted.
                                   PO Subtotal: $149,400.00
                                   PO Total Tax:  $5,274.13
                                   PO Total Amt: $154,674.13
"""

SO_TEXT = """\
Sales Order Acknowledgement 71423                         Page 1 of 1
Customer Reference: EX-55120      Order Date: 8/12/2026
Ship Via: To Be Determined        Shipping Terms: EXW Springfield
Bill To: Example Labs LLC         Ship To: Example Labs LLC, 100 Sample Way, Springfield, IL
Ln  Part Number   Description                  Ship Date   Qty UM   Price        Ext Price
1   SA-100-01     Custom Assembly Cell         12/30/2026  1   EA   $88,500.00   $88,500.00
2   SA-210-05     Servo Press Module 5 kN      12/30/2026  1   EA   $41,200.00   $41,200.00
                  TBD 2B999
3   SA-330-02     Vision Inspection Kit        12/30/2026  1   EA   $12,300.00   $12,300.00
4   SA-721-03     DUST COLLECTOR, 90CFM        12/30/2026  1   EA    $6,450.00    $6,450.00
5   SA-900-01     PACKAGING & CRATING          12/30/2026  1   EA      $950.00      $950.00
                                          Sub-Total in USD  $149,400.00
                                          Tax               $12,325.50
                                          Total in USD      $161,725.50
Payment Terms: Net 30
Quote No. QT-4410-0021-02
30% Down Payment with Purchase Order
60% after final acceptance
10% after installation and not to exceed 60 days from date of shipment
This sales order acknowledgement is subject to Seller's General Terms and Conditions of Sale.
"""

QUOTE_TEXT = """\
System Proposal — Example Labs Assembly Cell
Quote No. QT-4410-0021-02     Revision 02     Date August 20, 2026     Valid Until October 20, 2026
Prepared by Sample Automation Inc
ORDERING GUIDE
Payment Terms: 30% Down Payment with Purchase Order; 60% after final acceptance;
10% after installation and not to exceed 60 days from date of shipment
Lead Time: 16-20 Weeks ARO      Delivery Terms: EXW Springfield
Line  Part No.    Description                         Unit Price   Qty      Extended
1     SA-100-01   Custom Assembly Cell (CFG-021)      $ 88,500     1 EA     $ 88,500
2     SA-210-05   Servo Press Module 5 kN             $ 41,200     1 EA     $ 41,200
3     SA-330-02   Vision Inspection Kit               $ 12,300     1 EA     $ 12,300
4     SA-900-01   Crating                             $    950     1 EA     $    950
                              Equipment Subtotal                   $ 142,950
5     SV-100-01   Installation and Commissioning      $ 2,400      2 DAYS   $ 4,800
6     SV-200-01   Estimated expenses                  $ 1,200      1 EA     $ 1,200
                              Total Installed Price                $ 148,950
Recommended Options
  SA-720-11  Dust Collector, 140 cfm, with duct       Price $ 6,450
  SA-650-02  Barcode Reader                           Price $ 3,980
EXPORT CLASSIFICATION: EAR99
"""


def example_documents() -> dict[str, SourceDocument]:
    po = SourceDocument(
        doc_type="po", filename="PO_EX-55120.pdf", sha256="example-po", pages=[PO_TEXT, PO_TEXT_2],
        data=ExtractedDocument(
            number="EX-55120", date="2026-08-05", buyer="Example Labs LLC", seller="Sample Automation Inc",
            quote_ref="QT-4410-0021-01", currency="USD",
            payment_terms="30% Down Payment with Purchase Order; 60% at shipment, shipping only after FAT "
                          "approved by Example Labs; 10% N30 from Example Labs approval of SAT",
            payment_milestones=[PaymentMilestone(percent=30, trigger="with purchase order"),
                                PaymentMilestone(percent=60, trigger="at shipment, only after buyer-approved FAT"),
                                PaymentMilestone(percent=10, trigger="net 30 after buyer approval of SAT")],
            delivery_terms="FOB Springfield, IL", ship_via="UPS Freight on Example Labs acct# 000-TEST",
            subtotal=149400.00, tax_total=5274.13, total=154674.13,
            special_requirements=["ISO 9001 quality clauses apply", "Ship only after buyer-approved FAT",
                                  "Invoices must itemize parts and labor",
                                  "PO number on all invoices and packing slips",
                                  "Seller's conflicting terms rejected"],
            lines=[
                LineItem(line="1", description="ASSEMBLY CELL SYSTEM — Assembly Cell Configuration CFG-021",
                         quantity=1, unit="EA", unit_price=129700, extended_price=129700, tax=4539.50,
                         date="2026-12-16"),
                LineItem(line="2", description="VISION KIT", quantity=1, unit="EA", unit_price=12300,
                         extended_price=12300, tax=430.50, date="2026-12-16"),
                LineItem(line="3", description="CRATING", quantity=1, unit="EA", unit_price=950,
                         extended_price=950, tax=78.38, date="2026-12-16"),
                LineItem(line="4", description="DUST COLLECTOR", quantity=1, unit="EA", unit_price=6450,
                         extended_price=6450, tax=225.75, date="2026-12-16"),
            ]))
    so = SourceDocument(
        doc_type="so", filename="SO_74123_EXAMPLE_LABS.pdf", sha256="example-so", pages=[SO_TEXT],
        data=ExtractedDocument(
            number="71423", date="2026-08-12", buyer="Example Labs LLC", seller="Sample Automation Inc",
            customer_po_ref="EX-55120", quote_ref="QT-4410-0021-02", currency="USD",
            payment_terms="Net 30. 30% Down Payment with Purchase Order; 60% after final acceptance; "
                          "10% after installation and not to exceed 60 days from date of shipment",
            payment_milestones=[PaymentMilestone(percent=30, trigger="with purchase order"),
                                PaymentMilestone(percent=60, trigger="after final acceptance"),
                                PaymentMilestone(percent=10, trigger="after installation, max 60 days from shipment")],
            delivery_terms="EXW Springfield", ship_via="To Be Determined",
            subtotal=149400.00, tax_total=12325.50, total=161725.50,
            lines=[
                LineItem(line="1", part_number="SA-100-01", description="Custom Assembly Cell", quantity=1,
                         unit="EA", unit_price=88500, extended_price=88500, date="2026-12-30"),
                LineItem(line="2", part_number="SA-210-05", description="Servo Press Module 5 kN", quantity=1,
                         unit="EA", unit_price=41200, extended_price=41200, date="2026-12-30",
                         export_class="TBD 2B999"),
                LineItem(line="3", part_number="SA-330-02", description="Vision Inspection Kit", quantity=1,
                         unit="EA", unit_price=12300, extended_price=12300, date="2026-12-30"),
                LineItem(line="4", part_number="SA-721-03", description="DUST COLLECTOR, 90CFM", quantity=1,
                         unit="EA", unit_price=6450, extended_price=6450, date="2026-12-30"),
                LineItem(line="5", part_number="SA-900-01", description="PACKAGING & CRATING", quantity=1,
                         unit="EA", unit_price=950, extended_price=950, date="2026-12-30"),
            ]))
    quote = SourceDocument(
        doc_type="quote", filename="QT-4410-0021-02_Example_Labs.pdf", sha256="example-quote", pages=[QUOTE_TEXT],
        data=ExtractedDocument(
            number="QT-4410-0021-02", revision="02", date="2026-08-20", valid_until="2026-10-20",
            buyer="Example Labs LLC", seller="Sample Automation Inc", currency="USD",
            payment_terms="30% Down Payment with Purchase Order; 60% after final acceptance; 10% after "
                          "installation and not to exceed 60 days from date of shipment",
            payment_milestones=[PaymentMilestone(percent=30, trigger="with purchase order"),
                                PaymentMilestone(percent=60, trigger="after final acceptance"),
                                PaymentMilestone(percent=10, trigger="after installation, max 60 days from shipment")],
            delivery_terms="EXW Springfield", lead_time_weeks_min=16, lead_time_weeks_max=20,
            subtotal=142950, total=148950, export_classification="EAR99",
            lines=[
                LineItem(line="1", part_number="SA-100-01", description="Custom Assembly Cell (CFG-021)",
                         quantity=1, unit="EA", unit_price=88500, extended_price=88500),
                LineItem(line="2", part_number="SA-210-05", description="Servo Press Module 5 kN",
                         quantity=1, unit="EA", unit_price=41200, extended_price=41200),
                LineItem(line="3", part_number="SA-330-02", description="Vision Inspection Kit",
                         quantity=1, unit="EA", unit_price=12300, extended_price=12300),
                LineItem(line="4", part_number="SA-900-01", description="Crating", quantity=1, unit="EA",
                         unit_price=950, extended_price=950),
                LineItem(line="5", part_number="SV-100-01", description="Installation and Commissioning",
                         quantity=2, unit="DAYS", unit_price=2400, extended_price=4800),
                LineItem(line="6", part_number="SV-200-01", description="Estimated expenses", quantity=1,
                         unit="EA", unit_price=1200, extended_price=1200),
                LineItem(line="opt", part_number="SA-720-11", description="Dust Collector, 140 cfm, with duct",
                         quantity=1, unit="EA", unit_price=6450, extended_price=6450, optional=True),
                LineItem(line="opt", part_number="SA-650-02", description="Barcode Reader", quantity=1,
                         unit="EA", unit_price=3980, extended_price=3980, optional=True),
            ]))
    return {"po": po, "so": so, "quote": quote}
