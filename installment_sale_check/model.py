import json
import string
from fractions import Fraction
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

MAX_BYTES = 1000000
TAXPAYERS = ("individual", "corporation")
EXEMPT = ("farm", "personal_use", "none")
LINES = ("7", "13", "14", "16", "17", "18", "19", "20", "24", "25")
MAX_SPAN = 60


class InputError(Exception):
    pass


class Finding(NamedTuple):
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s: %s" % (name, self.check, self.severity, self.message)


class Num(NamedTuple):
    value: Fraction
    places: int


class Sale(NamedTuple):
    price: Fraction
    debt: Fraction
    cost: Fraction
    depreciation: Fraction
    expenses: Fraction
    recapture: Fraction
    exclusion: Fraction
    year: int


class Reduction(NamedTuple):
    year: int
    new_price: Fraction
    reported: Fraction


class Section453A(NamedTuple):
    taxpayer: str
    other: Fraction
    slices: List[Tuple[Fraction, Fraction]]
    rates: Dict[int, Fraction]
    default_rate: Optional[Fraction]
    exempt: str


class Stated(NamedTuple):
    lines: Dict[str, Num]
    income: Dict[int, Num]
    interest: Dict[int, Num]


class Worksheet(NamedTuple):
    sale: Sale
    payments: Dict[int, Fraction]
    reduction: Optional[Reduction]
    places: Optional[int]
    s453a: Optional[Section453A]
    stated: Stated


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def digits(k: str) -> bool:
    return k != "" and len(k) < 6 and all(c in string.digits for c in k)


def show(text: str) -> str:
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in text)[:40]


def obj(x: Any, what: str, req: List[str], opt: List[str]) -> Dict[str, Any]:
    if not isinstance(x, dict):
        raise InputError("%s must be an object" % what)
    for k in x:
        if k not in req and k not in opt:
            raise InputError("%s: unknown key %s" % (what, show(str(k))))
    for k in req:
        if k not in x:
            raise InputError("%s: missing key %s" % (what, k))
    return x


def text(x: Any, what: str, allowed: Any) -> str:
    if not isinstance(x, str) or x not in allowed:
        raise InputError("%s must be one of %s" % (what, ", ".join(allowed)))
    return x


def whole(x: Any, what: str, low: int, high: int) -> int:
    if isinstance(x, bool) or not isinstance(x, int) or x < low or x > high:
        raise InputError("%s must be a whole number from %d to %d" % (what, low, high))
    return x


def num(x: Any, what: str, places: int, zero: bool) -> Num:
    if not isinstance(x, str):
        raise InputError("%s must be a decimal string" % what)
    parts = x.split(".")
    ok = 1 <= len(parts) <= 2 and all(p != "" and all(c in string.digits for c in p) for p in parts)
    if not ok or len(parts[0]) > 12 or (len(parts) == 2 and len(parts[1]) > places):
        raise InputError("%s must be a non-negative decimal string with at most %d decimals" % (what, places))
    value = Fraction(x)
    if value == 0 and not zero:
        raise InputError("%s must be greater than 0" % what)
    return Num(value, len(parts[1]) if len(parts) == 2 else 0)


def money(x: Any, what: str, zero: bool = True) -> Fraction:
    return num(x, what, 2, zero).value


def rate(x: Any, what: str) -> Fraction:
    r = num(x, what, 6, True).value
    if r > 1:
        raise InputError("%s must not be more than 1" % what)
    return r


def parse_sale(x: Any) -> Sale:
    o = obj(x, "sale", ["selling_price", "assumed_debt", "cost_basis", "depreciation", "selling_expenses", "recapture_1245_1250", "year_of_sale"], ["home_exclusion"])
    s = Sale(money(o["selling_price"], "sale.selling_price", False), money(o["assumed_debt"], "sale.assumed_debt"), money(o["cost_basis"], "sale.cost_basis"),
             money(o["depreciation"], "sale.depreciation"), money(o["selling_expenses"], "sale.selling_expenses"), money(o["recapture_1245_1250"], "sale.recapture_1245_1250"),
             money(o.get("home_exclusion", "0"), "sale.home_exclusion"), whole(o["year_of_sale"], "sale.year_of_sale", 2000, 2100))
    if s.depreciation > s.cost:
        raise InputError("sale.depreciation is more than sale.cost_basis")
    if s.debt > s.price:
        raise InputError("sale.assumed_debt is more than sale.selling_price")
    return s


