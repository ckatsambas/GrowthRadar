# Power BI build guide

The web dashboard (`site/index.html`, published by GitHub Pages) is the main deliverable. This folder lets you rebuild the same four pages in Power BI Desktop in about two hours.

## 1. Load the data
Get data → Text/CSV, load all six files in this folder. Set `share_pct`, `*_eur_m`, `*_pct` to Decimal number.

## 2. Model (star schema)
- `dim_company[company_id]` 1 → * `fact_segment_year[company_id]`
- `dim_company[company_id]` 1 → * `fact_end_market[company_id]`
- `dim_company[company_id]` 1 → * `fact_cost_drivers[company_id]`
- `margin_risk` and `margin_risk_sensitivity` join on `company` → `dim_company[company]`

## 3. Measures (DAX)
```DAX
Sales = SUM(fact_segment_year[net_sales_eur_m])
EBITDA = SUM(fact_segment_year[adj_ebitda_eur_m])
EBITDA margin % = DIVIDE([EBITDA], [Sales])
Group sales = CALCULATE([Sales], fact_segment_year[segment] = "GROUP")
Group margin % = CALCULATE([EBITDA margin %], fact_segment_year[segment] = "GROUP")
Sales growth % =
    VAR cur = CALCULATE([Group sales], fact_segment_year[fiscal_year] = 2025)
    VAR prev = CALCULATE([Group sales], fact_segment_year[fiscal_year] = 2024)
    RETURN DIVIDE(cur - prev, prev)
Peer median margin =
    MEDIANX(ALL(dim_company), CALCULATE([Group margin %], fact_segment_year[fiscal_year] = 2025))
Gap to median pp = ([Group margin %] - [Peer median margin]) * 100
```

## 4. What-if parameters (page 3)
Modeling → New parameter: `dTTF` (−40…100, default 46.7), `dEUA` (−50…80, default −1.4), `PassThrough` (0…1, default 0.5), `FreeAlloc` (0…1, default 0.6).
```DAX
Energy hit €m =
SUMX(fact_cost_drivers,
    ( fact_cost_drivers[energy_twh] * 1e6 * fact_cost_drivers[gas_share_pct]/100 * fact_cost_drivers[eu_production_share_pct]/100 * [dTTF Value]
    + fact_cost_drivers[scope12_mt_co2] * 1e6 * (1 - [FreeAlloc Value]) * fact_cost_drivers[eu_production_share_pct]/100 * [dEUA Value] )
    * (1 - [PassThrough Value]) / 1e6)
Energy hit % EBITDA = DIVIDE([Energy hit €m], CALCULATE([EBITDA], fact_segment_year[segment]="GROUP", fact_segment_year[fiscal_year]=2025))
```

## 5. Pages
1. **Scorecard:** bar chart of Group margin % by company (2025), with Syensqo coloured via conditional formatting on `is_focus`; table with sales, growth, margin change.
2. **End-market radar:** scatter of end markets (x = growth, y = implied margin, size = sales). Filter `basis` to show reported vs estimate.
3. **Cost exposure:** the four what-if sliders, plus a bar chart of `Energy hit % EBITDA`.
4. **Syensqo deep dive:** segment league table (all segments, margin sorted), KPI cards.

Colours: Syensqo `#5B3FD1`, peers `#6A8197`, background `#F4F6F8`.
