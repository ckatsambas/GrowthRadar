-- Which end markets grow and earn the best margins? (radar input)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
WITH e AS (
    SELECT *, share_pct / sum(share_pct) OVER (PARTITION BY segment_id) AS w FROM end_market_exposure
), em AS (
    SELECT e.end_market, f.fiscal_year,
           sum(f.net_sales_eur_m  * e.w) AS sales,
           sum(f.adj_ebitda_eur_m * e.w) AS ebitda
    FROM e
    JOIN segment_financials f ON f.segment_id = e.segment_id
    JOIN segments s           ON s.segment_id = e.segment_id
    WHERE s.name <> 'GROUP' AND f.adj_ebitda_eur_m IS NOT NULL
    GROUP BY e.end_market, f.fiscal_year
), g AS (
    SELECT *, LAG(sales) OVER (PARTITION BY end_market ORDER BY fiscal_year) AS prev_sales
    FROM em
)
SELECT end_market, fiscal_year, round(sales, 0) AS sales_eur_m,
       round(100.0 * ebitda / sales, 1)            AS implied_margin_pct,
       round(100.0 * (sales / prev_sales - 1), 1)  AS growth_pct
FROM g WHERE prev_sales IS NOT NULL
ORDER BY growth_pct DESC;
