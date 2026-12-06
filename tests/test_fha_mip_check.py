"""fha_mip_check: UFMIP, LTV and annual MIP checks for made-up FHA loans."""
import io
import json
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from fha_mip_check.cli import main
from fha_mip_check.load import read_loan
from fha_mip_check.model import Finding, Loan, Result
from fha_mip_check.rules import annual_row, check_loan, short

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
NL = chr(10)
THR = Decimal("726200")


def make(**kw: Any) -> Dict[str, Any]:
    doc: Dict[str, Any] = {
        "id": "T-1", "program": "standard", "transaction": "purchase", "term_months": 360,
        "purchase_price": "300000", "inducements": "0", "property_value": "310000",
        "base_loan_amount": "289500", "ufmip_financed": True, "threshold": "726200",
    }
    doc.update(kw)
    return doc


def check(**kw: Any) -> Result:
    return check_loan("t.json", read_loan(make(**kw)))


def lines(result: Result, check_id: str) -> List[Finding]:
    return [f for f in result.findings if f.check == check_id]


def row(term: int, base: str, ltv: str, program: str = "standard") -> str:
    return short(annual_row(program, term, Decimal(base), THR, Decimal(ltv)))


def run(doc: object, *flags: str) -> Tuple[int, str, str]:
    data = doc if isinstance(doc, bytes) else json.dumps(doc).encode("utf-8")
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["t.json"], out, err, lambda path: data)
    return code, out.getvalue(), err.getvalue()


def sample(name: str) -> bytes:
    with open(os.path.join(SAMPLES, name), "rb") as handle:
        return handle.read()


class WholeDollarUfmip(unittest.TestCase):
    def test_ufmip_289500_financed(self) -> None:
        u = check().summary.ufmip
        self.assertEqual((u.amount, u.total, u.financed_part, u.cash_remainder), (Decimal("5066.25"), Decimal(294566), Decimal(5066), Decimal("0.25")))

    def test_ufmip_726200_financed(self) -> None:
        u = check(base_loan_amount="726200").summary.ufmip
        self.assertEqual((u.amount, u.total), (Decimal("12708.50"), Decimal(738908)))

    def test_ufmip_100001_financed(self) -> None:
        u = check(base_loan_amount="100001").summary.ufmip
        self.assertEqual((u.amount, u.total), (Decimal("1750.0175"), Decimal(101751)))

    def test_stated_total_with_cents_is_error(self) -> None:
        found = lines(check(stated={"total_loan_amount": "294566.25"}), "ufmip")
        self.assertEqual([f.severity for f in found], ["error"])
        self.assertIn("not a whole dollar", found[0].message)

    def test_ufmip_289500_cash(self) -> None:
        r = check(ufmip_financed=False, stated={"total_loan_amount": "289500", "ufmip": "5066.25"})
        self.assertEqual((r.summary.ufmip.total, r.summary.ufmip.amount, r.findings), (Decimal(289500), Decimal("5066.25"), []))

    def test_stated_ufmip_must_match_full_premium_not_financed_portion(self) -> None:
        found = lines(check(stated={"ufmip": "5066", "total_loan_amount": "294566"}), "ufmip")
        self.assertEqual([f.severity for f in found], ["error"])
        self.assertIn("stated UFMIP 5066.00 differs from expected 5066.25", found[0].message)
        self.assertEqual(lines(check(stated={"ufmip": "5066.25", "total_loan_amount": "294566"}), "ufmip"), [])

    def test_financed_portion_preserves_fractional_dollars_in_cli_output(self) -> None:
        loan = make(base_loan_amount="100000.50", purchase_price="120000", property_value="120000")
        code, out, err = run({"loans": [loan]})
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ufmip=1750.00875 financed=1749.50 cash_remainder=0.50875 total=101750", out)
        jcode, jout, jerr = run({"loans": [loan]}, "--json")
        self.assertEqual((jcode, jerr), (0, ""))
        doc = json.loads(jout)
        self.assertEqual(doc["loans"][0]["financed_part"], "1749.50")
        self.assertEqual(doc["loans"][0]["cash_remainder"], "0.50875")
        self.assertEqual(doc["loans"][0]["ufmip"], "1750.00875")
        self.assertEqual(doc["loans"][0]["total_loan_amount"], "101750")

    def test_fractional_base_with_zero_ufmip_has_zero_financed_and_cash_remainder(self) -> None:
        loan = make(program="section_248", base_loan_amount="240000.50", ufmip_financed=True)
        u = check(program="section_248", base_loan_amount="240000.50", ufmip_financed=True).summary.ufmip
        self.assertEqual((u.amount, u.total, u.financed_part, u.cash_remainder), (Decimal(0), Decimal(240000), Decimal(0), Decimal(0)))
        code, out, err = run({"loans": [loan]}, "--json")
        self.assertEqual((code, err), (0, ""))
        row_doc = json.loads(out)["loans"][0]
        self.assertEqual(row_doc["ufmip"], "0.00")
        self.assertEqual(row_doc["financed_part"], "0.00")
        self.assertEqual(row_doc["cash_remainder"], "0.00")
        self.assertEqual(row_doc["total_loan_amount"], "240000")

    def test_fractional_base_with_insufficient_ufmip_does_not_go_negative(self) -> None:
        u = check(
            program="streamline_pre_2009",
            transaction="refinance",
            base_loan_amount="2000.50",
            property_value="5000",
            ufmip_financed=True,
        ).summary.ufmip
        self.assertEqual(u.amount, Decimal("0.20005"))
        self.assertEqual(u.total, Decimal(2000))
        self.assertEqual(u.financed_part, Decimal(0))
        self.assertEqual(u.cash_remainder, Decimal("0.20005"))


