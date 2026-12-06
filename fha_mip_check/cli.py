import json
import sys
from typing import Callable, Dict, List, NamedTuple, Optional, TextIO

from .load import parse_loans
from .model import MAX_FILE_BYTES, Finding, InputError, Summary
from .rules import check_loan, money, percent, whole

USAGE = "expected [--json] FILE..."
Reader = Callable[[str], bytes]
NL = chr(10)


class Options(NamedTuple):
    as_json: bool
    files: List[str]


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")


def parse_args(argv: List[str]) -> Options:
    as_json = False
    files: List[str] = []
    for arg in argv:
        if arg == "--json" and not as_json:
            as_json = True
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
    if not files:
        raise InputError(USAGE)
    return Options(as_json, files)


def finding_line(f: Finding) -> str:
    return "%s:%s %s %s: %s" % (f.file, f.loan, f.check, f.severity, f.message)


def summary_fields(s: Summary) -> Dict[str, str]:
    return {
        "program": s.program,
        "adjusted_value": money(s.adjusted_value),
        "ltv": percent(s.ltv),
        "ufmip": money(s.ufmip.amount),
        "financed_part": money(s.ufmip.financed_part),
        "cash_remainder": money(s.ufmip.cash_remainder),
        "total_loan_amount": whole(s.ufmip.total),
        "chart_row": s.row.label,
        "annual_mip_bps": format(s.row.bps, "f"),
        "mip_duration": s.row.duration,
    }


def summary_line(s: Summary) -> str:
    f = summary_fields(s)
    return "%s:%s summary: program=%s adjusted_value=%s ltv=%s ufmip=%s financed=%s cash_remainder=%s total=%s row=[%s] bps=%s duration=%s" % (
        s.file, s.loan, f["program"], f["adjusted_value"], f["ltv"], f["ufmip"], f["financed_part"], f["cash_remainder"],
        f["total_loan_amount"], f["chart_row"], f["annual_mip_bps"], f["mip_duration"],
    )


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    found: List[Finding] = []
    summaries: List[Summary] = []
    try:
        options = parse_args(argv)
        for path in options.files:
            current = path
            for loan in parse_loans(reader(path)):
                result = check_loan(path, loan)
                found.extend(result.findings)
                summaries.append(result.summary)
    except InputError as problem:
        err.write("error: %s%s%s" % (current + ": " if current else "", problem, NL))
        return 2
    errors = sum(1 for f in found if f.severity == "error")
    warnings = sum(1 for f in found if f.severity == "warning")
    line = "files: %d, loans: %d, errors: %d, warnings: %d" % (len(options.files), len(summaries), errors, warnings)
    if options.as_json:
        rows = [{"file": f.file, "loan": f.loan, "check": f.check, "severity": f.severity, "message": f.message} for f in found]
        loans = [dict(summary_fields(s), file=s.file, id=s.loan) for s in summaries]
        out.write(json.dumps({"summary": line, "findings": rows, "loans": loans}, indent=2) + NL)
    else:
        out.write("".join(finding_line(f) + NL for f in found) + "".join(summary_line(s) + NL for s in summaries) + line + NL)
    return 1 if errors else 0

def main_cli() -> int:
    return main(sys.argv[1:])
