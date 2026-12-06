"""Price/quantity normalisation, dates and technical units."""
import pytest

from amber.parsing.normalize import find_measures, parse_date, parse_money, parse_quantity, to_base


@pytest.mark.parametrize("text,amount,cur", [
    ("$1,234.56", 1234.56, "USD"),
    ("USD 12,500", 12500.0, "USD"),
    ("1.234,56 EUR", 1234.56, "EUR"),
    ("EUR 158.000,00", 158000.0, "EUR"),
    ("€ 36.500,00", 36500.0, "EUR"),
    ("£2,000.10", 2000.10, "GBP"),
    ("12.5k USD", 12500.0, "USD"),
    ("(500.00)", -500.0, None),
    ("1 234 567,89 EUR", 1234567.89, "EUR"),
    ("INR 4,50,000.00", 450000.0, "INR"),
])
def test_parse_money(text, amount, cur):
    m = parse_money(text)
    assert m.amount == pytest.approx(amount)
    assert m.currency == cur


def test_money_missing_currency_is_flagged():
    m = parse_money("1,000.00")
    assert m.currency is None and any("Currency" in w for w in m.warnings)


def test_money_no_number():
    assert parse_money("TBD").amount is None


@pytest.mark.parametrize("text,val,unit", [
    ("4", 4, "EA"), ("4 ea", 4, "EA"), ("four (4)", 4, "EA"), ("1,000 pcs", 1000, "EA"),
    ("2 sets", 2, "SET"), ("Qty: 12 units", 12, "EA"), ("three", 3, "EA"), ("1 LOT", 1, "LOT"),
])
def test_parse_quantity(text, val, unit):
    q = parse_quantity(text)
    assert q.value == val and q.unit == unit


def test_quantity_in_words_warns():
    assert any("words" in w for w in parse_quantity("six").warnings)


@pytest.mark.parametrize("text,iso,amb", [
    ("2026-11-14", "2026-11-14", False),
    ("14/11/2026", "2026-11-14", False),
    ("11/14/2026", "2026-11-14", False),
    ("18 Nov 2026", "2026-11-18", False),
    ("December 4, 2026", "2026-12-04", False),
    ("04-Dec-26", "2026-12-04", False),
    ("20.11.2026", "2026-11-20", False),
    ("12/11/2026", "2026-11-12", True),   # ambiguous -> DMY default, flagged
])
def test_parse_date(text, iso, amb):
    d = parse_date(text)
    assert d.iso == iso and d.ambiguous == amb


def test_parse_date_mdy_preference():
    assert parse_date("12/11/2026", prefer="mdy").iso == "2026-12-11"


def test_invalid_date():
    assert parse_date("31/02/2026").iso is None


def test_unit_conversions():
    assert to_base(1.2, "MW").base_value == pytest.approx(1200)
    assert to_base(2, "years").base_value == 24
    assert to_base(0.48, "kV").base_value == pytest.approx(480)
    assert to_base(34121.42, "BTU/h").base_value == pytest.approx(10, rel=1e-3)
    assert to_base(10, "TR").base_value == pytest.approx(35.1685)
    assert to_base(95, "°F").base_value == pytest.approx(35)
    assert to_base(500, "kVA").dimension != to_base(500, "kW").dimension


def test_find_measures_comma_decimal_and_no_kwh_confusion():
    ms = find_measures("Efficiency 96,4 % and battery 120 kWh, rating 450 kW")
    units = [m.unit for m in ms]
    assert ("%" in units) and ms[0].value == pytest.approx(96.4)
    assert "kWh" not in units and any(m.unit == "kW" and m.value == 450 for m in ms)
