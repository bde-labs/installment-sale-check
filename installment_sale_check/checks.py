from fractions import Fraction
from typing import Dict, List, Optional

from .model import Finding, Num, Worksheet
from .rules import ZERO, Lines, Year, fmt, interest_453a, lines_of, ratio_of, round_to, yearly


def compare(label: str, check: str, expected: Fraction, stated: Optional[Num], out: List[Finding], places: int = 2) -> None:
    """Compare at the number of decimals the stated value is written with; a match prints nothing."""
    if stated is None:
        return
    if round_to(expected, stated.places) != stated.value:
        out.append(Finding(check, "error", "%s: expected %s, stated %s" % (label, fmt(expected, max(stated.places, places)), fmt(stated.value, stated.places))))


def lines_check(ws: Worksheet, ln: Lines, out: List[Finding]) -> bool:
    out.append(Finding("lines", "info", "line 7 %s, line 10 %s, line 13 %s, line 14 %s, line 16 %s, line 17 %s, line 18 %s" % tuple(fmt(v) for v in (ln.l7, ln.l10, ln.l13, ln.l14, ln.l16, ln.l17, ln.l18))))
    if ln.l14 <= 0:
        out.append(Finding("lines", "error", "not an installment sale (loss): line 14 is %s" % fmt(ln.l14)))
        return False
    for key, value in (("7", ln.l7), ("13", ln.l13), ("14", ln.l14), ("16", ln.l16), ("17", ln.l17), ("18", ln.l18)):
        compare("line " + key, "lines", value, ws.stated.lines.get(key), out)
    return True


def income_check(ws: Worksheet, ln: Lines, years: List[Year], out: List[Finding]) -> None:
    sale = ws.sale
    base = ratio_of(ln.l16, ln.l18, ws.places)
    digits = 6 if ws.places is None else ws.places
    shown = "exact" if ws.places is None else "%d places" % ws.places
    out.append(Finding("ratio-and-income", "info", "gross profit percentage %s (%s)" % (fmt(base, digits), shown)))
    compare("line 19", "ratio-and-income", base, ws.stated.lines.get("19"), out, 4)
    compare("line 20", "ratio-and-income", ln.l17, ws.stated.lines.get("20"), out)
    for y in years:
        out.append(Finding("ratio-and-income", "info", "%d: payments %s at %s, income %s" % (y.year, fmt(y.principal), fmt(y.ratio, digits), fmt(y.income))))
        compare("income %d" % y.year, "ratio-and-income", y.income, ws.stated.income.get(y.year), out)
    compare("line 24", "ratio-and-income", years[0].income, ws.stated.lines.get("24"), out)
    paid = ln.l17 + sum((y.principal for y in years), ZERO)
    total = sum((y.income for y in years), ZERO)
    contract = max(ZERO, ws.reduction.new_price - sale.debt + ln.l17) if ws.reduction is not None else ln.l18
    if paid > contract:
        out.append(Finding("ratio-and-income", "error", "payments %s are more than the contract price %s" % (fmt(paid), fmt(contract))))
    elif paid == contract and ws.reduction is None and round_to(total, 2) != round_to(ln.l16, 2):
        out.append(Finding("ratio-and-income", "warn", "rounded ratio reports %s over the note, gross profit is %s, residue %s" % (fmt(total), fmt(ln.l16), fmt(ln.l16 - total))))
    elif paid < contract:
        out.append(Finding("ratio-and-income", "info", "payments %s do not yet cover the contract price %s" % (fmt(paid), fmt(contract))))
    if sale.recapture > 0:
        first = years[0]
        out.append(Finding("recapture", "info", "recapture %s is ordinary income in %d regardless of payments (Form 4797); it is not part of line 24" % (fmt(sale.recapture), sale.year)))
        for label, stated in (("line 24", ws.stated.lines.get("24")), ("income %d" % sale.year, ws.stated.income.get(sale.year))):
            if stated is not None and stated.value != round_to(first.income, stated.places) and stated.value == round_to(first.income + sale.recapture, stated.places):
                out.append(Finding("recapture", "error", "%s counts the recapture again: stated %s is expected %s plus %s" % (label, fmt(stated.value, stated.places), fmt(first.income), fmt(sale.recapture))))
        line25 = ws.stated.lines.get("25")
        if line25 is not None and line25.value == sale.recapture:
            out.append(Finding("recapture", "error", "line 25 holds the line 12 recapture %s; line 25 is for other recapture" % fmt(sale.recapture)))


def reduction_check(ws: Worksheet, ln: Lines, new_ratio: Optional[Fraction], left: Optional[Fraction], out: List[Finding]) -> None:
    red = ws.reduction
    if red is None or left is None:
        return
    if new_ratio is None:
        out.append(Finding("price-reduction", "error", "nothing is left to collect after the price reduction: remaining installments %s" % fmt(left)))
        return
    out.append(Finding("price-reduction", "info", "new price %s, %d: remaining installments %s, new ratio %s applies to payments from %d" % (fmt(red.new_price), red.year, fmt(left), fmt(new_ratio, 6 if ws.places is None else ws.places), red.year)))


def interest_check(ws: Worksheet, ln: Lines, years: List[Year], out: List[Finding], new_ratio: Optional[Fraction] = None) -> None:
    c = ws.s453a
    if c is None:
        return
    ratio = ratio_of(ln.l16, ln.l18, ws.places)
    pct, rows = interest_453a(ws.sale, ln, ws.payments, ratio, c, red=ws.reduction, new_ratio=new_ratio, extra_years=ws.stated.interest)
    if pct is None:
        why = "exempt (%s)" % c.exempt if c.exempt != "none" else "sale price is not over 150000.00 or obligations at year end are not over 5000000.00"
        out.append(Finding("section-453a", "info", "no interest on deferred tax: " + why))
        for y, stated in sorted(ws.stated.interest.items()):
            compare("interest %d" % y, "section-453a", ZERO, stated, out)
        return
    out.append(Finding("section-453a", "info", "applicable percentage %s, fixed in %d for all later years" % (fmt(pct, 6), ws.sale.year)))
    rates = sorted(set(top for share, top in c.slices))
    if c.taxpayer == "individual" and Fraction(1, 5) in rates and Fraction(1, 4) in rates:
        out.append(Finding("section-453a", "info", "slices mix 20 and 25 percent; Pub. 537 does not work the rate for unrecaptured section 1250 gain"))
    for r in rows:
        out.append(Finding("section-453a", "info", "%d: outstanding %s, unrecognized gain %s, deferred tax %s, interest %s" % (r.year, fmt(r.outstanding), fmt(r.unrecognized), fmt(r.deferred), fmt(r.interest))))
        compare("interest %d" % r.year, "section-453a", r.interest, ws.stated.interest.get(r.year), out)


def evaluate(ws: Worksheet) -> List[Finding]:
    out: List[Finding] = []
    ln = lines_of(ws.sale)
    if not lines_check(ws, ln, out):
        return out
    years, new_ratio, left = yearly(ws.sale, ln, ws.payments, ws.reduction, ws.places, extra_years=ws.stated.income)
    income_check(ws, ln, years, out)
    reduction_check(ws, ln, new_ratio, left, out)
    interest_check(ws, ln, years, out, new_ratio=new_ratio)
    return out
