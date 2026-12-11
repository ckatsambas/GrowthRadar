-- Sales by end market across the peer set (exposure-weighted)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
WITH e AS (  -- normalise so each segment's shares sum to exactly 100%
    SELECT *, share_pct / sum(share_pct) OVER (PARTITION BY segment_id) AS w FROM end_market_exposure
)
SELECT e.end_market, f.fiscal_year,
       round(sum(f.net_sales_eur_m * e.w), 0) AS weighted_sales_eur_m,
       count(DISTINCT s.company_id) AS n_companies,
       round(100.0 * sum(CASE WHEN e.basis = 'REPORTED' THEN f.net_sales_eur_m * e.w ELSE 0 END)
             / sum(f.net_sales_eur_m * e.w), 0) AS pct_from_reported
FROM e
JOIN segments s            ON s.segment_id = e.segment_id
JOIN segment_financials f  ON f.segment_id = e.segment_id
WHERE s.name <> 'GROUP'
GROUP BY e.end_market, f.fiscal_year
ORDER BY f.fiscal_year DESC, weighted_sales_eur_m DESC;
