"""Bid Leveling Agent: freight/tax, DDP, missing costs, currency, quantities."""
import pytest

from amber.agents import bid_leveling
from amber.parsing.quote_parser import parse_quote
from conftest import doc_from_text

PROJECT = {"base_currency": "USD", "include_tax": True, "requires_installation": False, "fx_rates": {}}
TABLE = [["Description", "Qty", "Unit Price", "Total"], ["Pump assembly", "2", "$1,000.00", "$2,000.00"]]


def quote(lines: str, table=None, name="q.txt"):
    d = doc_from_text(name, ["Supplier: Test Co\n" + lines], [[table or TABLE]])
    return parse_quote(d)


def evaluate(q, **proj):
    return bid_leveling.evaluate_quote(q, {**PROJECT, **proj})


def test_freight_and_tax_summed():
    e = evaluate(quote("Incoterms: FCA\nFreight: $150.00\nSales tax 10%: $200.00"))
    assert e["charges"]["freight"]["amount"] == 150
    assert e["charges"]["tax"]["amount"] == 200
    assert e["comparable_total"] == pytest.approx(2350)
    assert e["complete"]


def test_missing_freight_is_never_zero():
    e = evaluate(quote("Incoterms: EXW\nSales tax: $200.00"))
    assert e["charges"]["freight"]["status"] == "missing"
    assert e["charges"]["freight"]["amount"] is None
    assert e["comparable_total"] is None and not e["complete"]
    assert e["known_total"] == pytest.approx(2200)  # floor only
    assert any("Freight" in m for m in e["missing"])


def test_ddp_freight_included_not_added():
    e = evaluate(quote("Delivery terms: DDP Site\nTaxes: included"))
    assert e["charges"]["freight"]["status"] == "included"
    assert e["charges"]["freight"]["amount"] == 0
    assert e["comparable_total"] == pytest.approx(2000)


def test_ddp_with_separate_freight_counted_once_and_flagged():
    e = evaluate(quote("Delivery terms: DDP\nFreight: $300.00\nTaxes included"))
    assert e["charges"]["freight"]["amount"] == 300
    assert e["comparable_total"] == pytest.approx(2300)  # counted once
    assert any("DDP" in w for w in e["warnings"])


def test_ddp_implies_duties_but_warns_on_sales_tax():
    e = evaluate(quote("Delivered Duty Paid (DDP) to site"))
    assert e["charges"]["tax"]["status"] == "included"
    assert any("sales/use tax" in w for w in e["warnings"])


def test_freight_excluded_or_tbd_is_missing():
    for txt in ["Freight: by others", "Freight: TBD", "Shipping to be advised"]:
        e = evaluate(quote(f"Incoterms: EXW\n{txt}\nTaxes included"))
        assert e["charges"]["freight"]["status"] in ("excluded", "tbd"), txt
        assert not e["complete"]


def test_exclusions_section_marks_installation_excluded():
    q = quote("Incoterms: DAP\nTaxes included\nExclusions:\n- Installation and commissioning\n- Civil works")
    e = evaluate(q, requires_installation=True)
    assert e["charges"]["installation"]["status"] == "excluded"
    assert "Civil works" in [x["text"] for x in e["exclusions"]]
    assert not e["complete"]


def test_tax_rate_only_is_computed_and_labelled():
    e = evaluate(quote("Incoterms: DDP\nSales tax 8.25% applicable"))
    assert e["charges"]["tax"]["status"] == "computed"
    assert e["charges"]["tax"]["amount"] == pytest.approx(165.0)


def test_tax_excluded_from_comparison_by_setting():
    e = evaluate(quote("Incoterms: DDP"), include_tax=False)
    assert e["charges"]["tax"]["status"] == "not_compared" and e["complete"]


def test_currency_conversion_requires_user_rate():
    t = [["Description", "Qty", "Unit Price", "Total"], ["Pump", "2", "EUR 1.000,00", "EUR 2.000,00"]]
    q = quote("Currency: EUR\nIncoterms: DDP\nTaxes included", t)
    e = evaluate(q)
    assert e["status"] == "NOT_COMPARABLE" and e["known_total"] == pytest.approx(2000)
    e2 = evaluate(q, fx_rates={"EUR": 1.1})
    assert e2["comparable_total"] == pytest.approx(2200) and "User-entered" in e2["fx"]["source"]
    assert e2["currency"] == "EUR"  # original preserved


def test_quantity_normalised_to_requirement():
    e = evaluate(quote("Incoterms: DDP\nTaxes included"), required_items=[{"name": "Pump assembly", "quantity": 3}])
    it = e["line_items"][0]
    assert it["quantity"] == 2 and it["normalized_quantity"] == 3
    assert e["comparable_total"] == pytest.approx(3000)
    assert any("normalised" in w for w in e["warnings"])


def test_required_item_not_quoted_is_missing():
    e = evaluate(quote("Incoterms: DDP\nTaxes included"), required_items=[{"name": "Control panel", "quantity": 1}])
    assert any("not quoted" in m for m in e["missing"]) and not e["complete"]


def test_arithmetic_conflict_detected():
    t = [["Description", "Qty", "Unit Price", "Total"], ["Pump", "2", "$1,000.00", "$2,500.00"]]
    e = evaluate(quote("Incoterms: DDP\nTaxes included", t))
    assert any("conflict" in r.lower() for r in e["risks"])


def test_stated_total_mismatch_flags_hidden_costs():
    e = evaluate(quote("Incoterms: DDP\nTaxes included\nGrand Total: $2,900.00"))
    assert any("reconcile" in r for r in e["risks"])


def test_ranking_and_incomplete_not_winner():
    a = quote("Supplier: A\nIncoterms: DDP\nTaxes included", [["Description", "Qty", "Unit Price", "Total"], ["Pump", "2", "$1,500.00", "$3,000.00"]])
    b = quote("Supplier: B\nIncoterms: EXW\nTaxes included", [["Description", "Qty", "Unit Price", "Total"], ["Pump", "2", "$500.00", "$1,000.00"]])
    a["supplier"]["value"], b["supplier"]["value"] = "A", "B"
    out = bid_leveling.run([a, b], PROJECT)
    assert out["lowest_complete_bid"] == "A"
    eb = next(e for e in out["suppliers"] if e["supplier"] == "B")
    assert "could become cheapest" in eb["explanation"]


def test_demo_quotes(demo_files):
    from amber.documents.extract import extract_document
    import json
    proj = json.loads((demo_files / "demo_project.json").read_text())
    qs = [parse_quote(extract_document(demo_files / f)) for f in
          ["DEMO_Quote_A_Northwind.pdf", "DEMO_Quote_B_Bluegate.xlsx", "DEMO_Quote_C_Cobalt.pdf", "DEMO_Quote_D_DeltaRidge.docx"]]
    out = {e["supplier"]: e for e in bid_leveling.run(qs, proj)["suppliers"]}
    assert out["Northwind Power Systems (DEMO)"]["comparable_total"] == pytest.approx(1000255.0)
    assert out["Bluegate Electrical Supply (DEMO)"]["status"] == "INCOMPLETE"
    assert out["Cobalt Critical Power (DEMO)"]["charges"]["freight"]["status"] == "included"
    d = out["Delta Ridge Industrial GmbH (DEMO)"]
    assert d["known_total"] == pytest.approx(632000 + 146000 + 6200 + 21000 + 0.0825 * (778000 + 6200))
    assert d["fx"]["rate"] == 1.08
