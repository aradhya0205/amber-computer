"""Second, FRESH holdout set (v2) – written after the v1 fixes and run once
without any further tuning, to give an unbiased estimate.

Domains: chillers (INR quote with Indian digit grouping, TR/kW conversion,
GST, tax-exempt wording, 'in progress' certification) and busway (CIP,
IP ratings, '2500A' without space). Labels follow procurement rules.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import docx
import openpyxl
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "holdout" / "generated_v2"
NOTE = "HOLDOUT V2 TEST DATA - FICTIONAL"


def pdf_lines(path, lines):
    c = canvas.Canvas(str(path), pagesize=letter)
    y = 740
    for ln in lines:
        c.setFont("Helvetica", 10)
        c.drawString(50, y, ln)
        y -= 16
    c.showPage()
    c.save()


def h4(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    (d / "H4_Spec_Chillers.txt").write_text("\n".join([
        NOTE, "CHILLER PLANT – TECHNICAL REQUIREMENTS",
        "SPEC-01: Cooling capacity per chiller ≥ 500 TR [Mandatory]",
        "SPEC-02: Chillers shall be AHRI 550/590 certified [Mandatory]",
        "SPEC-03: Full-load efficiency should not exceed 0.60 kW/ton [Desirable]",
        "SPEC-04: Refrigerant shall be R-1234ze [Mandatory]",
        "SPEC-05: Power supply shall be 415 V, 3-phase [Mandatory]",
    ]), encoding="utf-8")
    pdf_lines(d / "H4_Quote_Kestrel.pdf", [
        NOTE, "Kestrel Chillers Pvt Ltd", "Quotation Ref: KCPL/Q/2026/889   Date: 15-Nov-2026", "Currency: INR",
        "Sl  Description                          Qty   Rate               Amount",
        "1   Water-cooled screw chiller 520 TR    2     Rs. 2,45,00,000    Rs. 4,90,00,000",
        "Freight: Ex-works, to buyer's account", "GST 18% extra as applicable", "Payment terms: 30% advance, balance against delivery",
        "Delivery: 16 weeks", "Cooling capacity: 520 TR", "AHRI 550/590 certified", "Full-load efficiency: 0.58 kW/ton",
        "Refrigerant: R-1234ze", "Power supply: 415 V, 3-phase, 50 Hz"])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bid"
    for r in [[NOTE], ["Bidder:", "Larkspur HVAC Corp"], ["Bid No:", "LHC-2210"], ["Date:", "2026-11-16"], ["Currency:", "USD"],
              ["Delivery terms:", "DAP site"], [], ["Description", "Qty", "Unit Price", "Total"],
              ["Centrifugal chiller 1,800 kW", 2, 910000, 1820000], ["Freight", "", "", "Included"],
              ["Sales tax", "", "", "Exempt (tax-exempt project)"], [],
              ["Cooling capacity", "1,800 kW"], ["AHRI 550/590", "Certified"], ["Refrigerant", "R-134a"],
              ["Power supply", "415 V"], ["Full-load efficiency", "0.55 kW/ton"], ["Lead time:", "20 weeks"], ["Payment terms:", "Net 30"]]:
        ws.append(r)
    wb.save(d / "H4_Quote_Larkspur.xlsx")
    (d / "H4_Quote_Moraine.txt").write_text("\n".join([
        NOTE, "Moraine Thermal LLC", "Proposal #: MT-5512   Date: November 17, 2026", "Currency: USD",
        "2 nos. water-cooled chillers 500 TR @ $955,000.00 each", "Terms: Delivered duty paid (DDP) site", "Taxes: included",
        "Payment terms: Net 30", "Lead time: 18 weeks", "Cooling capacity: 500 TR", "AHRI certification: in progress",
        "Refrigerant: R-1234ze", "Power supply: 415 V 3-phase", "Full-load efficiency: 0.59 kW/ton"]), encoding="utf-8")
    return {
        "project": {"name": "HOLDOUT V2 H4 – Chillers", "base_currency": "USD", "fx_rates": {"INR": 0.012}, "include_tax": True,
                    "requires_installation": False, "required_items": [{"name": "Water-cooled chiller", "quantity": 2, "unit": "EA"}]},
        "documents": [{"file": "H4_Spec_Chillers.txt", "role": "specification"}, {"file": "H4_Quote_Kestrel.pdf", "role": "quote"},
                      {"file": "H4_Quote_Larkspur.xlsx", "role": "quote"}, {"file": "H4_Quote_Moraine.txt", "role": "quote"}],
        "expected": {
            "requirements": {"SPEC-01": True, "SPEC-02": True, "SPEC-03": False, "SPEC-04": True, "SPEC-05": True},
            "suppliers": {
                "Kestrel": {"currency": "INR", "incoterm": "EXW", "line_items": 1, "freight": "missing", "comparable_total": None,
                            "complete": False,
                            "compliance": {"SPEC-01": "COMPLIANT", "SPEC-02": "COMPLIANT", "SPEC-03": "COMPLIANT", "SPEC-04": "COMPLIANT", "SPEC-05": "COMPLIANT"},
                            "decision": "PROVISIONAL – ADDITIONAL INFORMATION REQUIRED"},
                "Larkspur": {"currency": "USD", "incoterm": "DAP", "line_items": 1, "freight": "included", "comparable_total": 1820000,
                             "complete": True,
                             "compliance": {"SPEC-01": "COMPLIANT", "SPEC-02": "COMPLIANT", "SPEC-03": "COMPLIANT", "SPEC-04": "NON_COMPLIANT", "SPEC-05": "COMPLIANT"},
                             "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
                "Moraine": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included", "comparable_total": 1910000,
                            "complete": True,
                            "compliance": {"SPEC-01": "COMPLIANT", "SPEC-02": "UNKNOWN", "SPEC-03": "COMPLIANT", "SPEC-04": "COMPLIANT", "SPEC-05": "COMPLIANT"},
                            "decision": "MANUAL REVIEW REQUIRED"},
            },
            "outcome": ["PROVISIONAL – ADDITIONAL INFORMATION REQUIRED", "MANUAL REVIEW REQUIRED"],
        },
    }


def h5(d: Path):
    d.mkdir(parents=True, exist_ok=True)
    with (d / "H5_Spec_Busway.csv").open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([["Ref", "Requirement", "Value", "Unit", "Priority"],
                                 ["BW-1", "Rated current", ">= 2500", "A", "High"],
                                 ["BW-2", "Enclosure protection", "IP54", "", "High"],
                                 ["BW-3", "Listing", "UL 857", "", "High"]])
    dd = docx.Document()
    dd.add_paragraph(NOTE)
    dd.add_heading("Northgate Busway Inc.", 0)
    dd.add_paragraph("Quote No: NBI-7781")
    dd.add_paragraph("Date: 2026-11-18")
    dd.add_paragraph("Currency: USD")
    t = dd.add_table(rows=1, cols=4)
    for c, h in zip(t.rows[0].cells, ["Description", "Qty", "Unit Price", "Total"]):
        c.text = h
    for c, v in zip(t.add_row().cells, ["Busway system 2500A, 200 m run", "1", "$125,000.00", "$125,000.00"]):
        c.text = v
    for line in ["Incoterms: CIP project site", "Tax: 5% $6,250.00", "Payment terms: Net 30", "Lead time: 8 weeks",
                 "Rated current: 2500A", "Enclosure: IP54", "UL 857 listed"]:
        dd.add_paragraph(line)
    dd.save(d / "H5_Quote_Northgate.docx")
    pdf_lines(d / "H5_Quote_Osprey.pdf", [
        NOTE, "Osprey Electrical", "Quote No: OE-3321   Date: 2026-11-19", "Currency: USD",
        "Description                  Qty   Unit Price     Total",
        "Busway system 2000A          1     $98,000.00     $98,000.00",
        "Incoterms: DDP site", "Taxes: included", "Lead time: 6 weeks", "Payment terms: Net 30",
        "Rated current: 2000 A", "Enclosure: IP55", "UL 857 listed"])
    return {
        "project": {"name": "HOLDOUT V2 H5 – Busway", "base_currency": "USD", "fx_rates": {}, "include_tax": True,
                    "requires_installation": False, "required_items": [{"name": "Busway system", "quantity": 1, "unit": "LOT"}]},
        "documents": [{"file": "H5_Spec_Busway.csv", "role": "specification"}, {"file": "H5_Quote_Northgate.docx", "role": "quote"},
                      {"file": "H5_Quote_Osprey.pdf", "role": "quote"}],
        "expected": {
            "requirements": {"BW-1": True, "BW-2": True, "BW-3": True},
            "suppliers": {
                "Northgate": {"currency": "USD", "incoterm": "CIP", "line_items": 1, "freight": "included", "comparable_total": 131250,
                              "complete": True, "compliance": {"BW-1": "COMPLIANT", "BW-2": "COMPLIANT", "BW-3": "COMPLIANT"},
                              "decision": "QUALIFIED"},
                "Osprey": {"currency": "USD", "incoterm": "DDP", "line_items": 1, "freight": "included", "comparable_total": 98000,
                           "complete": True,
                           # IP55 exceeds IP54 protection, so it satisfies the requirement
                           "compliance": {"BW-1": "NON_COMPLIANT", "BW-2": "COMPLIANT", "BW-3": "COMPLIANT"},
                           "decision": "BLOCKED – TECHNICAL NON-COMPLIANCE"},
            },
            "outcome": ["RECOMMENDED"],
        },
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {"H4": h4(OUT / "H4"), "H5": h5(OUT / "H5")}
    (OUT / "expected.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Holdout v2 written to {OUT}")


if __name__ == "__main__":
    main()
