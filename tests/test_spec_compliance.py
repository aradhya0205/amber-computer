"""Spec Compliance Agent: labels (UL 1778), units, unknowns, conflicts."""
import pytest

from amber.agents import spec_compliance as sc
from amber.parsing.spec_parser import extract_requirements, parse_requirement_text
from conftest import doc_from_text

UL = parse_requirement_text("Equipment shall be UL 1778 listed", "R1", True)
CAP = parse_requirement_text("Rated capacity shall be minimum 500 kVA", "R2", True)


def status(req, text):
    return sc.evaluate_supplier([req], [doc_from_text("s.txt", [text])])[0]


@pytest.mark.parametrize("text", [
    "Certification: UL 1778 listed", "UL1778 certified", "Listed to UL-1778", "cULus listed per UL Std. 1778",
    "Safety: UL Standard 1778 compliant", "UL 1778 | Yes",
])
def test_ul1778_variants_compliant(text):
    assert status(UL, text)["status"] == "COMPLIANT"


@pytest.mark.parametrize("text", ["UL 1778 listed: No", "This unit is not UL 1778 listed", "UL 1778 | No"])
def test_ul1778_negated_is_non_compliant(text):
    assert status(UL, text)["status"] == "NON_COMPLIANT"


def test_ul1778_pending_is_unknown():
    assert status(UL, "UL 1778 certification pending (expected Q2)")["status"] == "UNKNOWN"


def test_other_standard_not_treated_as_equivalent():
    r = status(UL, "Standards: IEC 62040-1, CE")
    assert r["status"] == "UNKNOWN" and "IEC 62040-1" in r["reason"]


def test_ul_number_not_partial_match():
    assert status(UL, "UL 17780 listed")["status"] == "UNKNOWN"


def test_missing_evidence_is_unknown_never_compliant():
    r = status(CAP, "Efficiency 96%")
    assert r["status"] == "UNKNOWN" and r["evidence"] is None


def test_numeric_pass_fail_and_units():
    assert status(CAP, "Rated capacity: 500 kVA")["status"] == "COMPLIANT"
    assert status(CAP, "Rated capacity: 450 kVA")["status"] == "NON_COMPLIANT"
    assert status(CAP, "Output rating: 0.6 MVA")["status"] == "COMPLIANT"


def test_kw_vs_kva_not_guessed():
    r = status(CAP, "Rated capacity: 480 kW")
    assert r["status"] == "UNKNOWN" and "power factor" in r["reason"]


def test_conflicting_values_unknown():
    r = sc.evaluate_supplier([CAP], [doc_from_text("s.txt", ["Rated capacity: 500 kVA", "Rated capacity: 450 kVA"])])[0]
    assert r["status"] == "UNKNOWN" and "Conflicting" in r["reason"]


def test_maximum_and_equality_and_range():
    noise = parse_requirement_text("Noise level shall not exceed 75 dB(A)", "N", False)
    assert noise["operator"] == "<="
    assert status(noise, "Noise level: 78 dBA")["status"] == "NON_COMPLIANT"
    volt = parse_requirement_text("Input voltage 480 V", "V", True)
    assert status(volt, "Input voltage: 400 V")["status"] == "NON_COMPLIANT"
    assert status(volt, "Input voltage range: 380-480 V")["status"] == "COMPLIANT"


def test_warranty_years_to_months():
    w = parse_requirement_text("Warranty minimum 24 months", "W", True)
    assert status(w, "Warranty: 2 years")["status"] == "COMPLIANT"
    assert status(w, "Warranty: 1 year")["status"] == "NON_COMPLIANT"


def test_cooling_btu_conversion():
    req = parse_requirement_text("Net sensible cooling capacity minimum 100 kW", "C", True)
    assert status(req, "Net sensible cooling capacity: 360,000 BTU/h")["status"] == "COMPLIANT"


def test_text_synonyms_and_mismatch():
    bt = parse_requirement_text("Battery type shall be Lithium-ion", "B", True)
    assert status(bt, "Battery technology: Li-ion (LFP)")["status"] == "COMPLIANT"
    assert status(bt, "Battery type: VRLA")["status"] == "NON_COMPLIANT"


def test_requirement_extraction_from_demo_spec(demo_files):
    from amber.documents.extract import extract_document
    reqs = extract_requirements(extract_document(demo_files / "DEMO_Spec_TS-DH2-UPS.pdf"))
    by = {r["id"]: r for r in reqs}
    assert set(by) == {f"TS-0{i}" for i in range(1, 9)}
    assert by["TS-02"]["type"] == "certification" and by["TS-02"]["value"] == "UL 1778"
    assert by["TS-08"]["critical"] is False and by["TS-08"]["operator"] == "<="
    assert by["TS-01"]["evidence"]["page"] == 1


def test_free_text_clause_requirements():
    d = doc_from_text("spec.txt", ["3.1 The UPS shall have a minimum efficiency of 95% (Critical).\n"
                                   "3.2 Units shall be listed to UL 1778.\nThe contractor shall coordinate with others."])
    reqs = extract_requirements(d)
    assert [r["id"] for r in reqs] == ["3.1", "3.2"]


def test_evidence_page_reference(demo_files):
    from amber.documents.extract import extract_document
    d = extract_document(demo_files / "DEMO_Quote_A_Northwind.pdf")
    r = sc.evaluate_supplier([UL], [d])[0]
    assert r["evidence"]["page"] == 2 and r["evidence"]["doc"] == "DEMO_Quote_A_Northwind.pdf"


def test_spec_table_with_parameter_and_requirement_columns_and_yn_priority():
    t = [["Req", "Parameter", "Requirement", "Unit", "Mandatory (Y/N)"],
         ["X-1", "Rated capacity", "min 200", "kVA", "Y"], ["X-2", "Noise level", "max 60", "dBA", "N"]]
    reqs = extract_requirements(doc_from_text("s", [""], [[t]]))
    by = {r["id"]: r for r in reqs}
    assert by["X-1"]["operator"] == ">=" and by["X-1"]["value"] == 200 and by["X-1"]["critical"] is True
    assert by["X-2"]["operator"] == "<=" and by["X-2"]["critical"] is False


def test_unknown_criticality_defaults_to_critical():
    t = [["ID", "Parameter", "Value", "Unit"], ["Y-1", "Efficiency", ">= 95", "%"]]
    r = extract_requirements(doc_from_text("s", [""], [[t]]))[0]
    assert r["critical"] is True and any("conservative" in w for w in r["warnings"])


def test_explicit_desirable_marker_beats_shall():
    r = parse_requirement_text("Enclosure shall be NEMA 1. (Desirable)", "E", None)
    assert r["critical"] is False and r["value"] == "NEMA 1"
