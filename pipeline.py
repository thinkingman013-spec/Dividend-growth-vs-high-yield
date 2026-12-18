"""
Dividend growth vs high yield — first working version.

Data sources (free only):
- SEC EDGAR XBRL company-concept API: annual dividends per share declared
  (us-gaap:CommonStockDividendsPerShareDeclared, fallback CashPaid).
  Fair-access respected: identifying User-Agent, ~2 requests/second max,
  responses cached on disk so re-runs do not re-hit EDGAR.
- Yahoo Finance chart API (free) for the 2015 year-end price, used only to
  compute starting yield and income per dollar invested.

Pipeline: fetch -> SQLite (raw + clean tables, SQL cleaning) -> pandas
analysis -> chart. Descriptive data comparison for learning/portfolio,
not investment advice.
"""
import json, sqlite3, time
from datetime import date
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cache"
CACHE.mkdir(exist_ok=True)
HEADERS = {"User-Agent": "DGIjourney Research contact@dgijourney.com",
           "Accept-Encoding": "gzip, deflate"}
TICKERS = ["KO","PEP","PG","JNJ","MCD","WMT","HD","LOW","COST","MSFT","AAPL",
           "TXN","ADP","CL","KMB","GIS","SYY","ABT","MMM","EMR","T","VZ","MO",
           "PM","XOM","CVX","PFE","IBM","KHC","F","DOW","BEN","O","VICI",
           "AGNC","NLY","EPR","WBA","LEG","INTC","CAT","UNH","JPM","CSCO",
           "QCOM","AMGN","HON","UPS","LMT","NEE","DUK","SO","AFL","TRV",
           "SHW","APD","ECL","BAC","GD","RTX"]
CONCEPTS = ["CommonStockDividendsPerShareDeclared",
            "CommonStockDividendsPerShareCashPaid"]
START_YEAR, END_YEAR = 2015, 2025
SPLITS = {}  # base year 2015, income window 2016-2025


def get_json(url, cache_name, host=None):
    f = CACHE / cache_name
    if f.exists():
        return json.loads(f.read_text())
    h = dict(HEADERS)
    r = requests.get(url, headers=h, timeout=30)
    time.sleep(0.5)  # stay well under EDGAR fair-access limits
    if r.status_code == 404:
        return None
    r.raise_for_status()
    f.write_text(r.text)
    return r.json()


def cik_map():
    data = get_json("https://www.sec.gov/files/company_tickers.json",
                    "company_tickers.json", host="www.sec.gov")
    return {v["ticker"]: (str(v["cik_str"]).zfill(10), v["title"])
            for v in data.values()}


def annual_dividends(cik):
    """Return {year: dps} from 10-K annual entries, latest filing wins."""
    for concept in CONCEPTS:
        url = (f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}"
               f"/us-gaap/{concept}.json")
        data = get_json(url, f"{cik}_{concept}.json")
        if not data:
            continue
        rows = []
        for unit, entries in data.get("units", {}).items():
            if "USD" not in unit:
                continue
            for e in entries:
                if e.get("form") not in ("10-K", "10-K/A"):
                    continue
                if "start" not in e or "end" not in e:
                    continue
                days = (date.fromisoformat(e["end"]) -
                        date.fromisoformat(e["start"])).days
                if 300 <= days <= 400:  # annual period
                    rows.append((int(e["end"][:4]), e["val"], e["filed"]))
        if rows:
            best = {}
            for year, val, filed in sorted(rows, key=lambda x: x[2]):
                best[year] = val
            return best, concept
    return {}, None


def price_2015(ticker):
    """Year-end 2015 unadjusted close from Yahoo Finance chart API (free).
    Yahoo close is split-adjusted, so multiply back splits after 2015 to
    match as-reported historical dividends per share from EDGAR."""
    f = CACHE / f"yahoo_{ticker.lower()}.json"
    if not f.exists():
        url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
               "?period1=1448928000&period2=1798761600&interval=1mo"
               "&events=split")
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        time.sleep(0.3)
        if r.status_code != 200:
            return None
        f.write_text(r.text)
    try:
        res = json.loads(f.read_text())["chart"]["result"][0]
        ts, closes = res["timestamp"], res["indicators"]["quote"][0]["close"]
        price = None
        for t, c in zip(ts, closes):
            if t <= 1451606400 and c:  # last monthly close of 2015
                price = c
        factor = 1.0
        SPLITS[ticker] = []
        for ev in res.get("events", {}).get("splits", {}).values():
            if ev["date"] > 1451606400:
                f = ev["numerator"] / ev["denominator"]
                factor *= f
                SPLITS[ticker].append((ev["date"], f))
        return price * factor if price else None
    except Exception:
        return None


