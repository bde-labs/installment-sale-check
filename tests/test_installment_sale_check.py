import contextlib
import copy
import io
import json
import os
import unittest
from fractions import Fraction
from typing import Any, Dict, List, Optional

from installment_sale_check.checks import evaluate
from installment_sale_check.cli import main
from installment_sale_check.model import InputError, Worksheet, load_worksheet
from installment_sale_check.rules import fmt, lines_of, round_to, yearly

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sample(name: str) -> Dict[str, Any]:
    with open(os.path.join(ROOT, "samples", name), "rb") as fh:
        data: Dict[str, Any] = json.loads(fh.read().decode("utf-8"))
    return data


def build(o: Dict[str, Any]) -> Worksheet:
    return load_worksheet(json.dumps(o).encode("utf-8"))


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(build(o))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def make(price: str, debt: str, cost: str, dep: str, exp: str, rec: str, pay: Optional[List[str]] = None, **more: Any) -> Dict[str, Any]:
    sale = {"selling_price": price, "assumed_debt": debt, "cost_basis": cost, "depreciation": dep, "selling_expenses": exp, "recapture_1245_1250": rec, "year_of_sale": 2026}
    payments = [{"year": 2026 + i, "principal": p} for i, p in enumerate(pay or [])]
    o: Dict[str, Any] = {"sale": sale, "payments": payments, "stated": {}}
    o.update(more)
    return o


def incomes(o: Dict[str, Any]) -> List[str]:
    ws = build(o)
    years, new_ratio, left = yearly(ws.sale, lines_of(ws.sale), ws.payments, ws.reduction, ws.places)
    return [fmt(y.income) for y in years]


