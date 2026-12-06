# installment-sale-check

Check made-up Form 6252 installment-sale worksheets for line math, gross profit, and deferred-tax interest.

[![Checks](https://github.com/bde-labs/installment-sale-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/installment-sale-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/installment-sale-check installment-sale-check path/to/input

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/installment-sale-check
installment-sale-check path/to/input

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/installment-sale-check.git && cd installment-sale-check
python3 -B -m installment_sale_check samples/clean_b.json
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, the bundled sample prints:

```
samples/clean_b.json lines info: line 7 300000.00, line 10 240000.00, line 13 274000.00, line 14 126000.00, line 16 126000.00, line 17 0.00, line 18 300000.00
samples/clean_b.json ratio-and-income info: gross profit percentage 0.420000 (exact)
samples/clean_b.json ratio-and-income info: 2026: payments 60000.00 at 0.420000, income 25200.00
samples/clean_b.json ratio-and-income info: 2027: payments 120000.00 at 0.420000, income 50400.00
samples/clean_b.json ratio-and-income info: 2028: payments 120000.00 at 0.420000, income 50400.00
samples/clean_b.json recapture info: recapture 10000.00 is ordinary income in 2026 regardless of payments (Form 4797); it is not part of line 24
files: 1, errors: 0, warnings: 0
```

An offline engineering checker and teaching aid for **made-up** Form 6252 installment sale worksheets. It is not tax advice. It redoes the Form 6252 (2026) line math, the gross profit percentage and the income of each year, the year-of-sale recapture rule, the Pub. 537 Worksheet B price reduction and the section 453A interest on deferred tax, and flags a stated number that does not match. The rules are restated as arithmetic from public IRS forms, publications and the US Code; no rate table is shipped. Python 3 standard library only, no network, no files written. Money uses exact fractions, never floats.

## Use

    python3 -B -m installment_sale_check WORKSHEET [WORKSHEET ...]
    bash check

Each file holds one worksheet (see `samples/clean_b.json`). Money is a decimal string; a float literal, a JSON number where a string is required and any unknown key exit 2. Output is one line per finding, `<file> <check-id> <severity>: <message>`, then `files: N, errors: X, warnings: W`. Exit 0 with no `error`, 1 with at least one `error`, 2 for bad input or usage. A stated value is compared at the number of decimals it is written with, so `109620` is compared with the interest rounded to dollars.

## Checks

- `lines`: line 7 = 5 - 6; line 10 = 8 - 9; line 13 = 10 + 11 + 12; line 14 = 5 - 13; line 16 = 14 - 15; line 17 = 6 - 13 but not below 0; line 18 = 7 + 17. Line 14 of zero or less is an `error` (not an installment sale) and ends the check.
- `ratio-and-income`: line 19 = line 16 / line 18 at `gpp_places` (4 or more) or exact. Line 20 is line 17 in the year of sale only, so debt over basis is both in the contract price and a year-one payment. Each year's income is (line 20 + principal) times line 19, never below 0. When the payments cover the contract price and a rounded ratio leaves a residue, a `warn` shows it; the form does not say how to true up the last year.
- `recapture`: the line 12 recapture is ordinary income in the year of sale whatever the payments. A stated line 24 or year income that adds it again, and a line 25 that holds it, are `error`.
- `price-reduction` (Pub. 537 Worksheet B): new ratio = (new price - basis - expenses - recapture - exclusion - income reported before) / remaining installments, where remaining = new price - assumed debt - payments before the reduction year. It applies to payments from the reduction year on.
- `section-453a`: applies only when the selling price is over 150000 and the obligations from the sale year still outstanding at its year end (plus `other_obligations_same_year`) are over 5000000; equal is no charge. Applicable percentage = (outstanding - 5000000) / outstanding, fixed in the sale year. Each year: unrecognized gain = outstanding face (line 7 less principal paid) times the ratio; deferred tax = that times the share-weighted `max_rate` of the slices; interest = deferred tax times the percentage times the underpayment rate (one string for every year, or an object keyed by year). `exempt` farm or personal_use gives no charge. All rates are inputs. An individual whose slices mix 20 and 25 percent gets an `info`: Pub. 537 does not work the rate for unrecaptured section 1250 gain.

## Open facts and the choices made here

Interest is shown to the cent and rounded only to compare with a stated value. A payment in the reduction year uses the new ratio. Payments after the contract price is covered are an `error`. Unstated interest, contingent payments, related-party sales, the pledge rule, like-kind exchanges, home exclusion amounts, depreciation schedules and state tax are out of scope.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/installment-sale-check/issues) or start a [discussion](https://github.com/bde-labs/installment-sale-check/discussions). Run `bash check` from the repository root to verify all tests offline.
