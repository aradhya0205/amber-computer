"""Normalisation of money, quantities, dates and technical measurements.

Every parser returns the value *and* a list of warnings so callers can
surface ambiguity instead of silently guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional

# --------------------------------------------------------------------------
# Currency
# --------------------------------------------------------------------------
CURRENCY_SYMBOLS = {
    "$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "¥": "JPY",
    "A$": "AUD", "C$": "CAD", "S$": "SGD", "R$": "BRL",
}
CURRENCY_CODES = {"USD", "EUR", "GBP", "INR", "JPY", "AUD", "CAD", "SGD", "AED", "SAR", "CHF", "CNY", "BRL", "MXN", "ZAR", "SEK", "NOK", "DKK"}
CURRENCY_WORDS = {"dollars": "USD", "euros": "EUR", "euro": "EUR", "pounds": "GBP", "rupees": "INR"}


def detect_currency(text: str) -> Optional[str]:
    if not text:
        return None
    up = text.upper()
    for code in CURRENCY_CODES:
        if re.search(rf"(?<![A-Z]){code}(?![A-Z])", up):
            return code
    for sym in sorted(CURRENCY_SYMBOLS, key=len, reverse=True):
        if sym in text:
            return CURRENCY_SYMBOLS[sym]
    low = text.lower()
    for w, code in CURRENCY_WORDS.items():
        if re.search(rf"\b{w}\b", low):
            return code
    return None


@dataclass
class Money:
    amount: Optional[float]
    currency: Optional[str]
    raw: str
    warnings: list[str] = field(default_factory=list)


_NUM_RE = re.compile(r"\(?-?\d[\d\s.,'  ]*\d\)?|\(?-?\d\)?")


def _parse_number(token: str, decimal_hint: Optional[str] = None) -> tuple[Optional[float], list[str]]:
    """Parse a number that may use `,` or `.` as decimal/thousand separators."""
    warnings: list[str] = []
    t = token.strip()
    negative = t.startswith("(") and t.endswith(")") or t.startswith("-")
    t = t.strip("()-").replace(" ", " ").replace(" ", " ").replace("'", "")
    t = re.sub(r"(?<=\d) (?=\d{3}\b)", "", t)  # "1 234 567" thousands spaces
    t = t.replace(" ", "")
    if not t or not re.search(r"\d", t):
        return None, ["no digits"]
    has_c, has_d = "," in t, "." in t
    if has_c and has_d:
        dec = "," if t.rfind(",") > t.rfind(".") else "."
        thou = "." if dec == "," else ","
        t = t.replace(thou, "").replace(dec, ".")
    elif has_c:
        parts = t.split(",")
        if len(parts) > 2 or (len(parts[-1]) == 3 and decimal_hint != ","):
            if len(parts) == 2 and decimal_hint is None and len(parts[0]) <= 3:
                # "1,250" – most likely thousands in commercial docs; note it.
                pass
            t = t.replace(",", "")
        else:
            t = t.replace(",", ".")
    elif has_d:
        parts = t.split(".")
        if len(parts) > 2:
            t = t.replace(".", "")
        elif len(parts[-1]) == 3 and decimal_hint == ",":
            t = t.replace(".", "")
        elif len(parts[-1]) == 3 and decimal_hint is None:
            warnings.append(f"Ambiguous separator in '{token.strip()}' – read as decimal point")
    try:
        val = float(t)
    except ValueError:
        return None, [f"Could not parse number '{token}'"]
    return (-val if negative else val), warnings


def parse_money(text: str, default_currency: Optional[str] = None, decimal_hint: Optional[str] = None) -> Money:
    """Parse strings like '$1,234.50', '1.234,56 EUR', 'USD 12.5k', '(500.00)'."""
    raw = text or ""
    s = raw.strip()
    cur = detect_currency(s) or default_currency
    if cur == "EUR" and decimal_hint is None and re.search(r"\d\.\d{3},\d{1,2}\b|\d,\d{2}\b(?!\d)", s):
        decimal_hint = ","
    m = re.search(r"(\(?-?\d[\d\s.,' ]*\d\)?|\d)\s*([kKmM](?![a-zA-Z]))?", s)
    if not m:
        return Money(None, cur, raw, ["No numeric amount found"])
    amount, warns = _parse_number(m.group(1), decimal_hint)
    if amount is not None and m.group(2):
        amount *= 1_000 if m.group(2).lower() == "k" else 1_000_000
        warns.append(f"Abbreviated amount '{m.group(0).strip()}' expanded")
    if cur is None:
        warns.append("Currency not stated")
    return Money(amount, cur, raw, warns)


# --------------------------------------------------------------------------
# Quantity
# --------------------------------------------------------------------------
WORD_NUMBERS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "twenty": 20, "dozen": 12, "single": 1, "a pair of": 2, "pair": 2,
}
UNIT_ALIASES = {
    "ea": "EA", "each": "EA", "no": "EA", "nos": "EA", "no.": "EA", "unit": "EA", "units": "EA", "pc": "EA",
    "pcs": "EA", "piece": "EA", "pieces": "EA", "set": "SET", "sets": "SET", "lot": "LOT", "ls": "LOT",
    "lump sum": "LOT", "m": "M", "meter": "M", "meters": "M", "metre": "M", "ft": "FT", "feet": "FT",
}


@dataclass
class Quantity:
    value: Optional[float]
    unit: str
    raw: str
    warnings: list[str] = field(default_factory=list)


def parse_quantity(text: str) -> Quantity:
    raw = text or ""
    s = raw.strip().lower()
    warnings: list[str] = []
    m = re.search(r"\(\s*(\d+(?:[.,]\d+)?)\s*\)", s)  # "four (4)"
    value: Optional[float] = None
    if m:
        value, w = _parse_number(m.group(1))
        warnings += w
    else:
        m = re.search(r"\d[\d,]*(?:\.\d+)?", s)
        if m:
            value, w = _parse_number(m.group(0))
            warnings += w
        else:
            for word, n in sorted(WORD_NUMBERS.items(), key=lambda kv: -len(kv[0])):
                if re.search(rf"\b{word}\b", s):
                    value = float(n)
                    warnings.append(f"Quantity written in words ('{word}')")
                    break
    unit = "EA"
    um = re.search(r"\b(lump sum|each|ea|nos?\.?|units?|pcs?|pieces?|sets?|lot|ls|meters?|metres?|m|ft|feet)\b", s)
    if um:
        unit = UNIT_ALIASES.get(um.group(1), "EA")
    if value is None:
        warnings.append(f"Quantity not found in '{raw}'")
    elif value != int(value):
        warnings.append("Fractional quantity")
    return Quantity(value, unit, raw, warnings)


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}


@dataclass
class ParsedDate:
    iso: Optional[str]
    raw: str
    ambiguous: bool = False
    warnings: list[str] = field(default_factory=list)


def _mk(y: int, m: int, d: int) -> Optional[str]:
    if y < 100:
        y += 2000
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def parse_date(text: str, prefer: str = "dmy") -> ParsedDate:
    """Parse many date formats. `prefer` resolves dd/mm vs mm/dd ambiguity."""
    raw = text or ""
    s = raw.strip()
    # ISO / y-m-d
    m = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", s)
    if m:
        iso = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return ParsedDate(iso, raw, False, [] if iso else ["Invalid date"])
    # 4 Dec 2026 / 04-Dec-26
    m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]+([A-Za-z]{3,9})\.?[\s\-/.,]+(\d{2,4})\b", s)
    if m and m.group(2)[:3].lower() in MONTHS:
        iso = _mk(int(m.group(3)), MONTHS[m.group(2)[:3].lower()], int(m.group(1)))
        return ParsedDate(iso, raw, False, [] if iso else ["Invalid date"])
    # December 4, 2026
    m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", s)
    if m and m.group(1)[:3].lower() in MONTHS:
        iso = _mk(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2)))
        return ParsedDate(iso, raw, False, [] if iso else ["Invalid date"])
    # 04/12/2026 or 12/04/26
    m = re.search(r"\b(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\b", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return ParsedDate(_mk(y, b, a), raw, False)
        if b > 12 and a <= 12:
            return ParsedDate(_mk(y, a, b), raw, False)
        if a == b:
            return ParsedDate(_mk(y, a, b), raw, False)
        iso = _mk(y, b, a) if prefer == "dmy" else _mk(y, a, b)
        return ParsedDate(iso, raw, True, [f"Ambiguous date '{m.group(0)}' interpreted as {prefer.upper()}"])
    return ParsedDate(None, raw, False, ["No date found"])


# --------------------------------------------------------------------------
# Technical measurements
# --------------------------------------------------------------------------
# canonical unit -> (dimension, factor to dimension base)
UNITS: dict[str, tuple[str, float]] = {
    "va": ("apparent_power", 1e-3), "kva": ("apparent_power", 1.0), "mva": ("apparent_power", 1e3),
    "w": ("power", 1e-3), "kw": ("power", 1.0), "mw": ("power", 1e3),
    "btu/h": ("power", 1 / 3412.142), "btu/hr": ("power", 1 / 3412.142), "mbh": ("power", 1000 / 3412.142),
    "tr": ("power", 3.51685), "ton": ("power", 3.51685), "tons": ("power", 3.51685), "rt": ("power", 3.51685),
    "v": ("voltage", 1.0), "vac": ("voltage", 1.0), "kv": ("voltage", 1e3),
    "a": ("current", 1.0), "amp": ("current", 1.0), "amps": ("current", 1.0), "ka": ("current", 1e3),
    "%": ("percent", 1.0), "percent": ("percent", 1.0),
    "s": ("time", 1 / 60), "sec": ("time", 1 / 60), "seconds": ("time", 1 / 60),
    "min": ("time", 1.0), "mins": ("time", 1.0), "minute": ("time", 1.0), "minutes": ("time", 1.0),
    "h": ("time", 60.0), "hr": ("time", 60.0), "hrs": ("time", 60.0), "hour": ("time", 60.0), "hours": ("time", 60.0),
    "month": ("duration", 1.0), "months": ("duration", 1.0), "mo": ("duration", 1.0),
    "year": ("duration", 12.0), "years": ("duration", 12.0), "yr": ("duration", 12.0), "yrs": ("duration", 12.0),
    "week": ("lead", 7.0), "weeks": ("lead", 7.0), "wks": ("lead", 7.0), "day": ("lead", 1.0), "days": ("lead", 1.0),
    "mm": ("length", 1.0), "cm": ("length", 10.0), "m": ("length", 1000.0), "in": ("length", 25.4), "inch": ("length", 25.4), "ft": ("length", 304.8),
    "kg": ("mass", 1.0), "lb": ("mass", 0.453592), "lbs": ("mass", 0.453592),
    "hz": ("frequency", 1.0), "db": ("sound", 1.0), "dba": ("sound", 1.0), "db(a)": ("sound", 1.0),
    "cfm": ("airflow", 1.0), "m3/h": ("airflow", 0.588578),
    "°c": ("temp_c", 1.0), "degc": ("temp_c", 1.0), "°f": ("temp_f", 1.0),
}
DIM_BASE_UNIT = {
    "apparent_power": "kVA", "power": "kW", "voltage": "V", "current": "A", "percent": "%", "time": "min",
    "duration": "months", "lead": "days", "length": "mm", "mass": "kg", "frequency": "Hz", "sound": "dB(A)",
    "airflow": "CFM", "temp_c": "°C", "temp_f": "°C",
}

_UNIT_PATTERN = "|".join(sorted((re.escape(u) for u in UNITS), key=len, reverse=True))
MEASURE_RE = re.compile(rf"(?<![\d.])(-?\d[\d,]*(?:\.\d+)?)\s*({_UNIT_PATTERN})(?![a-zA-Z0-9])", re.IGNORECASE)


@dataclass
class Measure:
    value: float
    unit: str            # as written
    dimension: str
    base_value: float    # value in DIM_BASE_UNIT
    base_unit: str
    raw: str


def to_base(value: float, unit: str) -> Optional[Measure]:
    key = unit.lower().strip()
    if key not in UNITS:
        return None
    dim, factor = UNITS[key]
    if dim == "temp_f":
        base = (value - 32) * 5 / 9
        dim = "temp_c"
    else:
        base = value * factor
    return Measure(value, unit, dim, base, DIM_BASE_UNIT[dim], f"{value} {unit}")


def find_measures(text: str) -> list[Measure]:
    out: list[Measure] = []
    for m in MEASURE_RE.finditer(text or ""):
        val, _ = _parse_number(m.group(1))
        if val is None:
            continue
        meas = to_base(val, m.group(2))
        if meas:
            meas.raw = m.group(0)
            out.append(meas)
    return out


def norm_text(s: str) -> str:
    """Lower-case, collapse whitespace and unify dashes for fuzzy matching."""
    s = (s or "").lower().replace("–", "-").replace("—", "-").replace("‑", "-")
    s = s.replace("≥", ">=").replace("≤", "<=")
    return re.sub(r"\s+", " ", s).strip()
