-- Which company-years are still missing? (method note)
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
WITH years(y) AS (SELECT DISTINCT fiscal_year FROM segment_financials)
SELECT c.name AS company, years.y AS fiscal_year,
       (SELECT count(*) FROM segments s JOIN segment_financials f ON f.segment_id = s.segment_id
         WHERE s.company_id = c.company_id AND f.fiscal_year = years.y) AS segment_rows,
       EXISTS (SELECT 1 FROM cost_drivers d WHERE d.company_id = c.company_id
                AND d.fiscal_year = years.y) AS has_cost_drivers
FROM companies c CROSS JOIN years
ORDER BY segment_rows, c.name;
