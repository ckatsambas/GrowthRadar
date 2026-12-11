-- Where is capex going relative to sales? (capital allocation)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
SELECT company, segment, fiscal_year,
       round(100.0 * capex_eur_m / NULLIF(net_sales_eur_m, 0), 1) AS capex_to_sales_pct,
       ebitda_margin_pct
FROM v_segment_years WHERE capex_eur_m IS NOT NULL
ORDER BY fiscal_year DESC, capex_to_sales_pct DESC;
