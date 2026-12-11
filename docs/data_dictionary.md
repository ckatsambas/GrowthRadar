# Data dictionary

## Tables (SQLite `chem_radar.db`)

### companies
| Column | Type | Meaning |
|---|---|---|
| company_id | INTEGER PK | Surrogate key |
| name | TEXT UNIQUE | Company name as used in the CSVs |
| country | TEXT(2) | HQ country, ISO-2 |
| business_model | TEXT | SPECIALTY, DIVERSIFIED, COMMODITY_TILTED or MATERIALS_TECH (analyst classification) |
| is_focus | INTEGER | 1 for Syensqo |

### segments
| Column | Type | Meaning |
|---|---|---|
| segment_id | INTEGER PK | Surrogate key |
| company_id | FK → companies | |
| name | TEXT | Reported segment name; `GROUP` = company total |

### segment_financials
| Column | Type | Meaning |
|---|---|---|
| segment_id, fiscal_year | PK | One row per segment-year |
| net_sales_eur_m | REAL | Net sales, € m (converted from CHF/GBP where needed) |
| adj_ebitda_eur_m | REAL | Company's own adjusted EBITDA measure, € m (definitions below) |
| capex_eur_m | REAL | Capital expenditure, € m (NULL if not reported in the source used) |
| scope | TEXT | Basis notes (continuing ops, restatements, sales-only, etc.) |
| source_url | TEXT | Exact report the figures were copied from |
| reported_currency | TEXT | EUR, CHF or GBP |

Checks: sales ≥ 0, EBITDA ≤ sales, capex ≥ 0, year 2015–2030.

### end_market_exposure
| Column | Type | Meaning |
|---|---|---|
| segment_id, end_market | PK | |
| share_pct | REAL | Share of the segment's sales in this end market (0–100) |
| basis_year | INTEGER | Year the split refers to |
| source_url | TEXT | Source of the split or of the segment description used for the mapping |
| basis | TEXT | REPORTED (company-disclosed), ESTIMATE (analyst mapping) or DEMO |

End-market codes: AUTOMOTIVE_EV, AEROSPACE_DEFENCE, ELECTRONICS_SEMIS, BATTERIES, CONSTRUCTION, CONSUMER_CARE, AGRO_FOOD, HEALTHCARE, INDUSTRIAL, ENERGY_RESOURCES, OTHER.

### cost_drivers
| Column | Type | Meaning |
|---|---|---|
| company_id, fiscal_year | PK | |
| energy_twh | REAL | Total energy consumption, TWh |
| gas_share_pct | REAL | Share of energy from natural gas |
| scope12_mt_co2 | REAL | Scope 1 + 2 GHG emissions, Mt CO₂e |
| free_allocation_pct | REAL | Share of carbon cost not paid (EU ETS free allocation) |
| eu_production_share_pct | REAL | Share of production in the EU (proxy: Europe sales share) |
| pass_through_pct | REAL | Share of energy/carbon cost changes passed to customers |
| source_url | TEXT | Main source |
| notes | TEXT | Which values are reported, secondary or estimated |

### v_segment_years (view)
Joins the three main tables and adds `ebitda_margin_pct = EBITDA / sales × 100`.

### fx_rates.csv (input only)
`currency, fiscal_year, per_eur, source_url`: ECB annual-average reference rates.

## EBITDA definitions by company

| Company | Metric in report | Main exclusions | Comparability note |
|---|---|---|---|
| Syensqo | Underlying EBITDA | Restructuring, M&A, demerger costs, discontinued ops (Oil & Gas) | Continuing ops basis |
| Solvay | Underlying EBITDA | Restructuring, portfolio effects | Continuing ops |
| Arkema | EBITDA (APM) | Non-recurring items | Recurring EBITDA as reported |
| Evonik | Adjusted EBITDA | Restructuring, impairments, M&A | |
| BASF | EBITDA before special items | Restructuring, integration, divestitures, other one-offs | Excl. discontinued coatings |
| Lanxess | EBITDA pre exceptionals | Exceptional items | Urethane Systems sold Apr 2025 |
| Umicore | Adjusted EBITDA | Special items; revenues are **excl. metal** | Margin on revenues excl. metal is structurally higher |
| Wacker Chemie | EBITDA (reported) | None: includes €102.6m restructuring (2025) | Understates 2025 margin by ~1.9 pp |
| Clariant | EBITDA before exceptional items | Restructuring, impairments, portfolio | CHF → EUR |
| Croda | Adjusted EBITDA (group only) | Exceptionals, amortisation of acquired intangibles | GBP → EUR; segments sales-only |
