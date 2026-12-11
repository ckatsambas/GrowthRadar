-- Who protected margin while sales fell? (operating leverage, own query)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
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
ORDER BY segment = 'GROUP' DESC, margin_change_pp DESC;
