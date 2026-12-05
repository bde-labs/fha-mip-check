from decimal import Decimal
from typing import List, NamedTuple, Optional

MAX_FILE_BYTES = 200000
MAX_LOANS = 200
PROGRAMS = ("standard", "streamline_pre_2009", "section_247", "section_248", "203k")
TRANSACTIONS = ("purchase", "refinance")
DURATIONS = ("11y", "term", "none")
DIGITS = "0123456789"


class InputError(Exception):
    pass


class Stated(NamedTuple):
    ltv: Optional[Decimal]
    ufmip: Optional[Decimal]
    total: Optional[Decimal]
    bps: Optional[Decimal]
    duration: Optional[str]


class Loan(NamedTuple):
    id: str
    program: str
    transaction: str
    term_months: int
    purchase_price: Optional[Decimal]
    inducements: Decimal
    property_value: Optional[Decimal]
    after_improved_value: Optional[Decimal]
    acquired_within_12_months: bool
    acquired_by_gift_or_inheritance: bool
    improvements: Decimal
    base: Decimal
    financed: bool
    threshold: Decimal
    alt_threshold: Optional[Decimal]
    stated: Stated


class Finding(NamedTuple):
    file: str
    loan: str
    check: str
    severity: str
    message: str


class Row(NamedTuple):
    label: str
    bps: Decimal
    duration: str


class Ufmip(NamedTuple):
    rate: Decimal
    amount: Decimal
    total: Decimal
    financed_part: Decimal
    cash_remainder: Decimal


class Summary(NamedTuple):
    file: str
    loan: str
    program: str
    adjusted_value: Decimal
    ltv: Decimal
    ufmip: Ufmip
    row: Row


class Result(NamedTuple):
    findings: List[Finding]
    summary: Summary
