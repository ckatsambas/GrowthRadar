-- Does specialisation pay? Margin and growth by business model
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
SELECT business_model, fiscal_year, count(DISTINCT company) AS n_companies,
       round(avg(ebitda_margin_pct), 1) AS avg_margin_pct,
       round(min(ebitda_margin_pct), 1) AS min_margin_pct,
       round(max(ebitda_margin_pct), 1) AS max_margin_pct
FROM v_segment_years WHERE segment = 'GROUP'
GROUP BY business_model, fiscal_year
ORDER BY fiscal_year DESC, avg_margin_pct DESC;
