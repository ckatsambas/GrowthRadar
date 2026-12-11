# Clean log

Every judgement call on the data: date, company, what changed, why.

| Date | Company | Change | Reason |
|---|---|---|---|
| 2026-12-11 | Syensqo | Switched GROUP seed from pro forma incl. Oil & Gas (6,140 / 1,210) to continuing ops excl. Oil & Gas (5,762 / 1,187) | Segment tables are reported excl. Oil & Gas; group and segments must share a basis. Oil & Gas divested Jan 2026. |
| 2026-12-11 | Syensqo | Capex 563 (2025) / 671 (2024) taken from the financial report reconciliation, not the €550m cash-flow figure | Only source giving both years on the same definition |
| 2026-12-11 | Syensqo | End-market shares kept as printed (Materials sums to 102%) | Rounding in the source; SQL normalises per segment |
| 2026-12-11 | Clariant, Croda | Stored in reported currency with a `currency` column; pipeline converts with ECB annual averages | Keeps every CSV number identical to its source |
| 2026-12-11 | Croda | Segment EBITDA left blank | Croda reports adjusted operating profit by segment, not EBITDA |
| 2026-12-11 | Wacker | Used reported EBITDA (426.7) | Segment note gives no adjusted figure; caveat in data dictionary |
| 2026-12-11 | Evonik | Infrastructure and Other split into two segments | Both reported separately in the Financials Q4 2025 file |
| 2026-12-11 | Umicore | Corporate (EBITDA −62 / −86) not loaded as a segment | No revenue line; already inside GROUP |
| 2026-12-11 | BASF | Capex left blank | Source gives "investments incl. acquisitions", a different measure |
| 2026-12-11 | All | Cost-driver column renamed `scope1_mt_co2` → `scope12_mt_co2` | Scope 1+2 is the consistently reported metric and Scope 2 carries carbon through power prices |
| 2026-12-11 | Solvay, Clariant | `energy_twh` left blank → excluded from margin model | No absolute energy figure in sources reached; not estimated to avoid inventing the most important model input |
| 2026-12-11 | Wacker | `energy_twh` = 2024 value (8.44 TWh) | 2025 figure not reached |