class ProgramUfmip(unittest.TestCase):
    def test_streamline_pre_2009_ufmip(self) -> None:
        u = check(program="streamline_pre_2009", transaction="refinance", base_loan_amount="150000").summary.ufmip
        self.assertEqual((u.amount, u.total), (Decimal("15.00"), Decimal(150015)))

    def test_section_247_financed_and_cash(self) -> None:
        fin = check(program="section_247", base_loan_amount="200000").summary.ufmip
        cash = check(program="section_247", base_loan_amount="200000", ufmip_financed=False).summary.ufmip
        self.assertEqual((fin.amount, fin.total, cash.amount, cash.total), (Decimal(7600), Decimal(207600), Decimal(7322), Decimal(200000)))

    def test_section_247_term_bands(self) -> None:
        rates = [str(check(program="section_247", term_months=t).summary.ufmip.rate) for t in (216, 217, 264, 265, 300, 301)]
        self.assertEqual(rates, ["2.400", "3.000", "3.000", "3.600", "3.600", "3.800"])
        cash = [str(check(program="section_247", term_months=t, ufmip_financed=False).summary.ufmip.rate) for t in (216, 217, 265, 301)]
        self.assertEqual(cash, ["2.344", "2.913", "3.475", "3.661"])

    def test_section_248_has_no_ufmip(self) -> None:
        u = check(program="section_248").summary.ufmip
        self.assertEqual((u.amount, u.total), (Decimal(0), Decimal(289500)))