class InstallmentSaleTests(unittest.TestCase):
    def test_pub537_examples(self) -> None:
        a = lines(make("6000", "0", "4500", "0", "0", "0", ["1000"]))
        self.assertTrue(has(a, "gross profit percentage 0.250000"))
        b = make("25000", "15000", "19000", "0", "1000", "0", ["2000"])
        ln = lines_of(build(b).sale)
        self.assertEqual((ln.l16, ln.l17, ln.l18), (Fraction(5000), Fraction(0), Fraction(10000)))
        self.assertTrue(has(lines(b), "gross profit percentage 0.500000"))
        c = make("9000", "6000", "4400", "0", "600", "0", ["500"])
        ln = lines_of(build(c).sale)
        self.assertEqual((ln.l13, ln.l17, ln.l18), (Fraction(5000), Fraction(1000), Fraction(4000)))
        out = lines(c)
        self.assertTrue(has(out, "gross profit percentage 1.000000"))
        self.assertTrue(has(out, "2026: payments 500.00 at 1.000000, income 1500.00"))
        w = make("100000", "0", "40000", "0", "0", "0", ["20000", "20000", "15000", "15000", "15000"], price_reduction={"year": 2028, "new_price": "85000", "income_reported_before": "24000"})
        self.assertEqual(incomes(w), ["12000.00", "12000.00", "0.00", "0.00", "0.00"][:2] + ["7000.00", "7000.00", "7000.00"])
        self.assertTrue(has(lines(w), "price-reduction info: new price 85000.00, 2028: remaining installments 45000.00, new ratio 0.466667"))
        w["gpp_places"] = 4
        self.assertEqual(incomes(w)[2], "7000.50")
        late = copy.deepcopy(w)
        late["payments"] = [{"year": 2026, "principal": "20000"}, {"year": 2027, "principal": "20000"}, {"year": 2029, "principal": "45000"}]
        self.assertTrue(has(lines(late), "remaining installments 45000.00"))
        gone = copy.deepcopy(w)
        gone["price_reduction"]["new_price"] = "40000"
        self.assertTrue(has(lines(gone), "price-reduction error: nothing is left to collect"))
        excess_debt_cut = make(
            "9000", "6000", "4400", "0", "600", "0", ["500", "2000"],
            price_reduction={"year": 2027, "new_price": "8500", "income_reported_before": "1500"},
        )
        self.assertEqual(incomes(excess_debt_cut), ["1500.00", "2000.00"])
        ed_out = lines(excess_debt_cut)
        self.assertTrue(has(ed_out, "remaining installments 2000.00, new ratio 1.000000"))
        self.assertFalse(has(ed_out, "error"))
        over_cut = copy.deepcopy(sample("price_cut.json"))
        over_cut["payments"].append({"year": 2029, "principal": "10000"})
        over_cut_out = lines(over_cut)
        self.assertTrue(has(over_cut_out, "ratio-and-income error: payments 95000.00 are more than the contract price 85000.00"))
        self.assertFalse(has(lines(sample("price_cut.json")), "do not yet cover the contract price"))

    def test_synthetic_a(self) -> None:
        o = make("500000", "300000", "400000", "250000", "30000", "20000", ["50000"])
        ln = lines_of(build(o).sale)
        self.assertEqual((ln.l13, ln.l14, ln.l17, ln.l18), (Fraction(200000), Fraction(300000), Fraction(100000), Fraction(300000)))
        self.assertEqual(incomes(o), ["150000.00"])
        out = lines(o)
        self.assertTrue(has(out, "recapture info: recapture 20000.00 is ordinary income in 2026"))
        self.assertFalse(has(out, "error"))
        for key, value in (("24", "170000.00"),):
            bad = copy.deepcopy(o)
            bad["stated"] = {"lines": {key: value}}
            self.assertTrue(has(lines(bad), "recapture error: line 24 counts the recapture again"))
        by_year = copy.deepcopy(o)
        by_year["stated"] = {"by_year": {"2026": {"income": "170000.00"}}}
        self.assertTrue(has(lines(by_year), "recapture error: income 2026 counts the recapture again"))
        line25 = copy.deepcopy(o)
        line25["stated"] = {"lines": {"25": "20000.00"}}
        self.assertTrue(has(lines(line25), "recapture error: line 25 holds the line 12 recapture"))
        self.assertFalse(has(lines(sample("clean_b.json")), "error"))
        small_rec = make("100", "0", "50", "0", "0", "0.01", ["100"], stated={"lines": {"24": "50"}, "by_year": {"2026": {"income": "50"}}})
        self.assertFalse(has(lines(small_rec), "error"))
        small_rec_exact = copy.deepcopy(small_rec)
        small_rec_exact["stated"] = {"lines": {"24": "50.00"}, "by_year": {"2026": {"income": "50.00"}}}
        small_rec_out = lines(small_rec_exact)
        self.assertTrue(has(small_rec_out, "recapture error: line 24 counts the recapture again"))
        self.assertTrue(has(small_rec_out, "recapture error: income 2026 counts the recapture again"))

    def test_synthetic_b(self) -> None:
        o = make("400000", "100000", "300000", "60000", "24000", "10000", ["60000", "120000", "120000"])
        ln = lines_of(build(o).sale)
        self.assertEqual((ln.l13, ln.l16, ln.l17, ln.l18), (Fraction(274000), Fraction(126000), Fraction(0), Fraction(300000)))
        self.assertEqual(incomes(o), ["25200.00", "50400.00", "50400.00"])
        self.assertEqual(sum(Fraction(x) for x in incomes(o)), Fraction(126000))
        self.assertTrue(has(lines(o), "gross profit percentage 0.420000"))
        wrong = copy.deepcopy(o)
        wrong["stated"] = {"lines": {"13": "264000.00", "19": "0.4100"}, "by_year": {"2026": {"income": "24600.00"}}}
        out = lines(wrong)
        self.assertTrue(has(out, "lines error: line 13: expected 274000.00, stated 264000.00"))
        self.assertTrue(has(out, "ratio-and-income error: line 19: expected 0.4200, stated 0.4100"))
        self.assertTrue(has(out, "ratio-and-income error: income 2026: expected 25200.00, stated 24600.00"))
        home = copy.deepcopy(o)
        home["sale"]["home_exclusion"] = "26000"
        self.assertTrue(has(lines(home), "line 16 100000.00"))
        home_cut = copy.deepcopy(home)
        home_cut["payments"] = [{"year": 2026, "principal": "60000"}, {"year": 2027, "principal": "220000"}]
        home_cut["price_reduction"] = {"year": 2027, "new_price": "380000", "income_reported_before": "20000"}
        home_cut["stated"] = {"by_year": {"2026": {"income": "20000.00"}, "2027": {"income": "60000.00"}}}
        self.assertEqual(incomes(home_cut), ["20000.00", "60000.00"])
        self.assertFalse(has(lines(home_cut), "error"))
        over = copy.deepcopy(o)
        over["payments"].append({"year": 2029, "principal": "1"})
        self.assertTrue(has(lines(over), "ratio-and-income error: payments 300001.00 are more than the contract price"))
        late_stated = copy.deepcopy(sample("clean_b.json"))
        late_stated["stated"]["by_year"]["2029"] = {"income": "999999.00"}
        self.assertTrue(has(lines(late_stated), "ratio-and-income error: income 2029: expected 0.00, stated 999999.00"))

    def test_synthetic_c(self) -> None:
        pay = ["60000", "48000", "48000", "48000", "48000", "48000"]
        exact = make("300000", "0", "200000", "0", "0", "0", pay)
        self.assertEqual(sum(Fraction(x) for x in incomes(exact)), Fraction(100000))
        self.assertFalse(has(lines(exact), "warn"))
        four = make("300000", "0", "200000", "0", "0", "0", pay, gpp_places=4)
        self.assertEqual(fmt(sum(Fraction(x) for x in incomes(four))), "99990.00")
        self.assertTrue(has(lines(four), "ratio-and-income warn: rounded ratio reports 99990.00 over the note, gross profit is 100000.00, residue 10.00"))
        five = make("300000", "0", "200000", "0", "0", "0", pay, gpp_places=5)
        self.assertEqual(fmt(sum(Fraction(x) for x in incomes(five))), "99999.00")
        self.assertTrue(has(lines(five), "residue 1.00"))
        self.assertEqual(fmt(round_to(Fraction(1, 3), 4), 4), "0.3333")
        self.assertEqual(fmt(Fraction(5, 2), 0), "3")
        self.assertEqual(fmt(Fraction(-5, 2), 0), "-3")
        self.assertEqual(fmt(Fraction(1, 200), 2), "0.01")

    def test_loss(self) -> None:
        o = make("100000", "0", "100000", "0", "1", "0", ["10000"])
        out = lines(o)
        self.assertTrue(has(out, "lines error: not an installment sale (loss): line 14 is -1.00"))
        self.assertFalse(has(out, "ratio-and-income"))
        zero = make("100000", "0", "100000", "0", "0", "0", ["10000"])
        self.assertTrue(has(lines(zero), "lines error: not an installment sale (loss): line 14 is 0.00"))
        self.assertEqual(run([path("loss.json")])[0], 1)

    def test_453a_pub_example(self) -> None:
        o = sample("pub_453a.json")
        out = lines(o)
        self.assertTrue(has(out, "applicable percentage 0.642857, fixed in 2022"))
        self.assertTrue(has(out, "2022: outstanding 14000000.00, unrecognized gain 13533380.00, deferred tax 2842009.80, interest 109620.38"))
        self.assertTrue(has(out, "2023: outstanding 9000000.00, unrecognized gain 8700030.00, deferred tax 1827006.30, interest 93960.32"))
        self.assertTrue(has(out, "2024: outstanding 0.00, unrecognized gain 0.00"))
        self.assertFalse(has(out, "error"))
        exact = copy.deepcopy(o)
        del exact["gpp_places"]
        exact["stated"] = {"by_year": {"2022": {"income": "966666.67", "interest_453a": "109620.00"}, "2023": {"income": "4833333.33", "interest_453a": "93960.00"}}}
        self.assertFalse(has(lines(exact), "error"))
        four = copy.deepcopy(o)
        four["gpp_places"] = 4
        self.assertTrue(has(lines(four), "deferred tax 2842098.00"))
        wrong = copy.deepcopy(o)
        wrong["stated"] = {"by_year": {"2022": {"income": "966670.00", "interest_453a": "109000"}}}
        self.assertTrue(has(lines(wrong), "section-453a error: interest 2022: expected 109620.38, stated 109000"))
        missing = copy.deepcopy(o)
        missing["section_453a"]["underpayment_rate"] = {"2022": "0.06"}
        with self.assertRaises(InputError):
            evaluate(build(missing))
        late_interest = copy.deepcopy(o)
        late_interest["stated"] = {"by_year": {"2025": {"income": "0.00", "interest_453a": "500.00"}}}
        late_int_out = lines(late_interest)
        self.assertTrue(has(late_int_out, "section-453a error: interest 2025: expected 0.00, stated 500.00"))

    def test_453a_synthetic(self) -> None:
        o = sample("s453a_synthetic.json")
        self.assertTrue(has(lines(o), "2026: outstanding 7000000.00, unrecognized gain 5250000.00, deferred tax 1050000.00, interest 21000.00"))
        self.assertFalse(has(lines(o), "error"))
        equal = copy.deepcopy(o)
        equal["payments"] = [{"year": 2026, "principal": "3000000"}, {"year": 2027, "principal": "5000000"}]
        equal["stated"] = {"by_year": {"2026": {"income": "2250000.00", "interest_453a": "0"}}}
        out = lines(equal)
        self.assertTrue(has(out, "section-453a info: no interest on deferred tax: sale price is not over 150000.00 or obligations at year end are not over 5000000.00"))
        self.assertFalse(has(out, "error"))
        small = make("150000", "0", "100000", "0", "0", "0", ["1000"], section_453a=o["section_453a"])
        self.assertTrue(has(lines(small), "no interest on deferred tax"))
        other = copy.deepcopy(equal)
        other["section_453a"]["other_obligations_same_year"] = "1"
        self.assertTrue(has(lines(other), "applicable percentage 0.000000"))
        farm = copy.deepcopy(o)
        farm["section_453a"]["exempt"] = "farm"
        self.assertTrue(has(lines(farm), "no interest on deferred tax: exempt (farm)"))
        mixed = copy.deepcopy(o)
        mixed["section_453a"]["rate_slices"] = [{"share_of_gain": "0.25", "max_rate": "0.25"}, {"share_of_gain": "0.75", "max_rate": "0.2"}]
        self.assertTrue(has(lines(mixed), "slices mix 20 and 25 percent"))
        self.assertTrue(has(lines(mixed), "deferred tax 1115625.00"))
        corp = copy.deepcopy(mixed)
        corp["section_453a"]["taxpayer"] = "corporation"
        self.assertFalse(has(lines(corp), "slices mix"))
        reduced_paid = copy.deepcopy(o)
        reduced_paid["price_reduction"] = {"year": 2027, "new_price": "7000000", "income_reported_before": "750000"}
        reduced_paid["payments"] = [{"year": 2026, "principal": "1000000"}, {"year": 2027, "principal": "6000000"}]
        reduced_paid["stated"] = {"by_year": {"2026": {"income": "750000.00", "interest_453a": "21000.00"}, "2027": {"income": "4250000.00", "interest_453a": "0.00"}}}
        reduced_paid_out = lines(reduced_paid)
        self.assertTrue(has(reduced_paid_out, "2027: outstanding 0.00, unrecognized gain 0.00, deferred tax 0.00, interest 0.00"))
        self.assertFalse(has(reduced_paid_out, "error"))
        reduced_partial = copy.deepcopy(reduced_paid)
        reduced_partial["payments"] = [{"year": 2026, "principal": "1000000"}, {"year": 2027, "principal": "3000000"}, {"year": 2028, "principal": "3000000"}]
        reduced_partial["stated"] = {"by_year": {"2026": {"income": "750000.00", "interest_453a": "21000.00"}, "2027": {"income": "2125000.00", "interest_453a": "8500.00"}, "2028": {"income": "2125000.00", "interest_453a": "0.00"}}}
        reduced_partial_out = lines(reduced_partial)
        self.assertTrue(has(reduced_partial_out, "2027: outstanding 3000000.00, unrecognized gain 2125000.00, deferred tax 425000.00, interest 8500.00"))
        self.assertFalse(has(reduced_partial_out, "error"))
        reduced_loss = copy.deepcopy(o)
        reduced_loss["price_reduction"] = {"year": 2027, "new_price": "2500000", "income_reported_before": "750000"}
        reduced_loss["payments"] = [{"year": 2026, "principal": "1000000"}, {"year": 2027, "principal": "500000"}]
        reduced_loss["stated"] = {"by_year": {"2026": {"income": "750000.00", "interest_453a": "21000.00"}, "2027": {"income": "0.00", "interest_453a": "0.00"}}}
        reduced_loss_out = lines(reduced_loss)
        self.assertTrue(has(reduced_loss_out, "2027: outstanding 1000000.00, unrecognized gain 0.00, deferred tax 0.00, interest 0.00"))
        self.assertFalse(has(reduced_loss_out, "error"))
        sale_year_cut = copy.deepcopy(o)
        sale_year_cut["price_reduction"] = {"year": 2026, "new_price": "6000000", "income_reported_before": "0"}
        sale_year_cut["payments"] = [{"year": 2026, "principal": "1000000"}, {"year": 2027, "principal": "5000000"}]
        sale_year_cut["stated"] = {"by_year": {"2026": {"income": "666666.67", "interest_453a": "0.00"}}}
        sale_year_cut_out = lines(sale_year_cut)
        self.assertTrue(has(sale_year_cut_out, "no interest on deferred tax"))
        self.assertFalse(has(sale_year_cut_out, "error"))

    def test_bad_input(self) -> None:
        for args in ([], [""], ["--bogus"], [path("float.json")], [path("missing.json")]):
            result = run(args)
            self.assertEqual(result[0], 2)
            self.assertEqual(result[1], "")
            self.assertTrue(result[2].startswith("error: "))
        self.assertIn("a float literal is not allowed", run([path("float.json")])[2])
        clean = run([path("clean_b.json")])
        self.assertEqual(clean[0], 0)
        self.assertTrue(clean[1].endswith("files: 1, errors: 0, warnings: 0" + chr(10)))
        both = run([path("clean_b.json"), path("double_count.json")])
        self.assertEqual(both[0], 1)
        self.assertEqual(run([path("residue.json")])[0], 0)
        for name in os.listdir(os.path.join(ROOT, "samples")):
            if name != "float.json":
                self.assertTrue(all(32 <= ord(c) < 127 or c == chr(10) for c in run([path(name)])[1]))
        base = make("100000", "0", "40000", "0", "0", "0", ["1000"])
        for change in ({"extra": 1}, {"gpp_places": 3}, {"gpp_places": "5"}, {"sale": {"selling_price": 5}}, {"payments": [{"year": 2020, "principal": "1"}]}, {"payments": [{"year": 2026, "principal": "0"}]},
                       {"payments": [{"year": 2026, "principal": 5}]}, {"stated": {"lines": {"9": "1"}}}, {"stated": {"by_year": {"1999": {"income": "1"}}}}, {"stated": {"lines": {"7": "1.234"}}}):
            o = copy.deepcopy(base)
            o.update(change)
            with self.assertRaises(InputError):
                load_worksheet(json.dumps(o).encode("utf-8"))
        bad_sale = copy.deepcopy(base)
        bad_sale["sale"]["depreciation"] = "50000"
        with self.assertRaises(InputError):
            build(bad_sale)
        bad_debt = copy.deepcopy(base)
        bad_debt["sale"]["assumed_debt"] = "100001"
        with self.assertRaises(InputError):
            build(bad_debt)
        shares = copy.deepcopy(sample("s453a_synthetic.json"))
        shares["section_453a"]["rate_slices"][0]["share_of_gain"] = "0.4"
        with self.assertRaises(InputError):
            build(shares)
        with self.assertRaises(InputError):
            load_worksheet(b"[1]")
        with self.assertRaises(InputError):
            load_worksheet(b"NaN")
        with self.assertRaises(InputError):
            load_worksheet(b"x" * 1000001)


def path(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def run(args: List[str]) -> List[Any]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return [code, out.getvalue(), err.getvalue()]


if __name__ == "__main__":
    unittest.main()