def main():
    ciks = cik_map()
    raw = []
    for t in TICKERS:
        if t not in ciks:
            print(f"{t}: no CIK, skipped"); continue
        cik, name = ciks[t]
        dps, concept = annual_dividends(cik)
        price = price_2015(t)
        print(f"{t}: years={sorted(dps)} concept={concept} price2015={price}")
        for year, val in dps.items():
            adj = val
            for split_ts, f in SPLITS.get(t, []):
                if split_ts <= 1451606400 + (year - 2015) * 31557600:
                    adj *= f  # per original (2015) share
            raw.append(dict(ticker=t, company=name, year=year, dps=adj,
                            concept=concept, price_2015=price))

    db = sqlite3.connect(BASE / "dividends.db")
    pd.DataFrame(raw).to_sql("raw_dividends", db, if_exists="replace",
                             index=False)
    # SQL cleaning: window, positive values, one row per ticker-year
    clean = pd.read_sql(f"""
        SELECT ticker, company, year, MAX(dps) AS dps, MAX(price_2015) AS price_2015
        FROM raw_dividends
        WHERE year BETWEEN {START_YEAR} AND {END_YEAR} AND dps > 0
        GROUP BY ticker, company, year
        ORDER BY ticker, year""", db)
    clean.to_sql("clean_dividends", db, if_exists="replace", index=False)
    clean.to_csv(BASE / "dividends_clean.csv", index=False)
    db.close()

    # pandas analysis: one row per company
    rows = []
    for t, g in clean.groupby("ticker"):
        g = g.set_index("year")["dps"]
        if START_YEAR not in g or g[START_YEAR] <= 0:
            continue
        window = g.reindex(range(START_YEAR, END_YEAR + 1))
        if window.isna().sum() > 2:  # need a mostly complete decade
            continue
        price = clean[clean.ticker == t]["price_2015"].iloc[0]
        if not price or pd.isna(price):
            continue
        changes = window.diff().dropna()
        rows.append(dict(
            ticker=t, company=clean[clean.ticker == t]["company"].iloc[0],
            dps_2015=g[START_YEAR], price_2015=price,
            yield_2015=g[START_YEAR] / price,
            cum_income_per_share=window.loc[START_YEAR + 1:].sum(),
            income_per_dollar=window.loc[START_YEAR + 1:].sum() / price,
            increases=int((changes > 0).sum()),
            cuts=int((changes < 0).sum()),
            dps_2025=window.get(END_YEAR),
            growth_x=(window.get(END_YEAR) / g[START_YEAR]
                      if pd.notna(window.get(END_YEAR)) else None)))
    co = pd.DataFrame(rows)
    # Data-driven groups (defined before looking at outcomes):
    # consistent growers = raised dividend in >=8 of 10 transitions, no cuts
    # high yield = 2015 yield >= 4%
    co["grower"] = (co.increases >= 8) & (co.cuts == 0)
    co["high_yield"] = co.yield_2015 >= 0.04
    co.to_csv(BASE / "company_summary.csv", index=False)
    print(co.sort_values("yield_2015", ascending=False).to_string())

    groups = {
        "Consistent growers, yield <4% in 2015\n(raised >=8 yrs, no cuts)":
            co[co.grower & ~co.high_yield],
        "High yield in 2015\n(yield >= 4%)": co[co.high_yield],
    }
    # cumulative income path per $100 invested at end-2015, equal weight
    fig, ax = plt.subplots(figsize=(10, 6))
    for label, members in groups.items():
        paths = []
        for t in members.ticker:
            g = clean[clean.ticker == t].set_index("year")["dps"]
            price = members[members.ticker == t]["price_2015"].iloc[0]
            yearly = g.reindex(range(START_YEAR + 1, END_YEAR + 1)).fillna(0)
            paths.append(yearly.cumsum() / price * 100)
        if paths:
            avg = pd.concat(paths, axis=1).mean(axis=1)
            ax.plot(avg.index, avg.values, marker="o", linewidth=2.5,
                    label=f"{label}  (n={len(members)})")
            ax.annotate(f"${avg.iloc[-1]:.0f}", (avg.index[-1], avg.iloc[-1]),
                        textcoords="offset points", xytext=(8, 0), fontsize=11)
    ax.set_title("Cumulative dividend income per $100 invested (end of 2015)\n"
                 "Consistent growers vs high-yield companies, 2016-2025",
                 fontsize=13)
    ax.set_xlabel("Year"); ax.set_ylabel("Cumulative dividends received ($)")
    ax.grid(alpha=0.3); ax.legend()
    fig.text(0.01, 0.01, "Sources: SEC EDGAR (dividends per share), Yahoo Finance "
             "(2015 price). Equal weight, no reinvestment, before tax. "
             "Descriptive comparison, not investment advice.", fontsize=8)
    fig.tight_layout(rect=[0, 0.04, 1, 1])
    fig.savefig(BASE / "cumulative_income_chart.png", dpi=200)
    print("chart saved")


if __name__ == "__main__":
    main()