class LtvChecks(unittest.TestCase):
    def test_ltv_purchase_adjusted_value(self) -> None:
        s = check().summary
        self.assertEqual((s.adjusted_value, str(s.ltv)), (Decimal(300000), "96.5"))

    def test_ltv_stated_includes_ufmip_is_error(self) -> None:
        found = lines(check(stated={"ltv": "98.19"}), "ltv")
        self.assertEqual([f.severity for f in found], ["error"])
        self.assertIn("includes financed UFMIP (conventional formula)", found[0].message)
        plain = lines(check(stated={"ltv": "90"}), "ltv")
        self.assertNotIn("conventional", plain[0].message)
        self.assertEqual(lines(check(stated={"ltv": "96.50"}), "ltv"), [])

    def test_ltv_inducements(self) -> None:
        self.assertEqual(check(inducements="5000").summary.adjusted_value, Decimal(295000))

    def test_ltv_203k_uses_after_improved_value(self) -> None:
        s = check(program="203k", base_loan_amount="200000", after_improved_value="250000").summary
        self.assertEqual((s.adjusted_value, str(s.ltv)), (Decimal(250000), "80"))

    def test_ltv_refinance_12_month_rule(self) -> None:
        kw: Dict[str, Any] = {"transaction": "refinance", "purchase_price": "200000", "improvements": "10000", "property_value": "260000", "acquired_within_12_months": True}
        self.assertEqual(check(**kw).summary.adjusted_value, Decimal(210000))
        self.assertEqual(check(acquired_by_gift_or_inheritance=True, **kw).summary.adjusted_value, Decimal(260000))
        kw["acquired_within_12_months"] = False
        self.assertEqual(check(**kw).summary.adjusted_value, Decimal(260000))


class AnnualRows(unittest.TestCase):
    def test_annual_rows_360_months(self) -> None:
        got = [row(360, "289500", x) for x in ("90.00", "90.01", "95.00", "95.01")]
        self.assertEqual(got, ["50 bps/11y", "50 bps/term", "50 bps/term", "55 bps/term"])

    def test_annual_rows_threshold_boundary(self) -> None:
        self.assertEqual(row(360, "726200", "96.5"), "55 bps/term")
        self.assertEqual(row(360, "726201", "96.5"), "75 bps/term")
        self.assertEqual(row(360, "726201", "90.00"), "70 bps/11y")
        self.assertEqual(row(360, "726201", "92"), "70 bps/term")

    def test_annual_rows_term_boundary(self) -> None:
        self.assertEqual(row(180, "300000", "90.00"), "15 bps/11y")
        self.assertEqual(row(180, "300000", "90.01"), "40 bps/term")
        self.assertEqual(row(181, "300000", "90.01"), "50 bps/term")

    def test_annual_rows_180_months_high_balance(self) -> None:
        got = [row(180, "800000", x) for x in ("78.00", "78.01", "90.00", "90.01")]
        self.assertEqual(got, ["15 bps/11y", "40 bps/11y", "40 bps/11y", "65 bps/term"])

    def test_other_programs_rows(self) -> None:
        self.assertEqual(row(360, "300000", "90.00", "streamline_pre_2009"), "55 bps/11y")
        self.assertEqual(row(360, "300000", "90.01", "streamline_pre_2009"), "55 bps/term")
        self.assertEqual(row(360, "300000", "99", "section_247"), "0 bps/none")
        self.assertEqual(row(360, "300000", "96", "section_248"), "55 bps/term")

    def test_stated_annual_mip_mismatch_is_error(self) -> None:
        found = lines(check(stated={"annual_mip_bps": "50", "mip_duration": "11y"}), "annual-mip")
        self.assertEqual([f.severity for f in found], ["error"])
        self.assertIn("expected 55 bps/term", found[0].message)
        self.assertEqual(lines(check(stated={"annual_mip_bps": "55", "mip_duration": "term"}), "annual-mip"), [])
        self.assertEqual(len(lines(check(program="section_247", stated={"annual_mip_bps": "55", "mip_duration": "term"}), "annual-mip")), 1)


