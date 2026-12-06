from decimal import ROUND_DOWN, ROUND_FLOOR, Context, Decimal
from typing import List, Optional

from .model import Finding, InputError, Loan, Result, Row, Summary, Ufmip

CTX = Context(prec=60)
HUNDRED = Decimal(100)
LTV_TOLERANCE = Decimal("0.005")
CENT_TOLERANCE = Decimal("0.005")
ONE_DOLLAR = Decimal(1)
BASIS = Decimal("0.01")
# Section 247 UFMIP percent by term band (up to 18, 22, 25 and over 25 years): financed, not financed.
S247_FINANCED = ("2.400", "3.000", "3.600", "3.800")
S247_CASH = ("2.344", "2.913", "3.475", "3.661")
S247_LIMITS_MONTHS = (216, 264, 300)
NOTE_THRESHOLD = (
    "ML 2023-05 ties the threshold to the national conforming loan limit while Handbook 4000.1 Update 18 "
    "Appendix 1.0 prints $726,200; this tool takes no side"
)


def money(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0")
        whole, frac = text.split(".")
        return whole + "." + frac.ljust(2, "0")
    return text + ".00"


def whole(value: Decimal) -> str:
    return format(value.to_integral_value(rounding=ROUND_FLOOR), "f")


def percent(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.0001")), "f")


def adjusted_value(loan: Loan) -> Decimal:
    if loan.program == "203k":
        return loan.after_improved_value or Decimal(0)
    value = loan.property_value or Decimal(0)
    if loan.transaction == "purchase":
        return min((loan.purchase_price or Decimal(0)) - loan.inducements, value)
    if loan.acquired_within_12_months and not loan.acquired_by_gift_or_inheritance:
        return min((loan.purchase_price or Decimal(0)) + loan.improvements, value)
    return value


def ufmip_rate(loan: Loan) -> Decimal:
    if loan.program == "streamline_pre_2009":
        return Decimal("0.01")
    if loan.program == "section_248":
        return Decimal(0)
    if loan.program == "section_247":
        table = S247_FINANCED if loan.financed else S247_CASH
        for index, limit in enumerate(S247_LIMITS_MONTHS):
            if loan.term_months <= limit:
                return Decimal(table[index])
        return Decimal(table[3])
    return Decimal("1.75")


def ufmip_for(loan: Loan) -> Ufmip:
    rate = ufmip_rate(loan)
    amount = loan.base * rate / HUNDRED
    if loan.financed:
        total = (loan.base + amount).to_integral_value(rounding=ROUND_FLOOR)
        if amount == 0 or total < loan.base:
            return Ufmip(rate, amount, total, Decimal(0), amount)
        financed_part = total - loan.base
        return Ufmip(rate, amount, total, financed_part, amount - financed_part)
    total = loan.base.to_integral_value(rounding=ROUND_FLOOR)
    return Ufmip(rate, amount, total, Decimal(0), Decimal(0))


def ltv_of(base: Decimal, value: Decimal) -> Decimal:
    return CTX.divide(base * HUNDRED, value)


def annual_row(program: str, term_months: int, base: Decimal, threshold: Decimal, ltv: Decimal) -> Row:
    if program == "streamline_pre_2009":
        if ltv <= 90:
            return Row("streamline before June 2009, LTV <= 90.00", Decimal(55), "11y")
        return Row("streamline before June 2009, LTV > 90.00", Decimal(55), "term")
    if program == "section_247":
        return Row("section 247, no annual MIP", Decimal(0), "none")
    high = base > threshold
    side = "base > threshold" if high else "base <= threshold"
    if term_months > 180:
        head = "term > 180 months, " + side
        if ltv <= 90:
            return Row(head + ", LTV <= 90.00", Decimal(70 if high else 50), "11y")
        if ltv <= 95:
            return Row(head + ", 90.00 < LTV <= 95.00", Decimal(70 if high else 50), "term")
        return Row(head + ", LTV > 95.00", Decimal(75 if high else 55), "term")
    head = "term <= 180 months, " + side
    if not high:
        if ltv <= 90:
            return Row(head + ", LTV <= 90.00", Decimal(15), "11y")
        return Row(head + ", LTV > 90.00", Decimal(40), "term")
    if ltv <= 78:
        return Row(head + ", LTV <= 78.00", Decimal(15), "11y")
    if ltv <= 90:
        return Row(head + ", 78.00 < LTV <= 90.00", Decimal(40), "11y")
    return Row(head + ", LTV > 90.00", Decimal(65), "term")


def row_text(row: Row) -> str:
    return "%s bps/%s (%s)" % (format(row.bps, "f"), row.duration, row.label)


def short(row: Row) -> str:
    return "%s bps/%s" % (format(row.bps, "f"), row.duration)


def add(found: List[Finding], file: str, loan: Loan, check: str, severity: str, message: str) -> None:
    found.append(Finding(file, loan.id, check, severity, message))


def check_ltv(found: List[Finding], file: str, loan: Loan, value: Decimal, ltv: Decimal, ufmip: Ufmip, row: Row) -> None:
    stated = loan.stated.ltv
    if stated is not None and abs(stated - ltv) > LTV_TOLERANCE:
        text = "stated LTV %s differs from expected %s (base %s / Adjusted Value %s)" % (format(stated, "f"), percent(ltv), money(loan.base), money(value))
        conventional = ltv_of(loan.base + ufmip.amount, value)
        if abs(stated - conventional) <= LTV_TOLERANCE:
            text += "; includes financed UFMIP (conventional formula), but FHA leaves the financed UFMIP out of the numerator"
        add(found, file, loan, "ltv", "error", text)
    truncated = ltv.quantize(BASIS, rounding=ROUND_DOWN)
    other = annual_row(loan.program, loan.term_months, loan.base, loan.threshold, truncated)
    if (other.bps, other.duration) != (row.bps, row.duration):
        add(
            found, file, loan, "ltv", "warning",
            "the chart row depends on rounding: exact LTV %s gives %s; LTV truncated to %s gives %s; the handbook states no rounding rule"
            % (percent(ltv), short(row), format(truncated, "f"), short(other)),
        )


def check_ufmip(found: List[Finding], file: str, loan: Loan, ufmip: Ufmip) -> None:
    stated, total = loan.stated.ufmip, loan.stated.total
    if stated is not None and abs(stated - ufmip.amount) > CENT_TOLERANCE:
        add(found, file, loan, "ufmip", "error", "stated UFMIP %s differs from expected %s (base %s x %s%%)" % (money(stated), money(ufmip.amount), money(loan.base), format(ufmip.rate, "f")))
    if total is not None:
        if total != total.to_integral_value():
            add(found, file, loan, "ufmip", "error", "stated total loan amount %s is not a whole dollar (HUD drops any amount under $1)" % money(total))
        elif total != ufmip.total:
            how = "floor(base + UFMIP)" if loan.financed else "floor(base)"
            add(found, file, loan, "ufmip", "error", "stated total loan amount %s differs from expected %s (%s)" % (whole(total), whole(ufmip.total), how))


def check_annual(found: List[Finding], file: str, loan: Loan, row: Row) -> None:
    bps, duration = loan.stated.bps, loan.stated.duration
    if (bps is not None and bps != row.bps) or (duration is not None and duration != row.duration):
        have = "%s bps/%s" % (format(bps, "f") if bps is not None else "?", duration or "?")
        add(found, file, loan, "annual-mip", "error", "stated annual MIP %s differs from expected %s" % (have, row_text(row)))


def check_band(found: List[Finding], file: str, loan: Loan, ltv: Decimal, row: Row) -> None:
    alt = loan.alt_threshold
    if alt is None or loan.program in ("streamline_pre_2009", "section_247"):
        return
    low, high = min(loan.threshold, alt), max(loan.threshold, alt)
    if low < loan.base <= high:
        other = annual_row(loan.program, loan.term_months, loan.base, alt, ltv)
        add(
            found, file, loan, "threshold-band", "info",
            "base %s is between thresholds %s and %s: threshold %s gives %s; threshold %s gives %s; %s"
            % (money(loan.base), money(low), money(high), money(loan.threshold), row_text(row), money(alt), row_text(other), NOTE_THRESHOLD),
        )


def check_loan(file: str, loan: Loan) -> Result:
    found: List[Finding] = []
    value = adjusted_value(loan)
    if value <= 0:
        raise InputError("loan %s: the Adjusted Value is not greater than zero" % loan.id)
    ltv = ltv_of(loan.base, value)
    ufmip = ufmip_for(loan)
    row = annual_row(loan.program, loan.term_months, loan.base, loan.threshold, ltv)
    check_ltv(found, file, loan, value, ltv, ufmip, row)
    check_ufmip(found, file, loan, ufmip)
    check_annual(found, file, loan, row)
    check_band(found, file, loan, ltv, row)
    return Result(found, Summary(file, loan.id, loan.program, value, ltv, ufmip, row))
