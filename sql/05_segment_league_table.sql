-- Best and worst segments by margin, with each company's best unit
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
SELECT company, segment, fiscal_year, net_sales_eur_m, ebitda_margin_pct,
       RANK() OVER (PARTITION BY fiscal_year ORDER BY ebitda_margin_pct DESC) AS rank_all,
       RANK() OVER (PARTITION BY company, fiscal_year ORDER BY ebitda_margin_pct DESC) AS rank_in_company
FROM v_segment_years
WHERE segment <> 'GROUP' AND ebitda_margin_pct IS NOT NULL
  AND fiscal_year = (SELECT max(fiscal_year) FROM segment_financials)
ORDER BY rank_all;
