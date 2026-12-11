# Methodology and assumptions

This note explains every judgement in the dataset and model, so a reader can disagree with a specific assumption instead of the whole analysis.

## 1. Data sources and hierarchy

| Priority | Source type | Used for |
|---|---|---|
| 1 | Company results release / annual report / financial report | All sales, EBITDA, capex, Syensqo end-market split, BASF energy |
| 2 | Company sustainability report or webpage | Scope 1+2 CO₂, energy |
| 3 | Reputable aggregator quoting the company report (Tracenable, SustainabilityReports, CSRD summaries) | Energy for Syensqo, Arkema, Lanxess, Umicore, Croda; Syensqo CO₂ (2024) |
| 4 | Analyst estimate (labelled `ESTIMATE` or `est` in the data) | End-market mapping for 9 companies; gas share, free allocation, EU production share, pass-through |

Every row carries a `source_url`. Tier-3 and tier-4 values are named in the `notes` / `basis` columns.

## 2. Financials (Week 2)

- **Years:** FY2024 and FY2025. FY2024 is taken from the FY2025 report wherever it was restated (BASF, Umicore, Syensqo).
- **Syensqo basis:** continuing operations **excluding Oil & Gas** (divested Jan 2026), so group and segment rows are on the same basis. The pro forma figures incl. Oil & Gas (sales €6,140m, EBITDA €1,210m) are noted in the memo.
- **Currency:** Clariant (CHF) and Croda (GBP) are stored exactly as reported and converted inside the pipeline with ECB annual-average reference rates (`data/fx_rates.csv`): CHF 0.9526 (2024) / 0.9370 (2025), GBP 0.84662 / 0.85687 per EUR. Reported-currency growth therefore includes translation effects.
- **EBITDA definitions differ** (see data dictionary). Wacker is the main caveat: its segment note gives only reported EBITDA, which includes €102.6m of 2025 restructuring; excluding it, Wacker's 2025 margin would be ~9.6% instead of 7.8%.
- **Croda segments** report operating profit, not EBITDA, so Croda segment rows carry sales only.

## 3. End-market exposure (Week 3)

- **Syensqo:** company-reported split by segment (FY2025 financial report). Its eight categories are mapped to the shared codes (Aerospace → AEROSPACE_DEFENCE; Consumer goods, Healthcare & HPC → CONSUMER_CARE; Building & Others → CONSTRUCTION; Resources & Environment → ENERGY_RESOURCES; etc.). Reported shares are rounded (Materials sums to 102%), so the SQL normalises each segment to 100%.
- **Other nine companies:** most disclose end markets only qualitatively, as bands (BASF) or not at all by segment. Each reported segment was mapped to 1–7 end-market codes from the company's own description of that segment. These rows are labelled `ESTIMATE`; treat each share as ±10 pp.
- Query 03 reports `pct_from_reported`, so the reader always sees how much of a number rests on estimates.
- End-market **growth** in query 04 applies FY2025 mix to both years, so it measures how the segments serving each market performed, not market growth itself.

## 4. Cost drivers (Week 3)

| Field | Approach |
|---|---|
| `energy_twh` | Reported total energy consumption. Wacker uses 2024 (2025 not reached). Missing for Solvay and Clariant → excluded from the model. |
| `gas_share_pct` | Reported for BASF (36.3 of 74.3 TWh). Arkema = fossil share 70% (upper bound). Wacker 35% (63% of its energy is electricity-based). Others: 50% default estimate. |
| `scope12_mt_co2` | Scope 1+2. Scope 2 is included because electricity prices carry the carbon price. |
| `free_allocation_pct` | 60% for all companies (estimate). EU ETS free allocation for chemicals is benchmark-based and phases down with CBAM from 2026; site-level registry matching was out of scope. Range to test: 40–80%. |
| `eu_production_share_pct` | Europe sales share as a proxy where reported (Syensqo 25%, Arkema 33%, Wacker 40%, BASF 41%); otherwise an estimate. Production share is usually higher than sales share for European groups, so the proxy may understate exposure. |
| `pass_through_pct` | 50% base for everyone, deliberately uniform so the model does not assume the answer (that specialties pass costs on better). Sensitivity at 20 / 50 / 80%. |

## 5. Margin-risk model (Week 5)

- **Prices (as of 10 Dec 2026):** TTF front-month €76.70/MWh; EUA €83.37/t (EEX auction, 8 Dec 2026).
- **Volatility and correlation (assumptions):** TTF 60%, EUA 35%, correlation 0.40. TTF traded between roughly €30 and €104/MWh during 2026, so 60% is conservative rather than extreme.
- **Process:** 20,000 correlated lognormal one-year price paths (2×2 Cholesky), mean-preserving. Hit = (EU gas MWh × ΔTTF + paid CO₂ t × ΔEUA) × (1 − pass-through).
- **Output:** EBITDA-at-risk = P95 hit / FY2025 EBITDA. Mean hit ≈ 0 by construction (the shocks are centred on today's price).
- **Deterministic scenario — the 2026 gas spike:** ΔTTF = +€46.7/MWh (from ~€30 a year earlier) and ΔEUA = −€1.4/t, at each company's pass-through.
- **What the model ignores:** hedging (it shows unhedged exposure), demand effects of high prices, power-price spill-over beyond carbon, and non-EU energy costs.

## 6. Known limitations

1. End-market splits are estimated for 9 of 10 companies.
2. Two years cannot show cyclicality or margin stability; FY2023 would add a third point but several companies changed segments in 2023–25.
3. Energy and CO₂ data for some companies come from aggregators quoting the reports (tier 3).
4. EBITDA definitions differ; differences under ~1 pp should not be over-read.
