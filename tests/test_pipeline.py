"""Tests for the Growth Radar pipeline. Standard library only.

Run from the repo root:  python -m unittest discover tests -v
"""

import csv
import io
import sqlite3
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import chem_growth_radar_pipeline as p  # noqa: E402

GOOD_FIN = {"company": "Arkema", "segment": "GROUP", "fiscal_year": "2025", "net_sales_eur_m": "9000",
            "adj_ebitda_eur_m": "1400", "capex_eur_m": "600", "scope": "", "source_url": "https://example.com/r"}


class Validation(unittest.TestCase):
    def test_good_row_passes(self):
        row, errs = p.validate_fin(GOOD_FIN)
        self.assertEqual(errs, [])
        self.assertEqual(row["fiscal_year"], 2025)

    def test_ebitda_above_sales_rejected(self):
        _, errs = p.validate_fin({**GOOD_FIN, "adj_ebitda_eur_m": "9500"})
        self.assertIn("EBITDA exceeds sales", errs)

    def test_unknown_company_rejected(self):
        _, errs = p.validate_fin({**GOOD_FIN, "company": "Covestro"})
        self.assertTrue(any("not in peer set" in e for e in errs))

    def test_missing_source_rejected(self):
        _, errs = p.validate_fin({**GOOD_FIN, "source_url": "annual report p.12"})
        self.assertIn("source_url must be a link", errs)

    def test_thousands_separator_accepted(self):
        row, errs = p.validate_fin({**GOOD_FIN, "net_sales_eur_m": "9,000"})
        self.assertEqual(errs, [])
        self.assertEqual(row["sales"], 9000.0)

    def test_bad_end_market_rejected(self):
        _, errs = p.validate_exp({"company": "Arkema", "segment": "X", "end_market": "MARS",
                                  "share_pct": "50", "basis_year": "", "source_url": "https://e.com"})
        self.assertTrue(any("end_market" in e for e in errs))

    def test_share_over_100_rejected(self):
        _, errs = p.validate_exp({"company": "Arkema", "segment": "X", "end_market": "INDUSTRIAL",
                                  "share_pct": "120", "basis_year": "", "source_url": "https://e.com"})
        self.assertTrue(any("share_pct" in e for e in errs))


class DataHonesty(unittest.TestCase):
    def test_demo_uses_only_democo_names(self):
        for rows in p.demo_rows():
            for r in rows:
                self.assertTrue(r["company"].startswith("DemoCo"), r["company"])
                self.assertEqual(r["source_url"], "demo:synthetic")

    def test_seed_rows_are_sourced(self):
        for r in p.SEED_FIN:
            self.assertTrue(r["source_url"].startswith("https://"))

    def test_committed_data_has_no_demo_rows(self):
        data = Path(__file__).resolve().parents[1] / "data"
        for f in data.glob("*.csv"):
            with open(f, newline="", encoding="utf-8-sig") as fh:
                for r in csv.DictReader(fh):
                    self.assertFalse(r.get("company", "").startswith("DemoCo"), f"{f.name}: demo row in real data")
                    self.assertFalse(r.get("source_url", "").startswith("demo:"), f"{f.name}: demo source in real data")


