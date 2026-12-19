# Does dividend growth beat high yield?

First working version of a data project comparing cumulative dividend
income over 10 years (2016-2025) between consistent dividend growers and
high-yield companies. Descriptive data comparison for learning and
portfolio purposes — **not investment advice**.

## Question

If you had invested $100 at the end of 2015, equal weight, no
reinvestment, before tax: how much dividend income would consistent
growers have paid you by 2025, versus companies that already yielded
4% or more in 2015?

## Data sources (free only)

- **SEC EDGAR** XBRL company-concept API — annual dividends per share
  (`CommonStockDividendsPerShareDeclared`, fallback `...CashPaid`) from
  10-K filings. Fair access respected: identifying User-Agent, about
  2 requests/second, responses cached on disk.
- **Yahoo Finance** chart API — year-end 2015 price (split-adjusted back
  to as-traded) and split history, used to express dividends per
  original 2015 share and to compute starting yield.

## Pipeline

`pipeline.py`: fetch (cached) -> SQLite `raw_dividends` -> SQL cleaning
into `clean_dividends` -> pandas company summary -> chart.

Outputs: `dividends_clean.csv`, `company_summary.csv`,
`cumulative_income_chart.png`.

Run: `pip install -r requirements.txt && python3 pipeline.py`

## Method

- Universe: 56 large US dividend payers hand-picked in the code; 34 had
  a usable 2015 base year and a mostly complete decade in EDGAR.
- Groups are defined from data, mutually exclusive:
  - Consistent growers: raised the dividend in at least 8 of 10 yearly
    transitions, no cuts, and yielded under 4% in 2015 (n=20).
  - High yield: 2015 yield at least 4% (n=8).
- Income is cumulative dividends per $100 invested at end-2015 prices,
  equal weight, no reinvestment, before tax and fees.

## First results (2016-2025)

![Cumulative dividend income](cumulative_income_chart.svg)

- Consistent growers paid on average **$43.5** per $100 invested
  (median $42.2); median dividend growth x2.06, median 2025
  yield-on-cost about 6.0%.
- High-yield companies paid on average **$63.3** per $100
  (median $54.6); median dividend growth x1.28, median 2025
  yield-on-cost about 6.1%.
- In this sample and window, high starting yield paid more cumulative
  cash, while growers nearly closed the annual-income gap by 2025.
  Price appreciation is not measured here and would change the picture.

## Limitations

- **Survivorship bias**: the universe is companies still listed and
  filing today; delisted or failed dividend payers (for example WBA,
  LEG) drop out, which flatters both groups, especially high yield.
- Hand-picked universe, small high-yield group (n=8), one outlier
  (NLY, 12.8% starting yield) lifts the high-yield mean; medians are
  reported alongside.
- EDGAR tagging is inconsistent: some companies (PG, XOM, CVX, CL...)
  lack a clean annual per-share series and were excluded.
- Spin-offs are not adjusted (for example AT&T/Warner Bros. Discovery),
  fiscal years differ by company, special dividends may be included,
  and taxes, fees, reinvestment and price return are excluded.

## Next steps

Point-in-time universe to reduce survivorship bias, total-return
comparison, reinvestment scenario, and a longer window.