class BoundaryAndBand(unittest.TestCase):
    def test_rounding_boundary_warning(self) -> None:
        r = check(purchase_price="300000", property_value="300000", base_loan_amount="270010.80")
        self.assertEqual(str(r.summary.ltv), "90.0036")
        found = lines(r, "ltv")
        self.assertEqual([f.severity for f in found], ["warning"])
        self.assertIn("exact LTV 90.0036 gives 50 bps/term", found[0].message)
        self.assertIn("truncated to 90.00 gives 50 bps/11y", found[0].message)
        self.assertIn("no rounding rule", found[0].message)
        self.assertEqual(lines(check(), "ltv"), [])

    def test_threshold_band_info(self) -> None:
        r = check(purchase_price="829016", property_value="829016", base_loan_amount="800000", alt_threshold="832750")
        self.assertEqual(short(r.summary.row), "75 bps/term")
        found = lines(r, "threshold-band")
        self.assertEqual([f.severity for f in found], ["info"])
        self.assertIn("gives 55 bps/term", found[0].message)
        self.assertIn("national conforming loan limit", found[0].message)
        self.assertIn("$726,200", found[0].message)
        self.assertIn("takes no side", found[0].message)
        self.assertEqual(run({"loans": [make(purchase_price="829016", property_value="829016", base_loan_amount="800000", alt_threshold="832750")]})[0], 0)

    def test_threshold_band_absent_outside_band(self) -> None:
        big = {"purchase_price": "929016", "property_value": "929016", "base_loan_amount": "900000"}
        self.assertEqual(lines(check(alt_threshold="832750", **big), "threshold-band"), [])
        self.assertEqual(lines(check(alt_threshold="726200", **big), "threshold-band"), [])
        self.assertEqual(lines(check(alt_threshold="832750"), "threshold-band"), [])
        reverse = check(threshold="832750", alt_threshold="726200", purchase_price="829016", property_value="829016", base_loan_amount="800000")
        self.assertEqual(len(lines(reverse, "threshold-band")), 1)


class CommandLine(unittest.TestCase):
    def test_valid_sample_exits_0(self) -> None:
        code, out, err = run(sample("valid.json"))
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, loans: 6, errors: 0, warnings: 0" + NL))
        self.assertEqual(len([x for x in out.split(NL) if " summary: " in x]), 6)

    def test_fail_sample_exits_1(self) -> None:
        code, out, err = run(sample("fail.json"))
        self.assertEqual((code, err), (1, ""))
        got = sorted(set(x.split(" ")[1] + " " + x.split(" ")[2].rstrip(":") for x in out.split(NL) if x.startswith("t.json:") and " summary: " not in x))
        self.assertEqual(got, ["annual-mip error", "ltv error", "ufmip error"])
        self.assertTrue(out.endswith("files: 1, loans: 5, errors: 5, warnings: 0" + NL))

    def test_json_output(self) -> None:
        code, out, err = run(sample("fail.json"), "--json")
        doc = json.loads(out)
        self.assertEqual((code, len(doc["findings"]), len(doc["loans"])), (1, 5, 5))
        self.assertEqual(doc["loans"][0]["total_loan_amount"], "294566")
        self.assertEqual(doc["summary"], "files: 1, loans: 5, errors: 5, warnings: 0")

    def test_invalid_json_exits_2(self) -> None:
        code, out, err = run(b"{not json")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: the file is not valid UTF-8 JSON" + NL)

    def test_missing_threshold_exits_2(self) -> None:
        doc = make()
        del doc["threshold"]
        code, out, err = run({"loans": [doc]})
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: t.json: loan T-1: missing required key threshold" + NL)

    def test_unknown_program_exits_2(self) -> None:
        code, out, err = run({"loans": [make(program="va")]})
        self.assertEqual((code, out), (2, ""))
        self.assertIn("unknown program va", err)

    def test_term_361_exits_2(self) -> None:
        for term in (361, 0, "360", True):
            self.assertEqual(run({"loans": [make(term_months=term)]})[0], 2)

    def test_bad_amounts_exit_2(self) -> None:
        for bad in ("-5", "12.5.1", "abc", 100.5, "1e3", ""):
            self.assertEqual(run({"loans": [make(base_loan_amount=bad)]})[0], 2, bad)
        self.assertEqual(run({"loans": [make(inducements="400000")]})[0], 2)

    def test_usage_errors_exit_2(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main([], out, err), 2)
        self.assertEqual(err.getvalue(), "error: expected [--json] FILE..." + NL)
        self.assertEqual(main(["--nope", "x.json"], out, err), 2)
        self.assertEqual(main(["--json", "--json", "x.json"], out, err), 2)
        self.assertEqual(out.getvalue(), "")


if __name__ == "__main__":
    unittest.main()