class EndToEnd(unittest.TestCase):
    def _run_demo(self, tmp):
        db, out = Path(tmp) / "t.db", Path(tmp) / "out"
        with redirect_stdout(io.StringIO()):
            p.run(*p.demo_rows(), db, out)
        return db, out

    def test_demo_writes_all_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, out = self._run_demo(tmp)
            names = {f.stem for f in out.glob("*.csv")}
            self.assertEqual(names, set(p.QUERIES) | {"margin_risk", "margin_risk_sensitivity"})
            self.assertTrue((out / "dashboard_data.json").exists())

    def test_demo_margins_match_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, _ = self._run_demo(tmp)
            con = sqlite3.connect(db)
            m = dict(con.execute("SELECT company, ebitda_margin_pct FROM v_segment_years "
                                 "WHERE segment='GROUP' AND fiscal_year=2025").fetchall())
            con.close()
            self.assertEqual(m, {"DemoCo A": 20.0, "DemoCo B": 14.0, "DemoCo C": 24.0})

    def test_margin_risk_ordering_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, _ = self._run_demo(tmp)
            con = sqlite3.connect(db)
            r1 = p.simulate_margin_risk(con, n_paths=5000, seed=1)
            r2 = p.simulate_margin_risk(con, n_paths=5000, seed=1)
            con.close()
        self.assertEqual(r1, r2)  # same seed, same answer
        # DemoCo B has the most energy/carbon and lowest pass-through: should be most exposed.
        self.assertEqual(r1[0]["company"], "DemoCo B")
        for r in r1:
            self.assertGreater(r["p95_hit_eur_m"], 0)

    def test_full_pass_through_means_no_risk(self):
        fin, exp, cost = p.demo_rows()
        cost = [{**c, "pass_through_pct": "100"} for c in cost]
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                p.run(fin, exp, cost, Path(tmp) / "t.db", Path(tmp) / "out")
            con = sqlite3.connect(Path(tmp) / "t.db")
            res = p.simulate_margin_risk(con, n_paths=2000)
            con.close()
        self.assertTrue(all(r["p95_hit_eur_m"] == 0 for r in res))

    def test_template_holds_syensqo_seed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with redirect_stdout(io.StringIO()):
                p.write_templates(Path(tmp))
            with open(Path(tmp) / "segment_financials.csv", newline="") as fh:
                rows = list(csv.DictReader(fh))
        self.assertEqual({(r["company"], r["fiscal_year"]) for r in rows},
                         {("Syensqo", "2024"), ("Syensqo", "2025")})


class RealData(unittest.TestCase):
    """Checks on the committed, sourced dataset."""
    DATA = Path(__file__).resolve().parents[1] / "data"

    def _run(self, tmp):
        p.FX.clear()
        p.load_fx(self.DATA / "fx_rates.csv")
        db, out = Path(tmp) / "r.db", Path(tmp) / "out"
        with redirect_stdout(io.StringIO()):
            p.run(p.read_csv(self.DATA / "segment_financials.csv", p.FIN_COLS),
                  p.read_csv(self.DATA / "end_market_exposure.csv", p.EXP_COLS),
                  p.read_csv(self.DATA / "cost_drivers.csv", p.COST_COLS), db, out)
        return sqlite3.connect(db)

    def test_all_rows_load_and_coverage_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = self._run(tmp)
            n_fin = con.execute("SELECT count(*) FROM segment_financials").fetchone()[0]
            covered = con.execute("""SELECT count(DISTINCT s.company_id) FROM segments s
                JOIN segment_financials f USING (segment_id) WHERE s.name='GROUP'
                GROUP BY f.fiscal_year""").fetchall()
            con.close()
        with open(self.DATA / "segment_financials.csv") as fh:
            self.assertEqual(n_fin, sum(1 for _ in fh) - 1)          # no rejected rows
        self.assertTrue(all(c >= 8 for (c,) in covered))           # >= 8/10 per year

    def test_fx_conversion(self):
        p.FX.clear(); p.load_fx(self.DATA / "fx_rates.csv")
        row, errs = p.validate_fin({**GOOD_FIN, "company": "Clariant", "net_sales_eur_m": "3915",
                                    "adj_ebitda_eur_m": "697", "currency": "CHF"})
        self.assertEqual(errs, [])
        self.assertAlmostEqual(row["sales"], 3915 / 0.9370, delta=0.1)

    def test_segments_sum_close_to_group(self):
        """Segment sales should not exceed group sales by more than 2% (no double counting)."""
        with tempfile.TemporaryDirectory() as tmp:
            con = self._run(tmp)
            rows = con.execute("""
                SELECT company, fiscal_year,
                       sum(CASE WHEN segment <> 'GROUP' THEN net_sales_eur_m END),
                       max(CASE WHEN segment = 'GROUP' THEN net_sales_eur_m END)
                FROM v_segment_years GROUP BY company, fiscal_year""").fetchall()
            con.close()
        for company, year, seg, grp in rows:
            self.assertLessEqual(seg, grp * 1.02, f"{company} {year}")

    def test_syensqo_seed_matches_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            con = self._run(tmp)
            r = con.execute("""SELECT net_sales_eur_m, adj_ebitda_eur_m FROM v_segment_years
                WHERE company='Syensqo' AND segment='GROUP' AND fiscal_year=2025""").fetchone()
            con.close()
        self.assertEqual(r, (5762.0, 1187.0))


if __name__ == "__main__":
    unittest.main()
