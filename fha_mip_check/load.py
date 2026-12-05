import json
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .model import DIGITS, DURATIONS, MAX_FILE_BYTES, MAX_LOANS, PROGRAMS, TRANSACTIONS, InputError, Loan, Stated

LOAN_KEYS = (
    "id", "program", "transaction", "term_months", "purchase_price", "inducements", "property_value",
    "after_improved_value", "acquired_within_12_months", "acquired_by_gift_or_inheritance", "improvements",
    "base_loan_amount", "ufmip_financed", "threshold", "alt_threshold", "stated",
)
STATED_KEYS = ("ltv", "ufmip", "total_loan_amount", "annual_mip_bps", "mip_duration")


def amount(value: Any, label: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise InputError("%s must be a string of dollars such as 289500.00" % label)
    text = str(value)
    whole, dot, frac = text.partition(".")
    digits = whole + frac
    if not whole or (dot and not frac) or not digits or any(c not in DIGITS for c in digits):
        raise InputError("%s is not a non-negative amount" % label)
    if len(whole) > 12 or len(frac) > 4:
        raise InputError("%s has more than 12 whole digits or 4 decimals" % label)
    return Decimal(text)


def need(raw: Dict[str, Any], key: str, why: str = "") -> Any:
    if key not in raw:
        raise InputError("missing required key %s%s" % (key, " (" + why + ")" if why else ""))
    return raw[key]


def flag(raw: Dict[str, Any], key: str, required: bool) -> bool:
    if key not in raw:
        if required:
            raise InputError("missing required key %s" % key)
        return False
    if not isinstance(raw[key], bool):
        raise InputError("%s must be true or false" % key)
    return bool(raw[key])


def optional_amount(raw: Dict[str, Any], key: str) -> Optional[Decimal]:
    return amount(raw[key], key) if key in raw else None


def read_stated(raw: Any) -> Stated:
    if raw is None:
        return Stated(None, None, None, None, None)
    if not isinstance(raw, dict):
        raise InputError("stated must be an object")
    for key in raw:
        if key not in STATED_KEYS:
            raise InputError("unknown key stated.%s" % key)
    duration = raw.get("mip_duration")
    if duration is not None and duration not in DURATIONS:
        raise InputError("stated.mip_duration must be one of %s" % ", ".join(DURATIONS))
    return Stated(
        amount(raw["ltv"], "stated.ltv") if "ltv" in raw else None,
        amount(raw["ufmip"], "stated.ufmip") if "ufmip" in raw else None,
        amount(raw["total_loan_amount"], "stated.total_loan_amount") if "total_loan_amount" in raw else None,
        amount(raw["annual_mip_bps"], "stated.annual_mip_bps") if "annual_mip_bps" in raw else None,
        duration,
    )


def read_loan(raw: Any) -> Loan:
    if not isinstance(raw, dict):
        raise InputError("each loan must be an object")
    for key in raw:
        if key not in LOAN_KEYS:
            raise InputError("unknown key %s" % key)
    loan_id = need(raw, "id")
    if not isinstance(loan_id, str) or not loan_id or " " in loan_id:
        raise InputError("id must be a non-empty string without spaces")
    where = "loan " + loan_id
    try:
        program = need(raw, "program")
        if program not in PROGRAMS:
            raise InputError("unknown program %s (use %s)" % (program, ", ".join(PROGRAMS)))
        transaction = need(raw, "transaction")
        if transaction not in TRANSACTIONS:
            raise InputError("transaction must be purchase or refinance")
        term = need(raw, "term_months")
        if isinstance(term, bool) or not isinstance(term, int) or term < 1 or term > 360:
            raise InputError("term_months must be a whole number from 1 to 360")
        base = amount(need(raw, "base_loan_amount"), "base_loan_amount")
        if base <= 0:
            raise InputError("base_loan_amount must be greater than zero")
        financed = flag(raw, "ufmip_financed", True)
        threshold = amount(need(raw, "threshold"), "threshold")
        alt = optional_amount(raw, "alt_threshold")
        within = flag(raw, "acquired_within_12_months", False)
        gift = flag(raw, "acquired_by_gift_or_inheritance", False)
        price = optional_amount(raw, "purchase_price")
        value = optional_amount(raw, "property_value")
        aiv = optional_amount(raw, "after_improved_value")
        inducements = optional_amount(raw, "inducements") or Decimal(0)
        improvements = optional_amount(raw, "improvements") or Decimal(0)
        if program == "203k":
            need(raw, "after_improved_value", "203k")
            if aiv is None or aiv <= 0:
                raise InputError("after_improved_value must be greater than zero")
        else:
            need(raw, "property_value")
            if value is None or value <= 0:
                raise InputError("property_value must be greater than zero")
            if transaction == "purchase":
                need(raw, "purchase_price", "purchase")
            elif within and not gift:
                need(raw, "purchase_price", "refinance acquired within 12 months")
        stated = read_stated(raw.get("stated"))
    except InputError as problem:
        raise InputError("%s: %s" % (where, problem))
    return Loan(loan_id, program, transaction, term, price, inducements, value, aiv, within, gift, improvements, base, financed, threshold, alt, stated)


def parse_loans(data: bytes) -> List[Loan]:
    if len(data) > MAX_FILE_BYTES:
        raise InputError("the file is over %d bytes" % MAX_FILE_BYTES)
    try:
        doc = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise InputError("the file is not valid UTF-8 JSON")
    if not isinstance(doc, dict) or not isinstance(doc.get("loans"), list):
        raise InputError("expected a JSON object with a loans list")
    raw_loans = doc["loans"]
    if not 1 <= len(raw_loans) <= MAX_LOANS:
        raise InputError("loans must hold 1 to %d loans" % MAX_LOANS)
    loans = [read_loan(item) for item in raw_loans]
    seen: Dict[str, bool] = {}
    for loan in loans:
        if loan.id in seen:
            raise InputError("duplicate loan id %s" % loan.id)
        seen[loan.id] = True
    return loans
