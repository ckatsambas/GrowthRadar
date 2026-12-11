#!/usr/bin/env python3
"""
European Specialty Chemicals Growth Radar: data pipeline + margin-risk model
===========================================================================

Project : European Specialty Chemicals Growth Radar (focus case: Syensqo)
Author  : Christos Katsampas
Stack   : Python 3.10+ standard library only (sqlite3, csv, random, statistics)

Stages
------
  1. EXTRACT    Read three CSVs you fill from annual reports (templates via --template):
                  segment_financials.csv  one row per company x segment x fiscal year
                  end_market_exposure.csv share of each segment's sales by end market
                  cost_drivers.csv        energy use, emissions, EU production share
  2. VALIDATE   Required fields, numeric ranges, exposure shares summing to ~100%,
                  EBITDA <= sales, known companies. Bad rows are logged and skipped.
  3. LOAD       Normalised SQLite database with keys, checks and an analysis view.
  4. ANALYSE    Eight SQL queries (CTEs, window functions) exported to ./output.
  5. MODEL      Monte Carlo on correlated gas (TTF) and carbon (EUA) price shocks:
                EBITDA-at-risk per company, exported to ./output/margin_risk.csv.

Usage
-----
  python chem_growth_radar_pipeline.py --template        # write the 3 CSV templates
  python chem_growth_radar_pipeline.py --data data/      # run on your filled CSVs
  python chem_growth_radar_pipeline.py --demo            # run on synthetic DemoCo data

Data honesty rule
-----------------
Only figures copied from a company report or regulator go in the CSVs, each with a
source_url. The --demo dataset uses invented companies (DemoCo A/B/C) so the model
can be tested without anyone mistaking demo numbers for real ones. The templates
contain one verified seed: Syensqo group totals for FY2024 and FY2025 (pro forma,
incl. Oil & Gas) from its 26 Feb 2026 results release.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import random
import sqlite3
import statistics
import sys
from pathlib import Path

log = logging.getLogger("radar")

DB_PATH = Path("chem_radar.db")
OUT_DIR = Path("output")

PEERS = {  # company -> (country, business model)
    "Syensqo": ("BE", "SPECIALTY"), "Solvay": ("BE", "COMMODITY_TILTED"),
    "Arkema": ("FR", "SPECIALTY"), "Evonik": ("DE", "SPECIALTY"),
    "BASF": ("DE", "DIVERSIFIED"), "Lanxess": ("DE", "SPECIALTY"),
    "Umicore": ("BE", "MATERIALS_TECH"), "Wacker Chemie": ("DE", "DIVERSIFIED"),
    "Clariant": ("CH", "SPECIALTY"), "Croda": ("GB", "SPECIALTY"),
}
END_MARKETS = {
    "AUTOMOTIVE_EV", "AEROSPACE_DEFENCE", "ELECTRONICS_SEMIS", "BATTERIES", "CONSTRUCTION",
    "CONSUMER_CARE", "AGRO_FOOD", "HEALTHCARE", "INDUSTRIAL", "ENERGY_RESOURCES", "OTHER",
}

FIN_COLS = ["company", "segment", "fiscal_year", "net_sales_eur_m", "adj_ebitda_eur_m",
            "capex_eur_m", "scope", "source_url"]
EXP_COLS = ["company", "segment", "end_market", "share_pct", "basis_year", "source_url"]
COST_COLS = ["company", "fiscal_year", "energy_twh", "gas_share_pct", "scope12_mt_co2",
             "free_allocation_pct", "eu_production_share_pct", "pass_through_pct", "source_url"]  # optional: notes
# Optional extra columns: segment_financials.currency (default EUR), end_market_exposure.basis
# (REPORTED / ESTIMATE). Non-EUR figures are converted with annual-average ECB rates from fx_rates.csv.
FX_COLS = ["currency", "fiscal_year", "per_eur", "source_url"]
FX: dict[tuple[str, int], float] = {}

# Verified seed (Syensqo FY2025 results release, pro forma incl. Oil & Gas).
SOURCE_SYENSQO_FY25 = "https://ml-eu.globenewswire.com/Resource/Download/7dc4149f-189d-4cda-a0aa-9c175fa70466"
SEED_FIN = [
    {"company": "Syensqo", "segment": "GROUP", "fiscal_year": "2025", "net_sales_eur_m": "6140",
     "adj_ebitda_eur_m": "1210", "capex_eur_m": "", "scope": "pro forma incl. Oil & Gas",
     "source_url": SOURCE_SYENSQO_FY25},
    {"company": "Syensqo", "segment": "GROUP", "fiscal_year": "2024", "net_sales_eur_m": "6563",
     "adj_ebitda_eur_m": "1412", "capex_eur_m": "", "scope": "pro forma incl. Oil & Gas",
     "source_url": SOURCE_SYENSQO_FY25},
]

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

SCHEMA = """
PRAGMA foreign_keys = ON;
DROP VIEW  IF EXISTS v_segment_years;
DROP TABLE IF EXISTS end_market_exposure;
DROP TABLE IF EXISTS segment_financials;
DROP TABLE IF EXISTS cost_drivers;
DROP TABLE IF EXISTS segments;
DROP TABLE IF EXISTS companies;

