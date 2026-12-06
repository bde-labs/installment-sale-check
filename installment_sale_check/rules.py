"""Form 6252 line arithmetic, Pub. 537 Worksheet B and section 453A interest, with exact fractions.

Sources (public domain): IRS Form 6252 (2026) and its instructions, IRS Publication 537 (2025),
26 U.S.C. 453, 453A and 26 CFR 1.453-12. The rules are restated as arithmetic, not quoted.
"""
from fractions import Fraction
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from .model import InputError, Reduction, Sale, Section453A

ZERO = Fraction(0)
SALE_FLOOR = Fraction(150000)
DEBT_FLOOR = Fraction(5000000)


class Lines(NamedTuple):
    l7: Fraction
    l10: Fraction
    l13: Fraction
    l14: Fraction
    l16: Fraction
    l17: Fraction
    l18: Fraction


class Year(NamedTuple):
    year: int
    principal: Fraction
    ratio: Fraction
    income: Fraction


def lines_of(s: Sale) -> Lines:
    l7 = s.price - s.debt
    l10 = s.cost - s.depreciation
    l13 = l10 + s.expenses + s.recapture
    l14 = s.price - l13
    l17 = max(ZERO, s.debt - l13)
    return Lines(l7, l10, l13, l14, l14 - s.exclusion, l17, l7 + l17)


def round_to(x: Fraction, places: int) -> Fraction:
    """Round half up (away from zero) to a number of decimals."""
    scale = Fraction(10) ** places
    n = abs(x) * scale + Fraction(1, 2)
    r = Fraction(n.numerator // n.denominator) / scale
    return -r if x < 0 else r


def fmt(x: Fraction, places: int = 2) -> str:
    r = round_to(x, places)
    scaled = abs(r) * 10 ** places
    digits = str(scaled.numerator // scaled.denominator).rjust(places + 1, "0")
    body = digits[:-places] + "." + digits[-places:] if places else digits
    return ("-" if r < 0 else "") + body


def ratio_of(profit: Fraction, base: Fraction, places: Optional[int]) -> Fraction:
    r = profit / base
    return r if places is None else round_to(r, places)


def span(payments: Dict[int, Fraction], first: int, extra_years: Optional[Iterable[int]] = None) -> List[int]:
    years = [first] + list(payments)
    if extra_years is not None:
        years.extend(extra_years)
    return list(range(first, max(years) + 1))


def yearly(s: Sale, ln: Lines, payments: Dict[int, Fraction], red: Optional[Reduction], places: Optional[int], extra_years: Optional[Iterable[int]] = None) -> Tuple[List[Year], Optional[Fraction], Optional[Fraction]]:
    """Income per year (line 24, never below 0). Returns the years, the Worksheet B ratio and the remaining installments."""
    base = ratio_of(ln.l16, ln.l18, places)
    new_ratio: Optional[Fraction] = None
    left: Optional[Fraction] = None
    if red is not None:
        before = sum((v for y, v in payments.items() if y < red.year), ZERO)
        left = red.new_price - s.debt - before
        if left > 0:
            new_ratio = ratio_of(red.new_price - ln.l10 - s.expenses - s.recapture - red.reported, left, places)
    out: List[Year] = []
    for y in span(payments, s.year, extra_years):
        paid = payments.get(y, ZERO)
        r = new_ratio if new_ratio is not None and red is not None and y >= red.year else base
        out.append(Year(y, paid, r, max(ZERO, ((ln.l17 if y == s.year else ZERO) + paid) * r)))
    return out, new_ratio, left


class Interest(NamedTuple):
    year: int
    outstanding: Fraction
    unrecognized: Fraction
    deferred: Fraction
    interest: Fraction


def outstanding_at(face: Fraction, payments: Dict[int, Fraction], y: int) -> Fraction:
    return max(ZERO, face - sum((v for k, v in payments.items() if k <= y), ZERO))


def interest_453a(
    s: Sale,
    ln: Lines,
    payments: Dict[int, Fraction],
    ratio: Fraction,
    c: Section453A,
    red: Optional[Reduction] = None,
    new_ratio: Optional[Fraction] = None,
    extra_years: Optional[Iterable[int]] = None,
) -> Tuple[Optional[Fraction], List[Interest]]:
    """Returns the applicable percentage (None when no charge applies) and the interest per year."""
    sale_reduced = red is not None and red.year == s.year
    sale_price = red.new_price if sale_reduced else s.price
    sale_face = (red.new_price - s.debt) if sale_reduced else ln.l7
    aggregate = outstanding_at(sale_face, payments, s.year) + c.other
    if c.exempt != "none" or sale_price <= SALE_FLOOR or aggregate <= DEBT_FLOOR:
        return None, []
    pct = (aggregate - DEBT_FLOOR) / aggregate
    blended = sum((share * top for share, top in c.slices), ZERO)
    last_payment_year = max([s.year] + list(payments))
    out: List[Interest] = []
    for y in span(payments, s.year, extra_years):
        if red is not None and y >= red.year:
            face = red.new_price - s.debt
            r = new_ratio if new_ratio is not None else ZERO
        else:
            face = ln.l7
            r = ratio
        left = outstanding_at(face, payments, y)
        gain = max(ZERO, left * r)
        deferred = gain * blended
        uses = c.rates[y] if y in c.rates else c.default_rate
        if uses is None:
            if deferred == 0 and y > last_payment_year:
                out.append(Interest(y, left, gain, deferred, ZERO))
                continue
            raise InputError("section_453a.underpayment_rate has no entry for year %d" % y)
        out.append(Interest(y, left, gain, deferred, deferred * pct * uses))
    return pct, out
