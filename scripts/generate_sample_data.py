"""Generate the DEMONSTRATION procurement project (fictional data).

All companies, people, prices and documents are FICTIONAL and exist only to
demonstrate AMBER. Run:  python scripts/generate_sample_data.py
"""
from __future__ import annotations

import json
from pathlib import Path

import docx
import openpyxl
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

OUT = Path(__file__).resolve().parent.parent / "sample_data"
DEMO = "DEMONSTRATION DATA – FICTIONAL SUPPLIER – NOT A REAL QUOTATION"


def _pdf(path: Path, story_fn):
    doc = SimpleDocTemplate(str(path), pagesize=letter, leftMargin=40, rightMargin=40, topMargin=40, bottomMargin=40)
    styles = getSampleStyleSheet()
    doc.build(story_fn(styles))


def _table(rows, widths=None):
    t = Table(rows, colWidths=widths)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2f4f")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
    ]))
    return t


def spec_pdf():
    def story(s):
        return [
            Paragraph(DEMO, s["Italic"]),
            Paragraph("Technical Specification TS-DH2-UPS – Data Hall 2 UPS Systems", s["Title"]),
            Paragraph("Project: DEMO Data Center Expansion – Data Hall 2. Revision B, issued 2 November 2026.", s["Normal"]),
            Spacer(1, 10),
            Paragraph("1. Scope: supply, delivery, installation and commissioning of four (4) 500 kVA UPS systems "
                      "with lithium-ion battery cabinets.", s["Normal"]),
            Spacer(1, 8),
            Paragraph("2. Technical requirements", s["Heading2"]),
            _table([
                ["ID", "Parameter", "Criteria", "Unit", "Priority"],
                ["TS-01", "Rated capacity (per UPS)", ">= 500", "kVA", "Critical"],
                ["TS-02", "Safety listing", "UL 1778 listed", "", "Critical"],
                ["TS-03", "Online (double conversion) efficiency", ">= 96", "%", "Critical"],
                ["TS-04", "Battery runtime at full load", ">= 10", "min", "Critical"],
                ["TS-05", "Input voltage", "480", "V", "Critical"],
                ["TS-06", "Battery type", "Lithium-ion", "", "Critical"],
                ["TS-07", "Warranty", ">= 24", "months", "Mandatory"],
                ["TS-08", "Noise level at 1 m", "<= 75", "dB(A)", "Desirable"],
            ], [45, 190, 110, 50, 70]),
            Spacer(1, 10),
            Paragraph("3. Commercial: prices in USD, delivered to site. Freight, taxes and installation must be "
                      "itemised. Required on site no later than 31 March 2027.", s["Normal"]),
        ]
    _pdf(OUT / "DEMO_Spec_TS-DH2-UPS.pdf", story)


def quote_a_pdf():
    """Northwind – complete and compliant (PDF)."""
    def story(s):
        return [
            Paragraph(DEMO, s["Italic"]),
            Paragraph("Northwind Power Systems (DEMO)", s["Title"]),
            Paragraph("Quotation No: NW-Q-2026-1142 &nbsp;&nbsp; Quote Date: 2026-11-14", s["Normal"]),
            Paragraph("RFQ Ref: RFQ-DH2-UPS-01 &nbsp;&nbsp; Currency: USD &nbsp;&nbsp; Valid until: 2027-01-31", s["Normal"]),
            Spacer(1, 8),
            _table([
                ["Item", "Description", "Model", "Qty", "Unit Price", "Total"],
                ["1", "500 kVA UPS system 480V 3-phase", "NW-UPS-500", "4", "$182,000.00", "$728,000.00"],
                ["2", "Lithium-ion battery cabinet", "NW-LIB-10", "4", "$41,500.00", "$166,000.00"],
            ], [30, 190, 75, 30, 85, 85]),
            Spacer(1, 6),
            Paragraph("Subtotal: $894,000.00", s["Normal"]),
            Paragraph("Freight to site: $8,500.00", s["Normal"]),
            Paragraph("Installation and commissioning: $24,000.00", s["Normal"]),
            Paragraph("Sales tax 8.25% on equipment: $73,755.00", s["Normal"]),
            Paragraph("Grand Total: $1,000,255.00", s["Normal"]),
            Spacer(1, 8),
            Paragraph("Delivery terms: FCA Northwind factory, Incoterms 2020. Lead time: 16 weeks ARO.", s["Normal"]),
            Paragraph("Payment terms: Net 30 days from delivery.", s["Normal"]),
            PageBreak(),
            Paragraph("Technical Data Summary", s["Heading2"]),
            Paragraph("Rated capacity: 500 kVA / 450 kW", s["Normal"]),
            Paragraph("Online efficiency: 96.5 %", s["Normal"]),
            Paragraph("Battery runtime: 10 min at full load", s["Normal"]),
            Paragraph("Input voltage: 480 V, 3-phase", s["Normal"]),
            Paragraph("Battery type: Lithium-ion (LFP)", s["Normal"]),
            Paragraph("Certification: UL 1778 listed, cULus", s["Normal"]),
            Paragraph("Warranty: 24 months parts and labour", s["Normal"]),
            Paragraph("Noise level: 72 dB(A) at 1 m", s["Normal"]),
        ]
    _pdf(OUT / "DEMO_Quote_A_Northwind.pdf", story)


