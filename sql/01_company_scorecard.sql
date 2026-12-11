-- Sales, EBITDA margin and growth per company, latest two years
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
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
ORDER BY fiscal_year DESC, margin_rank;
