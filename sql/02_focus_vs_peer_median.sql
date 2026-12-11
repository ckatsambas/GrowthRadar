-- Is the focus company above or below the peer median margin?
-- Runs against chem_radar.db (built by chem_growth_radar_pipeline.py)
WITH latest AS (
    SELECT company, is_focus, ebitda_margin_pct,
           ROW_NUMBER() OVER (PARTITION BY company ORDER BY fiscal_year DESC) AS rn
    FROM v_segment_years WHERE segment = 'GROUP' AND ebitda_margin_pct IS NOT NULL
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (ORDER BY ebitda_margin_pct) AS pos,
              COUNT(*) OVER () AS n
    FROM latest WHERE rn = 1
), median AS (
    SELECT avg(ebitda_margin_pct) AS peer_median FROM ranked
    WHERE pos IN ((n + 1) / 2, (n + 2) / 2)
)
SELECT r.company, r.ebitda_margin_pct, m.peer_median,
       round(r.ebitda_margin_pct - m.peer_median, 1) AS gap_pp, r.is_focus
FROM ranked r CROSS JOIN median m
ORDER BY r.ebitda_margin_pct DESC;