def quote_b_xlsx():
    """Bluegate – cheapest compliant but FREIGHT MISSING (XLSX, ambiguous date)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quotation"
    rows = [
        [DEMO],
        ["Supplier:", "Bluegate Electrical Supply (DEMO)"],
        ["Quote No:", "BG-Q-7781"],
        ["Date:", "12/11/2026"],
        ["Currency:", "USD"],
        ["Delivery terms:", "EXW Houston warehouse"],
        [],
        ["Description", "Part No", "Quantity", "UOM", "Unit Price", "Extended"],
        ["UPS 500kVA 480V double conversion", "BG-500", 4, "EA", 168500, 674000],
        ["Lithium-ion battery cabinet", "BG-LB12", "4", "EA", "39,000.00", "156,000.00"],
        ["Installation and commissioning", "", 1, "LOT", "22,000.00", "22,000.00"],
        ["Sales tax 8.25% on equipment", "", "", "", "", "68,475.00"],
        [],
        ["Payment terms:", "30% advance with order, 70% on delivery"],
        ["Lead time:", "14 weeks"],
        ["Warranty:", "36 months"],
    ]
    for r in rows:
        ws.append(r)
    ts = wb.create_sheet("Technical")
    for r in [
        ["Parameter", "Offered"],
        ["Rated capacity", "500 kVA"],
        ["Efficiency (online)", "96.2 %"],
        ["Battery runtime", "12 min"],
        ["Input voltage", "480 V"],
        ["Battery type", "Li-ion"],
        ["UL 1778 listed", "Yes"],
        ["Noise level", "74 dBA"],
    ]:
        ts.append(r)
    wb.save(OUT / "DEMO_Quote_B_Bluegate.xlsx")


def quote_c_pdf():
    """Cobalt – lowest price, DDP, but 450 kVA (critical NON-COMPLIANCE) and qty 3."""
    def story(s):
        return [
            Paragraph(DEMO, s["Italic"]),
            Paragraph("Cobalt Critical Power (DEMO)", s["Title"]),
            Paragraph("Proposal No: CCP-88-214 &nbsp;&nbsp; Date: 18 Nov 2026 &nbsp;&nbsp; Currency: USD", s["Normal"]),
            Spacer(1, 8),
            _table([
                ["Description", "Model", "Qty", "Unit Price", "Amount"],
                ["UPS system 450 kVA 480V", "CX-450", "3", "$149,000.00", "$447,000.00"],
                ["Lithium-ion battery cabinet", "CX-B10", "4", "$35,000.00", "$140,000.00"],
            ], [190, 70, 35, 90, 90]),
            Spacer(1, 6),
            Paragraph("Freight: Included (DDP Site, Incoterms 2020)", s["Normal"]),
            Paragraph("Installation and commissioning: $18,000.00", s["Normal"]),
            Paragraph("Sales tax: 8.25% applicable on equipment", s["Normal"]),
            Paragraph("Payment terms: Net 45", s["Normal"]),
            Paragraph("Lead time: 20 weeks", s["Normal"]),
            Spacer(1, 8),
            Paragraph("Technical Data", s["Heading2"]),
            Paragraph("Rated capacity: 450 kVA", s["Normal"]),
            Paragraph("Online efficiency: 97.0 %", s["Normal"]),
            Paragraph("Battery runtime: 10 minutes", s["Normal"]),
            Paragraph("Input voltage: 480 V", s["Normal"]),
            Paragraph("Battery type: lithium-ion", s["Normal"]),
            Paragraph("UL 1778 listed", s["Normal"]),
            Paragraph("Warranty: 24 months", s["Normal"]),
        ]
    _pdf(OUT / "DEMO_Quote_C_Cobalt.pdf", story)


def quote_d_docx():
    """Delta Ridge – EUR with European number format, words for quantities,
    no UL 1778 evidence and no runtime stated (INCOMPLETE EVIDENCE)."""
    d = docx.Document()
    d.add_paragraph(DEMO)
    d.add_heading("Delta Ridge Industrial GmbH (DEMO)", 0)
    d.add_paragraph("Offer No: DRI-ANG-2026-0457")
    d.add_paragraph("Date: 20.11.2026")
    d.add_paragraph("Currency: EUR")
    t = d.add_table(rows=1, cols=5)
    for c, h in zip(t.rows[0].cells, ["Pos.", "Description", "Quantity", "Unit price", "Total price"]):
        c.text = h
    for row in [["1", "UPS 500 kVA, 480 V, online double conversion", "four (4)", "EUR 158.000,00", "EUR 632.000,00"],
                ["2", "Lithium-ion battery cabinet", "four (4)", "EUR 36.500,00", "EUR 146.000,00"]]:
        cells = t.add_row().cells
        for c, v in zip(cells, row):
            c.text = v
    d.add_paragraph("Transport to site: EUR 6.200,00")
    d.add_paragraph("Installation and commissioning: EUR 21.000,00")
    d.add_paragraph("Sales tax 8.25% applies on equipment")
    d.add_paragraph("Delivery terms: DAP site")
    d.add_paragraph("Payment terms: 30 days net")
    d.add_paragraph("Delivery time: 18 weeks")
    d.add_page_break()
    d.add_heading("Technical data", 1)
    for line in ["Nominal power: 500 kVA", "Efficiency in online mode: 96,4 %", "Input voltage: 480 V",
                 "Battery type: Lithium-ion", "Standards: IEC 62040-1, IEC 62040-3, CE",
                 "Warranty: 2 years", "Noise: 73 dB(A)"]:
        d.add_paragraph(line)
    d.save(OUT / "DEMO_Quote_D_DeltaRidge.docx")


def project_json():
    proj = {
        "name": "DEMO – Data Hall 2 UPS Procurement",
        "description": "DEMONSTRATION PROJECT with fictional suppliers. Four 500 kVA UPS systems with lithium-ion "
                       "battery cabinets for Data Hall 2, installed and commissioned.",
        "base_currency": "USD",
        "fx_rates": {"EUR": 1.08},
        "fx_note": "Illustrative demo rate entered by user – not live market data",
        "include_tax": True,
        "requires_installation": True,
        "required_delivery_date": "2027-03-31",
        "required_items": [{"name": "500 kVA UPS system", "quantity": 4, "unit": "EA"},
                           {"name": "Lithium-ion battery cabinet", "quantity": 4, "unit": "EA"}],
        "documents": [
            {"file": "DEMO_Spec_TS-DH2-UPS.pdf", "role": "specification"},
            {"file": "DEMO_Quote_A_Northwind.pdf", "role": "quote"},
            {"file": "DEMO_Quote_B_Bluegate.xlsx", "role": "quote"},
            {"file": "DEMO_Quote_C_Cobalt.pdf", "role": "quote"},
            {"file": "DEMO_Quote_D_DeltaRidge.docx", "role": "quote"},
        ],
    }
    (OUT / "demo_project.json").write_text(json.dumps(proj, indent=2), encoding="utf-8")


def main():
    OUT.mkdir(exist_ok=True)
    spec_pdf()
    quote_a_pdf()
    quote_b_xlsx()
    quote_c_pdf()
    quote_d_docx()
    project_json()
    print(f"Demo data written to {OUT}")


if __name__ == "__main__":
    main()