CREATE TABLE companies (
    company_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL UNIQUE,
    country         TEXT NOT NULL CHECK (length(country) = 2),
    business_model  TEXT NOT NULL,
    is_focus        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE segments (
    segment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id   INTEGER NOT NULL REFERENCES companies(company_id),
    name         TEXT NOT NULL,
    UNIQUE (company_id, name)
);

CREATE TABLE segment_financials (
    segment_id        INTEGER NOT NULL REFERENCES segments(segment_id),
    fiscal_year       INTEGER NOT NULL CHECK (fiscal_year BETWEEN 2015 AND 2030),
    net_sales_eur_m   REAL NOT NULL CHECK (net_sales_eur_m >= 0),
    adj_ebitda_eur_m  REAL,
    capex_eur_m       REAL CHECK (capex_eur_m IS NULL OR capex_eur_m >= 0),
    scope             TEXT,
    source_url        TEXT NOT NULL,
    reported_currency TEXT NOT NULL DEFAULT 'EUR',
    PRIMARY KEY (segment_id, fiscal_year),
    CHECK (adj_ebitda_eur_m IS NULL OR adj_ebitda_eur_m <= net_sales_eur_m)
);

CREATE TABLE end_market_exposure (
    segment_id   INTEGER NOT NULL REFERENCES segments(segment_id),
    end_market   TEXT NOT NULL,
    share_pct    REAL NOT NULL CHECK (share_pct BETWEEN 0 AND 100),
    basis_year   INTEGER,
    source_url   TEXT NOT NULL,
    basis        TEXT NOT NULL DEFAULT 'REPORTED' CHECK (basis IN ('REPORTED', 'ESTIMATE', 'DEMO')),
    PRIMARY KEY (segment_id, end_market)
);

CREATE TABLE cost_drivers (
    company_id               INTEGER NOT NULL REFERENCES companies(company_id),
    fiscal_year              INTEGER NOT NULL,
    energy_twh               REAL CHECK (energy_twh >= 0),
    gas_share_pct            REAL CHECK (gas_share_pct BETWEEN 0 AND 100),
    scope12_mt_co2           REAL CHECK (scope12_mt_co2 >= 0),
    free_allocation_pct      REAL CHECK (free_allocation_pct BETWEEN 0 AND 100),
    eu_production_share_pct  REAL CHECK (eu_production_share_pct BETWEEN 0 AND 100),
    pass_through_pct         REAL CHECK (pass_through_pct BETWEEN 0 AND 100),
    source_url               TEXT NOT NULL,
    notes                    TEXT,
    PRIMARY KEY (company_id, fiscal_year)
);

CREATE VIEW v_segment_years AS
SELECT c.name AS company, c.business_model, c.is_focus, s.name AS segment, f.fiscal_year,
       f.net_sales_eur_m, f.adj_ebitda_eur_m,
       round(100.0 * f.adj_ebitda_eur_m / NULLIF(f.net_sales_eur_m, 0), 1) AS ebitda_margin_pct,
       f.capex_eur_m, f.scope, f.source_url, f.reported_currency
FROM segment_financials f
JOIN segments s  ON s.segment_id = f.segment_id
JOIN companies c ON c.company_id = s.company_id;
"""

# ---------------------------------------------------------------------------
# Analysis queries
# ---------------------------------------------------------------------------
# Segment rows named 'GROUP' hold company totals; segment queries exclude them.

QUERIES: dict[str, tuple[str, str]] = {
    "01_company_scorecard": ("Sales, EBITDA margin and growth per company, latest two years", """
        WITH grp AS (
            SELECT company, business_model, is_focus, fiscal_year, net_sales_eur_m, adj_ebitda_eur_m,
                   ebitda_margin_pct,
                   LAG(net_sales_eur_m)  OVER w AS prev_sales,
                   LAG(ebitda_margin_pct) OVER w AS prev_margin
            FROM v_segment_years WHERE segment = 'GROUP'
            WINDOW w AS (PARTITION BY company ORDER BY fiscal_year)
        )
        SELECT company, business_model, fiscal_year, round(net_sales_eur_m, 0) AS net_sales_eur_m,
               round(adj_ebitda_eur_m, 0) AS adj_ebitda_eur_m, ebitda_margin_pct,
               round(100.0 * (net_sales_eur_m / prev_sales - 1), 1) AS sales_growth_pct,
               round(ebitda_margin_pct - prev_margin, 1)           AS margin_change_pp,
               RANK() OVER (PARTITION BY fiscal_year ORDER BY ebitda_margin_pct DESC) AS margin_rank
        FROM grp
        ORDER BY fiscal_year DESC, margin_rank;"""),

    "02_focus_vs_peer_median": ("Is the focus company above or below the peer median margin?", """
        WITH latest AS (
            SELECT company, is_focus, ebitda_margin_pct,
                   ROW_NUMBER() OVER (PARTITION BY company ORDER BY fiscal_year DESC) AS rn
            FROM v_segment_years WHERE segment = 'GROUP' AND ebitda_margin_pct IS NOT NULL
        ), ranked AS (
            SELECT *, ROW_NUMBER() OVER (ORDER BY ebitda_margin_pct) AS pos,
                      COUNT(*) OVER () AS n
            FROM latest WHERE rn = 1
        ), median AS (
            SELECT avg(ebitda_margin_pct) AS peer_median FROM ranked
            WHERE pos IN ((n + 1) / 2, (n + 2) / 2)
        )
        SELECT r.company, r.ebitda_margin_pct, m.peer_median,
               round(r.ebitda_margin_pct - m.peer_median, 1) AS gap_pp, r.is_focus
        FROM ranked r CROSS JOIN median m
        ORDER BY r.ebitda_margin_pct DESC;"""),

    "03_end_market_sales": ("Sales by end market across the peer set (exposure-weighted)", """
        WITH e AS (  -- normalise so each segment's shares sum to exactly 100%
            SELECT *, share_pct / sum(share_pct) OVER (PARTITION BY segment_id) AS w FROM end_market_exposure
        )
        SELECT e.end_market, f.fiscal_year,
               round(sum(f.net_sales_eur_m * e.w), 0) AS weighted_sales_eur_m,
               count(DISTINCT s.company_id) AS n_companies,
               round(100.0 * sum(CASE WHEN e.basis = 'REPORTED' THEN f.net_sales_eur_m * e.w ELSE 0 END)
                     / sum(f.net_sales_eur_m * e.w), 0) AS pct_from_reported
        FROM e
        JOIN segments s            ON s.segment_id = e.segment_id
        JOIN segment_financials f  ON f.segment_id = e.segment_id
        WHERE s.name <> 'GROUP'
        GROUP BY e.end_market, f.fiscal_year
        ORDER BY f.fiscal_year DESC, weighted_sales_eur_m DESC;"""),

    "04_end_market_growth_margin": ("Which end markets grow and earn the best margins? (radar input)", """
        WITH e AS (
            SELECT *, share_pct / sum(share_pct) OVER (PARTITION BY segment_id) AS w FROM end_market_exposure
        ), em AS (
            SELECT e.end_market, f.fiscal_year,
                   sum(f.net_sales_eur_m  * e.w) AS sales,
                   sum(f.adj_ebitda_eur_m * e.w) AS ebitda
            FROM e
            JOIN segment_financials f ON f.segment_id = e.segment_id
            JOIN segments s           ON s.segment_id = e.segment_id
            WHERE s.name <> 'GROUP' AND f.adj_ebitda_eur_m IS NOT NULL
            GROUP BY e.end_market, f.fiscal_year
        ), g AS (
            SELECT *, LAG(sales) OVER (PARTITION BY end_market ORDER BY fiscal_year) AS prev_sales
            FROM em
        )
        SELECT end_market, fiscal_year, round(sales, 0) AS sales_eur_m,
               round(100.0 * ebitda / sales, 1)            AS implied_margin_pct,
               round(100.0 * (sales / prev_sales - 1), 1)  AS growth_pct
        FROM g WHERE prev_sales IS NOT NULL
        ORDER BY growth_pct DESC;"""),

    "05_segment_league_table": ("Best and worst segments by margin, with each company's best unit", """
        SELECT company, segment, fiscal_year, net_sales_eur_m, ebitda_margin_pct,
               RANK() OVER (PARTITION BY fiscal_year ORDER BY ebitda_margin_pct DESC) AS rank_all,
               RANK() OVER (PARTITION BY company, fiscal_year ORDER BY ebitda_margin_pct DESC) AS rank_in_company
        FROM v_segment_years
        WHERE segment <> 'GROUP' AND ebitda_margin_pct IS NOT NULL
          AND fiscal_year = (SELECT max(fiscal_year) FROM segment_financials)
        ORDER BY rank_all;"""),

    "06_business_model_test": ("Does specialisation pay? Margin and growth by business model", """
        SELECT business_model, fiscal_year, count(DISTINCT company) AS n_companies,
               round(avg(ebitda_margin_pct), 1) AS avg_margin_pct,
               round(min(ebitda_margin_pct), 1) AS min_margin_pct,
               round(max(ebitda_margin_pct), 1) AS max_margin_pct
        FROM v_segment_years WHERE segment = 'GROUP'
        GROUP BY business_model, fiscal_year
        ORDER BY fiscal_year DESC, avg_margin_pct DESC;"""),

    "07_capital_intensity": ("Where is capex going relative to sales? (capital allocation)", """
        SELECT company, segment, fiscal_year,
               round(100.0 * capex_eur_m / NULLIF(net_sales_eur_m, 0), 1) AS capex_to_sales_pct,
               ebitda_margin_pct
        FROM v_segment_years WHERE capex_eur_m IS NOT NULL
        ORDER BY fiscal_year DESC, capex_to_sales_pct DESC;"""),

    "08_data_coverage": ("Which company-years are still missing? (method note)", """
        WITH years(y) AS (SELECT DISTINCT fiscal_year FROM segment_financials)
        SELECT c.name AS company, years.y AS fiscal_year,
               (SELECT count(*) FROM segments s JOIN segment_financials f ON f.segment_id = s.segment_id
                 WHERE s.company_id = c.company_id AND f.fiscal_year = years.y) AS segment_rows,
               EXISTS (SELECT 1 FROM cost_drivers d WHERE d.company_id = c.company_id
                        AND d.fiscal_year = years.y) AS has_cost_drivers
        FROM companies c CROSS JOIN years
        ORDER BY segment_rows, c.name;"""),

    "09_margin_resilience": ("Who protected margin while sales fell? (operating leverage, own query)", """
        WITH g AS (
            SELECT company, business_model, segment, fiscal_year, net_sales_eur_m, ebitda_margin_pct,
                   LAG(net_sales_eur_m)   OVER w AS prev_sales,
                   LAG(ebitda_margin_pct) OVER w AS prev_margin
            FROM v_segment_years WHERE ebitda_margin_pct IS NOT NULL
            WINDOW w AS (PARTITION BY company, segment ORDER BY fiscal_year)
        )
        SELECT company, business_model, segment, fiscal_year,
               round(100.0 * (net_sales_eur_m / prev_sales - 1), 1) AS sales_growth_pct,
               round(ebitda_margin_pct - prev_margin, 1)            AS margin_change_pp,
               CASE WHEN net_sales_eur_m < prev_sales AND ebitda_margin_pct >= prev_margin THEN 'defended'
                    WHEN net_sales_eur_m < prev_sales THEN 'squeezed'
                    WHEN ebitda_margin_pct >= prev_margin THEN 'growing profitably'
                    ELSE 'growth without margin' END AS pattern
        FROM g WHERE prev_sales IS NOT NULL AND prev_sales > 0
        ORDER BY segment = 'GROUP' DESC, margin_change_pp DESC;"""),

    "10_energy_carbon_intensity": ("How energy- and carbon-intensive is each euro of sales and EBITDA?", """
        SELECT c.name AS company, c.business_model, d.fiscal_year,
               round(d.energy_twh * 1e6 / f.net_sales_eur_m, 0)       AS mwh_per_eur_m_sales,
               round(d.scope12_mt_co2 * 1e6 / f.adj_ebitda_eur_m, 0)  AS t_co2_per_eur_m_ebitda,
               d.eu_production_share_pct
        FROM cost_drivers d
        JOIN companies c ON c.company_id = d.company_id
        JOIN segments s  ON s.company_id = c.company_id AND s.name = 'GROUP'
        JOIN segment_financials f ON f.segment_id = s.segment_id AND f.fiscal_year = d.fiscal_year
        ORDER BY t_co2_per_eur_m_ebitda DESC;"""),
}

# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def _num(row, key, errs, required=False, lo=None, hi=None):
    v = (row.get(key) or "").strip().replace(",", "")
    if not v:
        if required:
            errs.append(f"{key} required")
        return None
    try:
        x = float(v)
    except ValueError:
        errs.append(f"{key}={v!r} not a number")
        return None
    if lo is not None and x < lo or hi is not None and x > hi:
        errs.append(f"{key}={x} outside [{lo}, {hi}]")
    return x


def _company(row, errs):
    name = (row.get("company") or "").strip()
    if name not in PEERS and not name.startswith("DemoCo"):
        errs.append(f"company {name!r} not in peer set")
    return name


def _source(row, errs):
    url = (row.get("source_url") or "").strip()
    if not url.startswith(("http://", "https://", "demo:")):
        errs.append("source_url must be a link")
    return url


def _to_eur(x, currency, year, errs):
    if x is None or currency == "EUR":
        return x
    rate = FX.get((currency, year))
    if rate is None:
        errs.append(f"no FX rate for {currency} {year} (add it to fx_rates.csv)")
        return None
    return round(x / rate, 1)


def validate_fin(row):
    errs = []
    c = _company(row, errs)
    cur = (row.get("currency") or "EUR").strip().upper()
    seg = (row.get("segment") or "").strip() or None
    if not seg:
        errs.append("segment required (use GROUP for company totals)")
    y = _num(row, "fiscal_year", errs, True, 2015, 2030)
    sales = _num(row, "net_sales_eur_m", errs, True, 0)
    ebitda = _num(row, "adj_ebitda_eur_m", errs)
    capex = _num(row, "capex_eur_m", errs, lo=0)
    if sales is not None and ebitda is not None and ebitda > sales:
        errs.append("EBITDA exceeds sales")
    src = _source(row, errs)
    if y is not None and not errs:
        sales, ebitda, capex = (_to_eur(v, cur, int(y), errs) for v in (sales, ebitda, capex))
    return (None if errs else dict(company=c, segment=seg, fiscal_year=int(y), sales=sales, ebitda=ebitda,
                                   capex=capex, scope=(row.get("scope") or "").strip() or None, src=src,
                                   currency=cur)), errs


def validate_exp(row):
    errs = []
    c = _company(row, errs)
    seg = (row.get("segment") or "").strip()
    em = (row.get("end_market") or "").strip().upper()
    if em not in END_MARKETS:
        errs.append(f"end_market {em!r} not in {sorted(END_MARKETS)}")
    share = _num(row, "share_pct", errs, True, 0, 100)
    by = _num(row, "basis_year", errs, lo=2015, hi=2030)
    src = _source(row, errs)
    basis = (row.get("basis") or ("DEMO" if src.startswith("demo:") else "REPORTED")).strip().upper()
    if basis not in ("REPORTED", "ESTIMATE", "DEMO"):
        errs.append(f"basis {basis!r} must be REPORTED or ESTIMATE")
    return (None if errs else dict(company=c, segment=seg, end_market=em, share=share,
                                   basis_year=int(by) if by else None, src=src, basis=basis)), errs


def validate_cost(row):
    errs = []
    c = _company(row, errs)
    out = dict(company=c, fiscal_year=_num(row, "fiscal_year", errs, True, 2015, 2030),
               energy_twh=_num(row, "energy_twh", errs, lo=0),
               gas_share=_num(row, "gas_share_pct", errs, lo=0, hi=100),
               scope12=_num(row, "scope12_mt_co2", errs, lo=0),
               free_alloc=_num(row, "free_allocation_pct", errs, lo=0, hi=100),
               eu_share=_num(row, "eu_production_share_pct", errs, lo=0, hi=100),
               pass_through=_num(row, "pass_through_pct", errs, lo=0, hi=100),
               src=_source(row, errs), notes=(row.get("notes") or "").strip() or None)
    return (None if errs else out), errs


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------


def _company_id(cur, name):
    row = cur.execute("SELECT company_id FROM companies WHERE name = ?", (name,)).fetchone()
    if row:
        return row[0]
    country, model = PEERS.get(name, ("XX", "SPECIALTY"))
    cur.execute("INSERT INTO companies (name, country, business_model, is_focus) VALUES (?,?,?,?)",
                (name, country, model, int(name == "Syensqo")))
    return cur.lastrowid


def _segment_id(cur, company, segment):
    cid = _company_id(cur, company)
    row = cur.execute("SELECT segment_id FROM segments WHERE company_id=? AND name=?", (cid, segment)).fetchone()
    if row:
        return row[0]
    cur.execute("INSERT INTO segments (company_id, name) VALUES (?,?)", (cid, segment))
    return cur.lastrowid


def load_all(conn, fin, exp, cost):
    cur = conn.cursor()
    for name in PEERS:
        _company_id(cur, name)
    for r in fin:
        sid = _segment_id(cur, r["company"], r["segment"])
        cur.execute("INSERT OR REPLACE INTO segment_financials VALUES (?,?,?,?,?,?,?,?)",
                    (sid, r["fiscal_year"], r["sales"], r["ebitda"], r["capex"], r["scope"], r["src"],
                     r.get("currency", "EUR")))
    # Exposure shares per segment should sum to ~100%.
    totals: dict[tuple, float] = {}
    for r in exp:
        totals[(r["company"], r["segment"])] = totals.get((r["company"], r["segment"]), 0) + r["share"]
    for key, tot in totals.items():
        if abs(tot - 100) > 2:
            log.warning("exposure for %s / %s sums to %.1f%% (expected ~100%%)", *key, tot)
    for r in exp:
        sid = _segment_id(cur, r["company"], r["segment"])
        cur.execute("INSERT OR REPLACE INTO end_market_exposure VALUES (?,?,?,?,?,?)",
                    (sid, r["end_market"], r["share"], r["basis_year"], r["src"], r["basis"]))
    for r in cost:
        cid = _company_id(cur, r["company"])
        cur.execute("INSERT OR REPLACE INTO cost_drivers VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (cid, int(r["fiscal_year"]), r["energy_twh"], r["gas_share"], r["scope12"],
                     r["free_alloc"], r["eu_share"], r["pass_through"], r["src"], r["notes"]))
    conn.commit()


# ---------------------------------------------------------------------------
# Margin-risk model (Monte Carlo)
# ---------------------------------------------------------------------------
# One-year shock to EU gas (TTF) and carbon (EUA) prices, correlated, lognormal.
# Unhedged EBITDA hit for a company:
#   gas_mwh  = energy_twh * 1e6 * gas_share * eu_share
#   paid_t   = scope12_mt * 1e6 * (1 - free_alloc) * eu_share
#   hit      = (gas_mwh * dTTF + paid_t * dEUA) * (1 - pass_through) / 1e6   -> EUR m
# Scope 1+2 is used as the carbon basis because Scope 2 carries the carbon price through
# power tariffs; free_alloc is applied to the whole basis (simplification, see docs).
# Output: mean hit and the 95th-percentile hit as % of base EBITDA ("EBITDA-at-risk").

MARKET = {
    "ttf_eur_mwh": 76.70,   # ICE TTF front-month, 10 Dec 2026
    "eua_eur_t": 83.37,     # EEX EUA spot auction clearing price, 8 Dec 2026
    "ttf_vol": 0.60,        # 1-year lognormal vol, assumption (2026 range ~30-104 EUR/MWh)
    "eua_vol": 0.35,        # 1-year lognormal vol, assumption
    "corr": 0.40,           # gas-carbon correlation, assumption
    "as_of": "10 Dec 2026",
    "sources": {
        "ttf": "https://piqmarkets.com/story/european-gas-holds-near-two-month-low-as-lng-flows-favor-europe",
        "eua": "https://www.tradingview.com/news/reuters.com,2026-12-08:newsml_APNBXWJW6:0-european-union-auctions-2-792-mln-spot-carbon-permits-at-83-37-eur-t/",
    },
}

# Deterministic scenario: the 2026 gas spike. TTF roughly EUR 30/MWh a year earlier (same source
# as above) vs EUR 76.70 now; EUA EUR 84.75 at the Dec-2025 expiry vs 83.37 now.
SCENARIO_2026_SPIKE = {"d_ttf": 76.70 - 30.0, "d_eua": 83.37 - 84.75,
                       "eua_ref": "https://gmk.center/en/news/european-carbon-prices-hit-two-year-high-in-december/"}

PASS_THROUGH_GRID = (20, 50, 80)


def _model_rows(conn):
    return conn.execute("""
        SELECT c.name, d.fiscal_year, d.energy_twh, d.gas_share_pct, d.scope12_mt_co2, d.free_allocation_pct,
               d.eu_production_share_pct, d.pass_through_pct, f.adj_ebitda_eur_m
        FROM cost_drivers d
        JOIN companies c ON c.company_id = d.company_id
        JOIN segments s  ON s.company_id = c.company_id AND s.name = 'GROUP'
        JOIN segment_financials f ON f.segment_id = s.segment_id AND f.fiscal_year = d.fiscal_year
        WHERE d.fiscal_year = (SELECT max(fiscal_year) FROM cost_drivers dd WHERE dd.company_id = d.company_id)
    """).fetchall()


def _shocks(n_paths, seed, m=MARKET):
    rng = random.Random(seed)
    out = []
    for _ in range(n_paths):
        z1, z2 = rng.gauss(0, 1), rng.gauss(0, 1)
        e1, e2 = z1, m["corr"] * z1 + math.sqrt(1 - m["corr"] ** 2) * z2   # 2x2 Cholesky
        ttf = m["ttf_eur_mwh"] * math.exp(m["ttf_vol"] * e1 - 0.5 * m["ttf_vol"] ** 2)
        eua = m["eua_eur_t"] * math.exp(m["eua_vol"] * e2 - 0.5 * m["eua_vol"] ** 2)
        out.append((ttf - m["ttf_eur_mwh"], eua - m["eua_eur_t"]))
    return out


def _exposure(twh, gas, s12, free, eu):
    return twh * 1e6 * gas / 100 * eu / 100, s12 * 1e6 * (1 - free / 100) * eu / 100


def simulate_margin_risk(conn, n_paths=20000, seed=7, pass_through=None):
    """EBITDA-at-risk per company. pass_through (0-100) overrides each company's own value."""
    rows = _model_rows(conn)
    if not rows:
        print("\n(margin model skipped: no company has both cost_drivers and GROUP EBITDA for the same year)")
        return []
    shocks = _shocks(n_paths, seed)
    results = []
    for (name, year, twh, gas, s12, free, eu, pt, ebitda) in rows:
        if None in (twh, gas, s12, free, eu, pt) or not ebitda:
            (log.info if pass_through is None else log.debug)("margin model: %s %s has missing inputs, excluded", name, year)
            continue
        pt = pt if pass_through is None else pass_through
        gas_mwh, paid_t = _exposure(twh, gas, s12, free, eu)
        keep = 1 - pt / 100
        hits = sorted((gas_mwh * d_ttf + paid_t * d_eua) * keep / 1e6 for d_ttf, d_eua in shocks)
        p95 = hits[int(0.95 * len(hits)) - 1]
        sc = SCENARIO_2026_SPIKE
        spike = (gas_mwh * sc["d_ttf"] + paid_t * sc["d_eua"]) * keep / 1e6
        results.append({
            "company": name, "fiscal_year": year, "pass_through_pct": pt,
            "base_ebitda_eur_m": round(ebitda, 0),
            "eu_gas_twh": round(gas_mwh / 1e6, 2), "paid_co2_mt": round(paid_t / 1e6, 2),
            "mean_hit_eur_m": round(statistics.fmean(hits), 1),
            "p95_hit_eur_m": round(p95, 1),
            "ebitda_at_risk_pct": round(100 * p95 / ebitda, 1),
            "spike_2026_hit_eur_m": round(spike, 1),
            "spike_2026_pct_ebitda": round(100 * spike / ebitda, 1),
        })
    results.sort(key=lambda r: r["ebitda_at_risk_pct"], reverse=True)
    return results


def pass_through_sensitivity(conn, n_paths=20000, seed=7):
    out = []
    for pt in PASS_THROUGH_GRID:
        for r in simulate_margin_risk(conn, n_paths, seed, pass_through=pt):
            out.append({k: r[k] for k in ("company", "pass_through_pct", "p95_hit_eur_m",
                                          "ebitda_at_risk_pct", "spike_2026_pct_ebitda")})
    return out


# ---------------------------------------------------------------------------
# IO + orchestration
# ---------------------------------------------------------------------------


def read_csv(path, cols):
    if not path.exists():
        log.warning("%s not found, skipped", path)
        return []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rd = csv.DictReader(fh)
        missing = set(cols) - set(rd.fieldnames or [])
        if missing:
            sys.exit(f"{path}: missing columns {sorted(missing)}")
        return list(rd)


def load_fx(path):
    for r in read_csv(path, FX_COLS):
        FX[(r["currency"].strip().upper(), int(r["fiscal_year"]))] = float(r["per_eur"])


def write_csv(path, cols, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        w.writerows(rows)


def write_templates(folder: Path):
    folder.mkdir(exist_ok=True)
    write_csv(folder / "segment_financials.csv", FIN_COLS, [[r[c] for c in FIN_COLS] for r in SEED_FIN])
    write_csv(folder / "end_market_exposure.csv", EXP_COLS, [])
    write_csv(folder / "cost_drivers.csv", COST_COLS, [])
    print(f"Templates written to {folder}/ (segment_financials.csv holds the verified Syensqo seed)")


def demo_rows():
    """Synthetic companies only. Numbers are invented to exercise the code."""
    fin, exp, cost = [], [], []
    spec = {"DemoCo A": (5000, 0.20, 0.03), "DemoCo B": (9000, 0.14, -0.02), "DemoCo C": (3000, 0.24, 0.06)}
    for co, (sales, margin, g) in spec.items():
        for y, f in ((2024, 1.0), (2025, 1 + g)):
            fin.append({"company": co, "segment": "GROUP", "fiscal_year": str(y), "net_sales_eur_m": str(sales * f),
                        "adj_ebitda_eur_m": str(sales * f * margin), "capex_eur_m": str(sales * f * 0.07),
                        "scope": "demo", "source_url": "demo:synthetic"})
            for seg, share, mm in (("Materials", 0.6, margin + 0.03), ("Care", 0.4, margin - 0.04)):
                fin.append({"company": co, "segment": seg, "fiscal_year": str(y),
                            "net_sales_eur_m": str(sales * f * share), "adj_ebitda_eur_m": str(sales * f * share * mm),
                            "capex_eur_m": "", "scope": "demo", "source_url": "demo:synthetic"})
        for seg, mix in (("Materials", {"AUTOMOTIVE_EV": 50, "AEROSPACE_DEFENCE": 30, "ELECTRONICS_SEMIS": 20}),
                         ("Care", {"CONSUMER_CARE": 60, "AGRO_FOOD": 40})):
            for em, sh in mix.items():
                exp.append({"company": co, "segment": seg, "end_market": em, "share_pct": str(sh),
                            "basis_year": "2025", "source_url": "demo:synthetic"})
    for co, twh, s1, pt in (("DemoCo A", 6, 1.5, 40), ("DemoCo B", 20, 5.0, 30), ("DemoCo C", 2, 0.4, 60)):
        cost.append({"company": co, "fiscal_year": "2025", "energy_twh": str(twh), "gas_share_pct": "60",
                     "scope12_mt_co2": str(s1), "free_allocation_pct": "70", "eu_production_share_pct": "55",
                     "pass_through_pct": str(pt), "source_url": "demo:synthetic"})
    return fin, exp, cost


def run(fin_raw, exp_raw, cost_raw, db_path, out_dir):
    stats = {}
    clean = {}
    for label, raw, fn in (("financials", fin_raw, validate_fin), ("exposure", exp_raw, validate_exp),
                           ("cost_drivers", cost_raw, validate_cost)):
        ok = []
        for i, r in enumerate(raw, 1):
            row, errs = fn(r)
            if errs:
                log.warning("%s row %d (%s) rejected: %s", label, i, r.get("company"), "; ".join(errs))
            else:
                ok.append(row)
        clean[label] = ok
        stats[label] = (len(raw), len(ok))

    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    load_all(conn, clean["financials"], clean["exposure"], clean["cost_drivers"])
    print("Loaded: " + " | ".join(f"{k} {ok}/{n}" for k, (n, ok) in stats.items()) + f" -> {db_path}")

    out_dir.mkdir(exist_ok=True)
    for name, (question, sql) in QUERIES.items():
        cur = conn.execute(sql)
        cols = [c[0] for c in cur.description]
        rows = cur.fetchall()
        write_csv(out_dir / f"{name}.csv", cols, rows)
        print(f"\n== {name}: {question}\n  " + " | ".join(cols))
        for r in rows[:8]:
            print("  " + " | ".join("" if v is None else str(v) for v in r))

    risk = simulate_margin_risk(conn)
    if risk:
        cols = list(risk[0])
        write_csv(out_dir / "margin_risk.csv", cols, [[r[c] for c in cols] for r in risk])
        print(f"\n== margin_risk: EBITDA-at-risk from a 1-year gas + carbon shock (market inputs: {MARKET['as_of']})")
        print("  " + " | ".join(cols))
        for r in risk:
            print("  " + " | ".join(str(r[c]) for c in cols))
        sens = pass_through_sensitivity(conn)
        scols = list(sens[0])
        write_csv(out_dir / "margin_risk_sensitivity.csv", scols, [[r[c] for c in scols] for r in sens])
        print(f"\n== margin_risk_sensitivity: pass-through {PASS_THROUGH_GRID} -> output/margin_risk_sensitivity.csv")
    export_json(conn, out_dir / "dashboard_data.json", risk, sens if risk else [])
    conn.close()


def export_json(conn, path, risk, sensitivity=()):
    """One JSON file with everything the web dashboard needs."""
    conn.row_factory = sqlite3.Row
    q = lambda sql: [dict(r) for r in conn.execute(sql)]
    data = {
        "meta": {"market": MARKET, "scenario_2026_spike": SCENARIO_2026_SPIKE,
                 "pass_through_grid": PASS_THROUGH_GRID},
        "companies": q("SELECT name, country, business_model, is_focus FROM companies ORDER BY name"),
        "segments": q("SELECT company, business_model, is_focus, segment, fiscal_year, net_sales_eur_m, "
                      "adj_ebitda_eur_m, ebitda_margin_pct, capex_eur_m, scope, source_url, reported_currency "
                      "FROM v_segment_years ORDER BY company, segment, fiscal_year"),
        "exposure": q("SELECT c.name AS company, s.name AS segment, e.end_market, e.share_pct, e.basis, e.source_url "
                      "FROM end_market_exposure e JOIN segments s ON s.segment_id = e.segment_id "
                      "JOIN companies c ON c.company_id = s.company_id"),
        "cost_drivers": q("SELECT c.name AS company, d.* FROM cost_drivers d JOIN companies c USING (company_id)"),
        "queries": {name: q(sql) for name, (_, sql) in QUERIES.items()},
        "margin_risk": risk,
        "sensitivity": list(sensitivity),
    }
    conn.row_factory = None
    for row in data["cost_drivers"]:
        row.pop("company_id", None)
    path.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    print(f"\nDashboard data -> {path}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("data"), help="folder with the three CSVs")
    ap.add_argument("--template", action="store_true", help="write CSV templates to --data and exit")
    ap.add_argument("--demo", action="store_true", help="run on synthetic DemoCo data")
    ap.add_argument("--db", type=Path, default=DB_PATH)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if a.template:
        write_templates(a.data)
        return
    if a.demo:
        run(*demo_rows(), a.db, a.out)
        return
    load_fx(a.data / "fx_rates.csv")
    run(read_csv(a.data / "segment_financials.csv", FIN_COLS),
        read_csv(a.data / "end_market_exposure.csv", EXP_COLS),
        read_csv(a.data / "cost_drivers.csv", COST_COLS), a.db, a.out)


if __name__ == "__main__":
    main()