def parse_payments(x: Any, first: int) -> Dict[int, Fraction]:
    if not isinstance(x, list) or len(x) > 100:
        raise InputError("payments must be a list of at most 100 entries")
    out: Dict[int, Fraction] = {}
    for i, p in enumerate(x):
        o = obj(p, "payments[%d]" % i, ["year", "principal"], [])
        y = whole(o["year"], "payments[%d].year" % i, first, first + MAX_SPAN)
        out[y] = out.get(y, Fraction(0)) + money(o["principal"], "payments[%d].principal" % i, False)
    return out


def parse_453a(x: Any, first: int, last: int) -> Section453A:
    o = obj(x, "section_453a", ["taxpayer", "other_obligations_same_year", "rate_slices", "underpayment_rate", "exempt"], [])
    raw = o["rate_slices"]
    if not isinstance(raw, list) or not 1 <= len(raw) <= 5:
        raise InputError("section_453a.rate_slices must list 1 to 5 slices")
    slices: List[Tuple[Fraction, Fraction]] = []
    for i, sl in enumerate(raw):
        so = obj(sl, "rate_slices[%d]" % i, ["share_of_gain", "max_rate"], [])
        slices.append((rate(so["share_of_gain"], "rate_slices.share_of_gain"), rate(so["max_rate"], "rate_slices.max_rate")))
    if sum((a for a, b in slices), Fraction(0)) != 1:
        raise InputError("section_453a.rate_slices shares must add up to 1")
    rates: Dict[int, Fraction] = {}
    default: Optional[Fraction] = None
    u = o["underpayment_rate"]
    if isinstance(u, dict):
        for k, v in u.items():
            if not isinstance(k, str) or not digits(k) or not first <= int(k) <= last:
                raise InputError("section_453a.underpayment_rate keys must be years from %d to %d" % (first, last))
            rates[int(k)] = rate(v, "section_453a.underpayment_rate")
    else:
        default = rate(u, "section_453a.underpayment_rate")
    return Section453A(text(o["taxpayer"], "section_453a.taxpayer", TAXPAYERS), money(o["other_obligations_same_year"], "section_453a.other_obligations_same_year"),
                       slices, rates, default, text(o["exempt"], "section_453a.exempt", EXEMPT))


def parse_stated(x: Any, first: int, last: int) -> Stated:
    o = obj(x, "stated", [], ["lines", "by_year"])
    lines: Dict[str, Num] = {}
    for k, v in obj(o.get("lines", {}), "stated.lines", [], list(LINES)).items():
        lines[k] = num(v, "stated.lines." + k, 10 if k == "19" else 2, True)
    income: Dict[int, Num] = {}
    interest: Dict[int, Num] = {}
    raw = o.get("by_year", {})
    if not isinstance(raw, dict) or len(raw) > 100:
        raise InputError("stated.by_year must be an object keyed by year")
    for k, v in raw.items():
        if not isinstance(k, str) or not digits(k) or not first <= int(k) <= last:
            raise InputError("stated.by_year keys must be years from %d to %d" % (first, last))
        yo = obj(v, "stated.by_year." + k, ["income"], ["interest_453a"])
        income[int(k)] = num(yo["income"], "stated.by_year income", 2, True)
        if "interest_453a" in yo:
            interest[int(k)] = num(yo["interest_453a"], "stated.by_year interest_453a", 2, True)
    return Stated(lines, income, interest)


def load_worksheet(data: bytes) -> Worksheet:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than %d bytes" % MAX_BYTES)
    try:
        raw = json.loads(data.decode("utf-8"), parse_float=_no_float, parse_constant=_no_const)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise InputError("not valid UTF-8 JSON")
    o = obj(raw, "worksheet", ["sale", "payments", "stated"], ["price_reduction", "gpp_places", "section_453a"])
    sale = parse_sale(o["sale"])
    first, last = sale.year, sale.year + MAX_SPAN
    payments = parse_payments(o["payments"], first)
    places: Optional[int] = None
    g = o.get("gpp_places", "exact")
    if g != "exact":
        places = whole(g, "gpp_places", 4, 12)
    reduction = None
    if "price_reduction" in o:
        r = obj(o["price_reduction"], "price_reduction", ["year", "new_price", "income_reported_before"], [])
        reduction = Reduction(whole(r["year"], "price_reduction.year", first, last), money(r["new_price"], "price_reduction.new_price", False),
                              money(r["income_reported_before"], "price_reduction.income_reported_before"))
    s453a = parse_453a(o["section_453a"], first, last) if "section_453a" in o else None
    return Worksheet(sale, payments, reduction, places, s453a, parse_stated(o["stated"], first, last))
