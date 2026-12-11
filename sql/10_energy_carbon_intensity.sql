-- How energy- and carbon-intensive is each euro of sales and EBITDA?
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
SELECT c.name AS company, c.business_model, d.fiscal_year,
       round(d.energy_twh * 1e6 / f.net_sales_eur_m, 0)       AS mwh_per_eur_m_sales,
       round(d.scope12_mt_co2 * 1e6 / f.adj_ebitda_eur_m, 0)  AS t_co2_per_eur_m_ebitda,
       d.eu_production_share_pct
FROM cost_drivers d
JOIN companies c ON c.company_id = d.company_id
JOIN segments s  ON s.company_id = c.company_id AND s.name = 'GROUP'
JOIN segment_financials f ON f.segment_id = s.segment_id AND f.fiscal_year = d.fiscal_year
ORDER BY t_co2_per_eur_m_ebitda DESC;
