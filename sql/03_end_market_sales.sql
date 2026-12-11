-- Sales by end market across the peer set (exposure-weighted)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
SELECT e.end_market, f.fiscal_year,
       round(sum(f.net_sales_eur_m * e.share_pct / 100.0), 0) AS weighted_sales_eur_m,
       count(DISTINCT s.company_id) AS n_companies
FROM end_market_exposure e
JOIN segments s            ON s.segment_id = e.segment_id
JOIN segment_financials f  ON f.segment_id = e.segment_id
WHERE s.name <> 'GROUP'
GROUP BY e.end_market, f.fiscal_year
ORDER BY f.fiscal_year DESC, weighted_sales_eur_m DESC;
