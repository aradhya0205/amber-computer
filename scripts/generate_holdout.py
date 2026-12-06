"""Generate the HOLDOUT evaluation dataset (fictional, unseen during development).

Three projects in domains not used for development (precision cooling,
switchgear, standby generators), using formats and wording that differ from
the demo: CSV and TXT quotes, XLSX/DOCX/CSV specifications, BTU/h, kA, MW,
'TBC', 'Delivered Duty Paid', 'six (6)', month-first dates, a scanned page.

Expected labels in holdout/generated/expected.json were written from the
procurement rules, not from system output. Run:
    python scripts/generate_holdout.py && python scripts/evaluate_holdout.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import docx
import openpyxl
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "holdout" / "generated"
NOTE = "HOLDOUT TEST DATA - FICTIONAL"


def pdf_lines(path: Path, pages: list[list[str]], scanned_pages: tuple[int, ...] = ()):
    c = canvas.Canvas(str(path), pagesize=letter)
    for i, lines in enumerate(pages, start=1):
        if i in scanned_pages:
            c.setFillGray(0.85)
            c.rect(60, 300, 480, 400, fill=1)  # an image-like block with no text layer
        else:
            y = 740
            for ln in lines:
                c.setFont("Helvetica", 10)
                c.drawString(50, y, ln)
                y -= 16
        c.showPage()
    c.save()


def write_csv(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


# =========================================================== H1: CRAH cooling
def h1(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Requirements"
    for r in [[NOTE], ["Req", "Parameter", "Requirement", "Unit", "Mandatory (Y/N)"],
              ["C-1", "Net sensible cooling capacity", "min 100", "kW", "Y"],
              ["C-2", "Certification", "UL 1995 listed", "", "Y"],
              ["C-3", "Refrigerant", "R-454B", "", "Y"],
              ["C-4", "Sound pressure level", "max 70", "dBA", "N"],
              ["C-5", "Supply voltage", "460", "V", "Y"],
              ["C-6", "Warranty", "min 18", "months", "Y"]]:
        ws.append(r)
    wb.save(d / "H1_Spec_CRAH.xlsx")

    write_csv(d / "H1_Quote_ArcticFlow.csv", [
        [NOTE], ["Vendor", "Arctic Flow Systems Ltd"], ["Quotation #", "AFS-5521"], ["Quote date", "2026-10-02"],
        ["Currency", "USD"], ["Incoterms", "DDP data center site"], [],
        ["Item", "Description", "Qty", "Unit Price", "Line Total"],
        ["1", "CRAH unit 105 kW net sensible, R-454B, 460V", "6", "48,200.00", "289,200.00"],
        ["Freight", "Included"], ["Sales tax", "7%"], ["Payment terms", "Net 30"], ["Lead time", "10 weeks"], [],
        ["Technical", ""], ["Net sensible capacity", "105 kW"], ["UL 1995", "Listed"], ["Refrigerant", "R-454B"],
        ["Sound pressure level", "68 dBA"], ["Supply voltage", "460 V"], ["Warranty", "24 months"],
    ])
    (d / "H1_Quote_Boreal.txt").write_text("\n".join([
        NOTE, "Boreal Thermal Inc.", "Quote Ref: BT-0930-77   Date: 09/30/2026", "All prices in USD",
        "", "6 x CRAH-360 precision cooling unit @ USD 44,900.00 each",
        "Shipping: TBC", "Incoterms: FOB Shenzhen", "Tax: 7% sales tax applies", "Payment terms: 50% advance, 50% on shipment",
        "Lead time: 12 weeks", "", "TECHNICAL", "Net sensible cooling capacity: 360,000 BTU/hr", "Certification: UL1995 listed",
        "Refrigerant: R454B", "Sound pressure level: 72 dBA", "Supply voltage: 460 V 3ph", "Warranty: 2 years",
    ]), encoding="utf-8")
    pdf_lines(d / "H1_Quote_Cirrus.pdf", [[
        NOTE, "Cirrus Climate GmbH", "Angebot / Offer No: CC-2026-118   Date: 1 Oct 2026", "Currency: EUR",
        "Pos  Description                         Qty   Unit price        Total",
        "1    Precision air handler CX98          6     EUR 41.750,00     EUR 250.500,00",
        "Delivery: DAP Site", "Freight: EUR 3.600,00", "Taxes: excluded", "Payment terms: 30 days net", "Delivery time: 14 weeks",
        "Technical data", "Net sensible capacity: 98 kW", "UL 1995 listed", "Refrigerant: R-32", "Sound pressure level: 66 dBA",
        "Supply voltage: 460 V", "Warranty: 24 months"]])
    dd = docx.Document()
    dd.add_paragraph(NOTE)
    dd.add_heading("Drift Air Solutions", 0)
    dd.add_paragraph("Quotation No: DAS-Q-4410")
    dd.add_paragraph("Date: October 3, 2026")
    dd.add_paragraph("Currency: USD")
    t = dd.add_table(rows=1, cols=4)
    for c, h in zip(t.rows[0].cells, ["Description", "Quantity", "Unit Price", "Amount"]):
        c.text = h
    for c, v in zip(t.add_row().cells, ["Perimeter CRAH 104 kW", "six (6)", "$46,100.00", "$276,600.00"]):
        c.text = v
    dd.add_paragraph("Terms: Delivered Duty Paid (DDP), freight included")
    dd.add_paragraph("Sales tax: 7% to be added")
    dd.add_paragraph("Payment terms: Net 45")
    dd.add_paragraph("Lead time: 9 weeks")
    dd.add_paragraph("Net sensible capacity: 104 kW")
    dd.add_paragraph("Refrigerant: R-454B")
    dd.add_paragraph("Agency listing: ETL listed")
    dd.add_paragraph("Sound pressure level: 69 dBA")
    dd.add_paragraph("Supply voltage: 460 V")
    dd.add_paragraph("Warranty: 18 months")
    dd.save(d / "H1_Quote_DriftAir.docx")
    return {
        "project": {"name": "HOLDOUT H1 – CRAH units", "base_currency": "USD", "fx_rates": {"EUR": 1.05},
                    "include_tax": True, "requires_installation": False,
                    "required_items": [{"name": "CRAH cooling unit", "quantity": 6, "unit": "EA"}]},
        "documents": [{"file": "H1_Spec_CRAH.xlsx", "role": "specification"},
                      {"file": "H1_Quote_ArcticFlow.csv", "role": "quote"}, {"file": "H1_Quote_Boreal.txt", "role": "quote"},
                      {"file": "H1_Quote_Cirrus.pdf", "role": "quote"}, {"file": "H1_Quote_DriftAir.docx", "role": "quote"}],
        "expected": {
            "requirements": {"C-1": True, "C-2": True, "C-3": True, "C-4": False, "C-5": True, "C-6": True},
            "suppliers": {
                "Arctic Flow": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included",
                                "comparable_total": 289200 * 1.07, "complete": True,
                                "compliance": {"C-1": "COMPLIANT", "C-2": "COMPLIANT", "C-3": "COMPLIANT", "C-4": "COMPLIANT", "C-5": "COMPLIANT", "C-6": "COMPLIANT"},
                                "decision": "QUALIFIED"},
                "Boreal": {"currency": "USD", "incoterm": "FOB", "line_items": 1, "freight": "missing",
                           "comparable_total": None, "complete": False,
                           "compliance": {"C-1": "COMPLIANT", "C-2": "COMPLIANT", "C-3": "COMPLIANT", "C-4": "NON_COMPLIANT", "C-5": "COMPLIANT", "C-6": "COMPLIANT"},
                           "decision": "PROVISIONAL – ADDITIONAL INFORMATION REQUIRED"},
                "Cirrus": {"currency": "EUR", "incoterm": "DAP", "line_items": 1, "freight": "quoted", "freight_amount": 3600,
                           "comparable_total": None, "complete": False,
                           "compliance": {"C-1": "NON_COMPLIANT", "C-2": "COMPLIANT", "C-3": "NON_COMPLIANT", "C-4": "COMPLIANT", "C-5": "COMPLIANT", "C-6": "COMPLIANT"},
                           "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
                "Drift Air": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included",
                              "comparable_total": 276600 * 1.07, "complete": True,
                              "compliance": {"C-1": "COMPLIANT", "C-2": "UNKNOWN", "C-3": "COMPLIANT", "C-4": "COMPLIANT", "C-5": "COMPLIANT", "C-6": "COMPLIANT"},
                              "decision": "MANUAL REVIEW REQUIRED"},
            },
            "outcome": ["PROVISIONAL – ADDITIONAL INFORMATION REQUIRED"],
        },
    }


# =========================================================== H2: switchgear
def h2(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    sp = docx.Document()
    sp.add_paragraph(NOTE)
    sp.add_heading("Section 26 23 00 – Low-Voltage Switchgear", 0)
    for line in ["4.1 The switchgear shall have a main bus rating of not less than 4000 A. (Critical)",
                 "4.2 Short-circuit current rating shall be minimum 65 kA. (Critical)",
                 "4.3 The assembly shall be listed to UL 1558. (Critical)",
                 "4.4 Rated voltage shall be 480 V. (Critical)",
                 "4.5 Enclosure shall be NEMA 1. (Desirable)"]:
        sp.add_paragraph(line)
    sp.save(d / "H2_Spec_Switchgear.docx")
    pdf_lines(d / "H2_Quote_Granite.pdf", [[
        NOTE, "Granite Electric Co.", "Quote No: GEC-77120   Date: 2026-11-02", "Currency: USD",
        "Item  Description                          Qty   Unit Price      Total",
        "1     LV switchgear lineup, 4000A, 480V    1     $612,000.00     $612,000.00",
        "Terms: DDP jobsite. Freight included.", "Taxes: included", "Payment terms: Net 30", "Lead time: 22 weeks",
        "Main bus rating: 4000 A", "Short circuit current rating: 100 kA", "Listing: UL 1558 listed",
        "Rated voltage: 480 V", "Enclosure: NEMA 1"]])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Offer"
    for r in [[NOTE], ["Seller:", "Harbor Switch & Control"], ["Bid Number:", "HSC-3391"], ["Bid date:", "11/03/2026"],
              ["Currency:", "USD"], ["Incoterms:", "FCA Baltimore"], [],
              ["Description", "Qty", "Unit Price", "Total"],
              ["Switchgear assembly 4000A 480V", 1, 585000, 585000],
              ["Freight to site", "", "", "9,800.00"], ["Sales tax 6%", "", "", "35,100.00"], [],
              ["Main bus rating", "4000 A"], ["SCCR", "50 kA"], ["UL 1558", "Listed"], ["Rated voltage", "480 V"],
              ["Enclosure", "NEMA 1"], ["Payment terms:", "Net 30"], ["Lead time:", "18 weeks"]]:
        ws.append(r)
    wb.save(d / "H2_Quote_Harbor.xlsx")
    write_csv(d / "H2_Quote_Ironbridge.csv", [
        [NOTE], ["Company", "Ironbridge Power"], ["Proposal No", "IBP-2026-0045"], ["Date", "11/05/2026"], ["Currency", "USD"],
        ["Delivery terms", "DDP site, freight included"], ["Taxes", "included"], [],
        ["Description", "Qty", "Unit Price", "Extended"], ["Switchgear, 4000 A main bus, 480 V", "1", "598,500.00", "598,500.00"], [],
        ["Main bus rating", "4000 A"], ["Short-circuit current rating", "65 kA"], ["UL 1558", "Pending - expected Q1 2027"],
        ["Rated voltage", "480 V"], ["Enclosure", "NEMA 1"], ["Lead time", "16 weeks"], ["Payment terms", "Net 30"]])
    return {
        "project": {"name": "HOLDOUT H2 – Switchgear", "base_currency": "USD", "fx_rates": {}, "include_tax": True,
                    "requires_installation": False, "date_format": "mdy",
                    "required_items": [{"name": "LV switchgear", "quantity": 1, "unit": "LOT"}]},
        "documents": [{"file": "H2_Spec_Switchgear.docx", "role": "specification"}, {"file": "H2_Quote_Granite.pdf", "role": "quote"},
                      {"file": "H2_Quote_Harbor.xlsx", "role": "quote"}, {"file": "H2_Quote_Ironbridge.csv", "role": "quote"}],
        "expected": {
            "requirements": {"4.1": True, "4.2": True, "4.3": True, "4.4": True, "4.5": False},
            "suppliers": {
                "Granite": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included", "comparable_total": 612000,
                            "complete": True, "compliance": {"4.1": "COMPLIANT", "4.2": "COMPLIANT", "4.3": "COMPLIANT", "4.4": "COMPLIANT", "4.5": "COMPLIANT"},
                            "decision": "QUALIFIED"},
                "Harbor": {"currency": "USD", "incoterm": "FCA", "line_items": 1, "freight": "quoted", "freight_amount": 9800,
                           "comparable_total": 585000 + 9800 + 35100, "complete": True,
                           "compliance": {"4.1": "COMPLIANT", "4.2": "NON_COMPLIANT", "4.3": "COMPLIANT", "4.4": "COMPLIANT", "4.5": "COMPLIANT"},
                           "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
                "Ironbridge": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included", "comparable_total": 598500,
                               "complete": True, "compliance": {"4.1": "COMPLIANT", "4.2": "COMPLIANT", "4.3": "UNKNOWN", "4.4": "COMPLIANT", "4.5": "COMPLIANT"},
                               "decision": "MANUAL REVIEW REQUIRED"},
            },
            # Rules do not say whether a cheaper-but-unverified bid must hold the award: both are defensible.
            "outcome": ["PROVISIONAL – ADDITIONAL INFORMATION REQUIRED", "RECOMMENDED", "MANUAL REVIEW REQUIRED"],
        },
    }


# =========================================================== H3: generators
def h3(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    write_csv(d / "H3_Spec_Generators.csv", [["id", "parameter", "operator", "value", "unit", "critical"],
                                             ["G-1", "Prime power rating", ">=", "2000", "kW", "yes"],
                                             ["G-2", "Certification", "certified", "UL 2200", "", "yes"],
                                             ["G-3", "Fuel tank runtime", ">=", "24", "hours", "no"]])
    pdf_lines(d / "H3_Quote_Xenon.pdf", [[
        NOTE, "Xenon Gensets LLC", "Quotation Number: XG-1188   Date: 2026-11-20", "Currency: USD",
        "Description                         Qty   Unit Price         Total",
        "Diesel generator set 1800 kW        2     $610,000.00        $1,220,000.00",
        "Incoterms: DDP site", "Taxes: included", "Payment terms: Net 30", "Lead time: 30 weeks",
        "Prime power rating: 1,800 kW", "Certification: UL 2200 listed", "Fuel tank runtime: 24 hours"]])
    pdf_lines(d / "H3_Quote_Yarrow.pdf", [[
        NOTE, "Yarrow Standby Power", "Quote No: YSP-302   Date: 2026-11-21", "Currency: USD",
        "Pricing is provided on the following page.",
        "Prime power rating: 2.0 MW", "UL 2200: not listed (IEC 60034 compliant)", "Fuel tank runtime: 36 hours"],
        ["(scanned pricing page)"]], scanned_pages=(2,))
    return {
        "project": {"name": "HOLDOUT H3 – Generators", "base_currency": "USD", "fx_rates": {}, "include_tax": True,
                    "requires_installation": False, "required_items": [{"name": "Diesel generator set", "quantity": 2, "unit": "EA"}]},
        "documents": [{"file": "H3_Spec_Generators.csv", "role": "specification"}, {"file": "H3_Quote_Xenon.pdf", "role": "quote"},
                      {"file": "H3_Quote_Yarrow.pdf", "role": "quote"}],
        "expected": {
            "requirements": {"G-1": True, "G-2": True, "G-3": False},
            "suppliers": {
                "Xenon": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included", "comparable_total": 1220000,
                          "complete": True, "compliance": {"G-1": "NON_COMPLIANT", "G-2": "COMPLIANT", "G-3": "COMPLIANT"},
                          "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
                "Yarrow": {"currency": "USD", "incoterm": None, "line_items": 0, "freight": "missing", "comparable_total": None,
                           "complete": False, "unreadable_pages": [2],
                           "compliance": {"G-1": "COMPLIANT", "G-2": "NON_COMPLIANT", "G-3": "COMPLIANT"},
                           "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
            },
            "outcome": ["NO QUALIFIED SUPPLIER"],
        },
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"H1": h1(OUT / "H1"), "H2": h2(OUT / "H2"), "H3": h3(OUT / "H3")}
    (OUT / "expected.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Holdout data written to {OUT}")


if __name__ == "__main__":
    main()
