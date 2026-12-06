# fha-mip-check

Check made-up FHA loans against the published upfront and annual mortgage-insurance chart.

[![Checks](https://github.com/bde-labs/fha-mip-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/fha-mip-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a loan file on your machine.
uvx --from git+https://github.com/bde-labs/fha-mip-check fha-mip-check path/to/loans.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/fha-mip-check
fha-mip-check path/to/loans.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/fha-mip-check.git && cd fha-mip-check
python3 -B -m fha_mip_check samples/valid.json
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, `samples/valid.json` exits 0. One `info` line and one summary line per loan, then the totals:

```
samples/valid.json:LN-1002 threshold-band info: base 800000.00 is between thresholds 726200.00 and 832750.00: threshold 726200.00 gives 40 bps/11y (term <= 180 months, base > threshold, 78.00 < LTV <= 90.00); threshold 832750.00 gives 15 bps/11y (term <= 180 months, base <= threshold, LTV <= 90.00); ML 2023-05 ties the threshold to the national conforming loan limit while Handbook 4000.1 Update 18 Appendix 1.0 prints $726,200; this tool takes no side
samples/valid.json:LN-1001 summary: program=standard adjusted_value=300000.00 ltv=96.5000 ufmip=5066.25 financed=5066.00 cash_remainder=0.25 total=294566 row=[term > 180 months, base <= threshold, LTV > 95.00] bps=55 duration=term
samples/valid.json:LN-1002 summary: program=standard adjusted_value=1000000.00 ltv=80.0000 ufmip=14000.00 financed=14000.00 cash_remainder=0.00 total=814000 row=[term <= 180 months, base > threshold, 78.00 < LTV <= 90.00] bps=40 duration=11y
samples/valid.json:LN-1003 summary: program=203k adjusted_value=250000.00 ltv=80.0000 ufmip=3500.00 financed=3500.00 cash_remainder=0.00 total=203500 row=[term > 180 months, base <= threshold, LTV <= 90.00] bps=50 duration=11y
samples/valid.json:LN-1004 summary: program=streamline_pre_2009 adjusted_value=200000.00 ltv=75.0000 ufmip=15.00 financed=15.00 cash_remainder=0.00 total=150015 row=[streamline before June 2009, LTV <= 90.00] bps=55 duration=11y
samples/valid.json:LN-1005 summary: program=section_247 adjusted_value=220000.00 ltv=90.9091 ufmip=7600.00 financed=7600.00 cash_remainder=0.00 total=207600 row=[section 247, no annual MIP] bps=0 duration=none
samples/valid.json:LN-1006 summary: program=section_248 adjusted_value=250000.00 ltv=96.0000 ufmip=0.00 financed=0.00 cash_remainder=0.00 total=240000 row=[term > 180 months, base <= threshold, LTV > 95.00] bps=55 duration=term
files: 1, loans: 6, errors: 0, warnings: 0
```

`--json` prints the same result as one JSON object. Exit 1 if any finding is an `error`, 0 otherwise, and 2 for invalid JSON, a missing key, an unknown program, a bad amount, `term_months` outside 1-360, or a bad flag.

An offline checker for made-up FHA loans. It reads JSON loans and checks the two FHA mortgage insurance premiums on each one against HUD's published chart: the upfront premium (UFMIP, with the whole-dollar rule for a financed premium) and the annual premium with how long it lasts (11 years or the whole loan term). It also computes the loan-to-value ratio the FHA way, which leaves the financed UFMIP out of the loan amount. It only reads files and uses `decimal.Decimal` for every amount and ratio.

This is an engineering demo on made-up data. It is not legal or financial advice and not an FHA eligibility or pricing decision. It does not compute the monthly dollar premium. It does not decide FHA eligibility, loan limits, credit-score LTV caps or UFMIP refunds. The $726,200 threshold is the caller's input (`threshold`), not a built-in constant.

```
python3 -B -m fha_mip_check [--json] FILE...
bash check
```

Each file is JSON `{"loans": [...]}`. A loan has `id`, `program` (`standard`, `streamline_pre_2009`, `section_247`, `section_248`, `203k`), `transaction` (`purchase` or `refinance`), `term_months` (1-360), `base_loan_amount`, `ufmip_financed`, `threshold` (dollars as a string) and the value fields the program needs (`purchase_price`, `inducements`, `property_value`, `after_improved_value`, `acquired_within_12_months`, `acquired_by_gift_or_inheritance`, `improvements`). Optional `alt_threshold` and optional `stated` figures (`ltv`, `ufmip`, `total_loan_amount`, `annual_mip_bps`, `mip_duration`); a stated figure that is left out is computed and printed but not compared. Exit 1 if any `error`, 0 otherwise, 2 for invalid JSON, a missing key, an unknown program, a bad amount or `term_months` outside 1-360.

## What it checks

1. **ltv** (Handbook II.A.2 Adjusted Value; II.A.8 xiii): LTV = base loan amount / Adjusted Value, with the financed UFMIP never in the numerator. A stated LTV more than 0.005 points away is an `error`; if it matches (base + UFMIP) / value the message says it uses the conventional formula. A `warning` appears when the chart row differs between the exact LTV and the LTV truncated to two decimals, because the handbook states no rounding rule.
2. **ufmip** (II.A.2.e.i(A)): amount = base x rate, exact. A financed premium makes the total loan amount a whole dollar (floor of base + UFMIP); the part under $1 is printed as a cash remainder. When UFMIP is zero or smaller than the fractional dollar dropped from the base loan amount, `financed_part` is `0.00` and any unfinanced UFMIP goes to `cash_remainder`. A stated UFMIP or total that differs, or a total that is not a whole dollar, is an `error`.
3. **annual-mip** (II.A.2.e.ii, Appendix 1.0): the row comes from the term (180 months or less, or longer), the base against `threshold` (equal counts as at or below) and the exact LTV. A stated bps or duration that differs is an `error`. `section_247` expects `none`.
4. **threshold-band**: with `alt_threshold`, a base between the two thresholds gets an `info` with both rows. The message says that ML 2023-05 ties the threshold to the national conforming loan limit while Handbook 4000.1 Update 18 prints $726,200, and that the tool takes no side. It never sets the exit code.

## Tables and sources

- HUD Handbook 4000.1, Update 18 (8/12/2026): II.A.2, II.A.8 xiii and Appendix 1.0 (dated 03/20/2023). https://www.hud.gov/sites/default/files/Housing/documents/40001-hsgh-Update-18.pdf
- Mortgagee Letter 2023-05. https://www.hud.gov/sites/dfiles/OCHCO/documents/2023-05hsgml.pdf
- FHFA 2026 conforming loan limits ($832,750). https://www.fhfa.gov/news/news-release/fhfa-announces-conforming-loan-limit-values-for-2026
- Fannie Mae Selling Guide B2-1.2-01, for the contrast message only.

UFMIP is 1.75% for `standard` and `203k`, 0.01% for `streamline_pre_2009`, none for `section_248`, and by term for `section_247` (up to 18, 18 to 22, 22 to 25 and over 25 years: 2.400, 3.000, 3.600 and 3.800% financed; 2.344, 2.913, 3.475 and 3.661% not financed). Annual MIP: over 180 months, at or below the threshold, 50 bps/11y up to 90.00, 50/term up to 95.00, 55/term above; above the threshold, 70/11y, 70/term, 75/term. At 180 months or less, at or below the threshold, 15/11y up to 90.00 and 40/term above; above the threshold, 15/11y up to 78.00, 40/11y up to 90.00, 65/term above. `streamline_pre_2009` pays 55 bps, 11 years up to LTV 90.00 and the whole term above. `section_247` has no annual MIP.

## Limits

Only the tested cases are claimed. Out of scope: monthly MIP dollars and amortization, legacy cancellation for case numbers before June 3, 2013, UFMIP refund credits, loan limits by county, conventional PMI, QM and HOEPA tests, 203(k) draws, and any real borrower, lender or case number. Which threshold applies today is an open question the tool leaves to the caller. The 12-month Adjusted Value rule is modelled as the lesser of the property value and the purchase price plus improvements.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/fha-mip-check/issues) or start a [discussion](https://github.com/bde-labs/fha-mip-check/discussions). Run `bash check` from the repository root to verify all tests offline.
