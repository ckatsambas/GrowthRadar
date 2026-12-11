# European Specialty Chemicals Growth Radar

[![tests](https://github.com/ckatsambas/GrowthRadar/actions/workflows/tests.yml/badge.svg)](https://github.com/ckatsambas/GrowthRadar/actions/workflows/tests.yml)

**Which end markets and business models still grow profitably in a European chemicals market squeezed by energy costs and weak demand — and where should Syensqo put its next euro?**

A sector study of ten listed European specialty chemical companies, with **Syensqo** as the focus case. The project runs end to end: reported segment data → SQL database → Monte Carlo margin-risk model → interactive dashboard → strategy memo.

**[Open the live dashboard](https://ckatsambas.github.io/GrowthRadar/)** · [Findings](memo/findings.md) · [Memo summary](memo/README.md) · [Methodology](docs/methodology.md)

## Headline findings (FY2025)

- **Syensqo earns a 20.6% EBITDA margin, 4th of 10** and 4.8 pp above the peer median (15.8%), down from 6.5 pp in FY2024.
- **Two businesses in one:** Materials earns 28.4% (#2 of 34 peer segments); Performance & Care earns 17.8% (#12), below Clariant Care Chemicals (19.3%).
- **Specialisation pays on average** (16.3% vs 9.4% for diversified groups) but the spread inside specialty (9–23%) is wider than the gap.
- **Energy is a Syensqo advantage:** the 2026 gas spike costs ~1.3% of EBITDA vs 5.3% for BASF and Evonik and 7.8% for Lanxess.
- **Capex intensity is the highest of six reporting peers** (9.8% vs 7.0% median): ~€160m a year at stake.

---

## Peer set

| Company | Profile |
|---|---|
| **Syensqo** (focus) | Pure specialty: polymers, composites, care, tech solutions |
| Solvay | Essential chemicals (post-2023 split) |
| Arkema | Specialty materials, adhesives, coatings |
| Evonik | Specialty additives, nutrition, smart materials |
| BASF | Diversified benchmark |
| Lanxess | Specialty additives, consumer protection |
| Umicore | Catalysis, battery materials, recycling |
| Wacker Chemie | Silicones, polysilicon, polymers |
| Clariant | Care chemicals, catalysts, adsorbents |
| Croda | Consumer care, life sciences |

The mix of pure specialty and diversified players lets the study test one question directly: **does specialisation pay?**

*Covestro is excluded for now: after the ADNOC takeover, future segment disclosure may be limited.*

---

## Pipeline

```
data/*.csv ──► validate ──► SQLite (chem_radar.db) ──► 10 SQL queries ──► output/*.csv + dashboard_data.json ──► web dashboard / Power BI
                                    │
                                    └──► Monte Carlo margin-risk model (gas + carbon) ──► output/*.csv
```

**Inputs** (`data/`)

| File | Contents |
|---|---|
| `segment_financials.csv` | Sales, EBITDA, capex by company, segment and year |
| `end_market_exposure.csv` | Share of each segment's sales by end market |
| `cost_drivers.csv` | Energy use (TWh), gas share, Scope 1+2 CO₂, EU ETS free allocation, EU production share, cost pass-through |
| `fx_rates.csv` | ECB annual-average rates used to convert Clariant (CHF) and Croda (GBP) |

**Database:** tables `companies`, `segments` (`GROUP` = company total), `segment_financials`, `end_market_exposure`, `cost_drivers`; view `v_segment_years`.

**End-market codes (11):** `AUTOMOTIVE_EV`, `AEROSPACE_DEFENCE`, `ELECTRONICS_SEMIS`, `BATTERIES`, `CONSTRUCTION`, `CONSUMER_CARE`, `AGRO_FOOD`, `HEALTHCARE`, `INDUSTRIAL`, `ENERGY_RESOURCES`, `OTHER`.

**Queries**

| # | Question |
|---|---|
| 01 | Company scorecard — growth, margin, rank |
| 02 | Syensqo vs peer median |
| 03 | Sales by end market (exposure-weighted) |
| 04 | End-market growth and margin |
| 05 | Segment league table |
| 06 | Does specialisation pay? |
| 07 | Capital intensity |
| 08 | Data coverage check |
| 09 | Margin resilience: who defended margin while sales fell |
| 10 | Energy and carbon intensity per euro of sales and EBITDA |

**Margin-risk model:** 20,000-path Monte Carlo on correlated TTF gas and EUA carbon price shocks (lognormal, Cholesky). For each company:

```
EU gas MWh       = energy TWh × gas share × EU production share
paid allowances  = Scope 1 t CO₂ × (1 − free allocation) × EU production share
EBITDA hit       = (EU gas MWh × ΔTTF + paid allowances × ΔEUA) × (1 − pass-through)
EBITDA-at-risk = 95th-percentile hit as % of EBITDA
```

Inputs as of 10 Dec 2026: TTF €76.70/MWh, EUA €83.37/t, vols 60% / 35%, correlation 0.4. Outputs include a pass-through sensitivity (20 / 50 / 80%) and a deterministic "2026 gas spike" scenario.

---

## How to run

Needs Python 3.10+ only (standard library — no installs).

```bash
# 1. Demo: invented companies, shows the full pipeline working
python chem_growth_radar_pipeline.py --demo

# 2. Write blank input templates to data/
python chem_growth_radar_pipeline.py --template

# 3. Real run on filled-in data
python chem_growth_radar_pipeline.py --data data/

# 4. Tests (validation rules, data-honesty checks, end-to-end run)
python -m unittest discover tests -v
```

Rows that fail validation (missing source link, EBITDA above sales, unknown end-market code, etc.) are logged and skipped, so the log shows exactly what to fix.

Results land in `output/`, including `dashboard_data.json`. Then:

```bash
python dashboard/build_dashboard.py   # -> site/index.html (deployed to GitHub Pages on every push)
```

A Power BI version can be rebuilt from `dashboard/powerbi/` (star-schema CSVs + DAX guide).

---

## Data rules

1. **Every real figure is copied from a company report** and carries a `source_url`; non-EUR figures are stored as reported and converted in code.
2. **No invented numbers under real company names.** Demo mode uses fictional *DemoCo A/B/C* only.
3. **EBITDA definitions differ** between companies (underlying, adjusted, before special items). Each is logged in `docs/data_dictionary.md` and treated as a comparability caveat.
4. **Estimates are labelled.** End-market splits are company-reported for Syensqo and analyst-mapped (`basis = ESTIMATE`) for the other nine; cost-driver assumptions are listed in `docs/methodology.md` and tested with sensitivities.

---

## Repo layout

```
GrowthRadar/
├── chem_growth_radar_pipeline.py   # the pipeline
├── data/                           # input CSVs (real, sourced; templates hold the Syensqo seed)
├── output/                         # query + model results (generated, not committed)
├── sql/                            # standalone copies of the 8 queries
├── tests/                          # unit + end-to-end tests
├── docs/                           # data dictionary, clean log, 10-week project plan
├── dashboard/                      # web dashboard template + build script, Power BI pack
└── memo/                           # findings per query, memo summary
```

---

## Deliverables

- [x] SQL database of segment results and end-market exposure (10 companies, FY2024–25)
- [x] Margin-risk model with pass-through sensitivity (20 / 50 / 80%)
- [x] Interactive dashboard — scorecard, end-market radar, cost exposure with what-if sliders, Syensqo deep dive (+ Power BI pack)
- [x] Strategy memo: *what this means for Syensqo*

---

## Author

**Christos Katsampas** — BSc Business Administration (Information Systems & Decision-Making Science), University of West Attica.
Portfolio: [ckatsambas.github.io](https://ckatsambas.github.io/)

*Independent student project. Not affiliated with or endorsed by any company named. Not investment advice.*
