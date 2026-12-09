"""Pure tests for logic/season_totals (no site): recorded picks win, the typed total is kept beside them.

Run: env/bin/python -m unittest upande_production.production.tests.test_season_totals_pure"""

import unittest
from unittest import mock

import frappe

from upande_production.production.logic import season_totals as st

RATE = (150, 1200)


def pick(unit, day, kg, **kw):
	return {"unit": unit, "harvest_date": day, "qty": kg, **kw}


class TestPickingRule(unittest.TestCase):
	def test_picks_then_typed_then_nothing(self):
		self.assertEqual(st.picking_rule(68300, 59300), (68300, "picks"))
		self.assertEqual(st.picking_rule(0, 59300), (59300, "typed"))
		self.assertEqual(st.picking_rule(None, None), (0.0, None))


class TestTypedEntries(unittest.TestCase):
	def test_period_totals_only(self):
		rows = [pick("U1", "2025-09-08", 41300, harvest_to="2025-10-27", flowering_season="Late", name="H1"),
				pick("U1", "2026-05-13", 5000)]  # a pick is not typed
		self.assertEqual(st.typed_from_harvests(rows), [{"unit": "U1", "year": 2025, "part": "Late", "kg": 41300,
			"source": st.SOURCE_PERIOD_TOTAL, "record": "H1"}])

	def test_cycles_date_by_last_harvest(self):
		cycles = [{"name": "C1", "unit": "U1", "last_season_yield_kg": 33334.5, "last_harvest_date": "2026-09-21"},
				  {"name": "C2", "unit": "U1", "last_season_yield_kg": 374, "last_harvest_date": None},
				  {"name": "C3", "unit": "U1", "last_season_yield_kg": 0}]
		out = st.typed_from_cycles(cycles)
		self.assertEqual([(t["record"], t["year"], t["part"]) for t in out], [("C1", 2026, "Year"), ("C2", 0, "Year")])


class TestDiscrepancies(unittest.TestCase):
	def test_block_b_typed_against_its_picks(self):
		picks = [pick("B", "2026-05-13", 50000, flowering_season="Early"),
				 pick("B", "2026-06-19", 9300, flowering_season="Early"),
				 pick("B", "2026-05-31", 9000, pickers=6, flowering_season="Early")]  # several days in one row
		typed = [{"unit": "B", "year": 2026, "part": "Early", "kg": 59300, "source": "Old yield history", "record": "B-2026-Early"}]
		(row,) = st.discrepancies(picks, typed, plausible_rate=RATE)
		self.assertEqual(row["unit"], "B")
		self.assertEqual(row["season"], "2026 early crop")
		self.assertEqual((row["typed_kg"], row["picks_kg"], row["picks"]), (59300, 68300, 3))
		self.assertEqual((row["used_kg"], row["used_basis"]), (68300, "picks"))
		self.assertEqual((row["diff_kg"], row["diff_pct"]), (9000, 15.2))
		self.assertTrue(row["flagged"])
		self.assertEqual(row["mis_keyed_kg"], 9000)
		self.assertEqual(row["typed_sources"], [{"source": "Old yield history", "record": "B-2026-Early", "kg": 59300}])

	def test_within_tolerance_is_not_flagged(self):
		typed = [{"unit": "U", "year": 2026, "part": "Year", "kg": 1000}]
		(row,) = st.discrepancies([pick("U", "2026-03-01", 1015)], typed)
		self.assertEqual(row["diff_pct"], 1.5)
		self.assertFalse(row["flagged"])
		(row,) = st.discrepancies([pick("U", "2026-03-01", 1015)], typed, tolerance_pct=1)
		self.assertTrue(row["flagged"])

	def test_typed_only_is_the_fallback(self):
		typed = [{"unit": "U", "year": 2025, "part": "Late", "kg": 41300}]
		(row,) = st.discrepancies([pick("U", "2026-05-01", 900)], typed)  # picks of another season
		self.assertEqual((row["picks_kg"], row["used_kg"], row["used_basis"]), (0, 41300, "typed"))
		self.assertIsNone(row["diff_kg"])
		self.assertIsNone(row["diff_pct"])
		self.assertFalse(row["flagged"])

	def test_crop_parts_and_whole_years(self):
		picks = [pick("U", "2026-05-01", 100, flowering_season="Early"),
				 pick("U", "2026-09-01", 300, flowering_season="Late"),
				 pick("U", "2026-06-01", 50)]  # unlabelled: any crop of the year
		typed = [{"unit": "U", "year": 2026, "part": "Early", "kg": 150},
				 {"unit": "U", "year": 2026, "part": "Year", "kg": 200, "source": "Cycle setup"},
				 {"unit": "U", "year": 2026, "part": "Year", "kg": 250, "source": "Cycle setup"}]  # two cycles add up
		rows = {r["season_part"]: r for r in st.discrepancies(picks, typed)}
		self.assertEqual((rows["Early"]["picks_kg"], rows["Early"]["flagged"]), (150, False))
		self.assertEqual((rows["Year"]["typed_kg"], rows["Year"]["picks_kg"], rows["Year"]["diff_kg"]), (450, 450, 0))
		self.assertEqual(len(rows["Year"]["typed_sources"]), 2)

	def test_undated_typed_has_nothing_to_compare(self):
		(row,) = st.discrepancies([pick("U", "2026-05-01", 900)], [{"unit": "U", "year": 0, "part": "Year", "kg": 374}])
		self.assertEqual((row["year"], row["season"], row["picks_kg"], row["used_basis"]), (None, "Season not dated", 0, "typed"))

	def test_flagged_first_and_period_totals_are_not_picks(self):
		picks = [pick("A", "2026-05-01", 100), pick("Z", "2026-05-01", 200),
				 pick("Z", "2026-01-01", 999, harvest_to="2026-12-31")]  # a typed row passed in with the picks
		typed = [{"unit": "A", "year": 2026, "part": "Year", "kg": 100}, {"unit": "Z", "year": 2026, "part": "Year", "kg": 100}]
		rows = st.discrepancies(picks, typed)
		self.assertEqual([(r["unit"], r["picks_kg"], r["flagged"]) for r in rows], [("Z", 200, True), ("A", 100, False)])
		self.assertEqual(st.summary(rows)["flagged"], 1)
		self.assertEqual(st.summary(rows)["tolerance_pct"], st.TOLERANCE_PCT)


class TestApiShape(unittest.TestCase):
	"""rows_for_units / summary over stubbed reads: the payload season_discrepancies and get_unit return."""

	def test_payload(self):
		harvests = [
			frappe._dict(name="H1", unit="B", harvest_date="2026-05-13", qty=59300, uom="Kg", flowering_season="Early"),
			frappe._dict(name="H2", unit="B", harvest_date="2026-05-31", qty=9000, uom="Kg", flowering_season="Early",
				pickers=6),
			frappe._dict(name="H3", unit="B", harvest_date="2026-06-02", qty=40, uom="Crate"),  # not kilograms
			frappe._dict(name="H4", unit="B", harvest_date="2025-09-08", harvest_to="2025-10-27", qty=41300, uom="Kg",
				flowering_season="Late"),
		]
		cycles = [frappe._dict(name="C1", unit="B", last_season_yield_kg=500, last_harvest_date=None)]
		units = [frappe._dict(name="B", unit_name="Block B", crop="Avocado", farm="Mutara", status="Retired")]
		old = [{"unit": "B", "year": 2026, "part": "Early", "kg": 59300, "source": st.SOURCE_OLD_HISTORY, "record": "B-2026-Early"},
			   {"unit": "Z", "year": 2026, "part": "Early", "kg": 1, "source": st.SOURCE_OLD_HISTORY, "record": "Z"}]
		reads = {"Production Harvest": harvests, "Production Crop Cycle": cycles, "Production Unit": units}
		with mock.patch.object(st.frappe, "get_all", side_effect=lambda dt, **kw: reads[dt]), \
				mock.patch("upande_production.patches.retire_avocado_doctypes.typed_history_left", return_value=old), \
				mock.patch.object(st, "_plausible_rate", return_value=RATE):
			out = st.summary(st.rows_for_units(["B"]))
		self.assertEqual(set(out), {"tolerance_pct", "rows", "flagged", "typed_only"})
		self.assertEqual((out["flagged"], out["typed_only"]), (1, 2))
		first = out["rows"][0]
		self.assertEqual(set(first), {"unit", "unit_name", "crop", "farm", "status", "year", "season_part", "season",
			"typed_kg", "typed_sources", "picks_kg", "picks", "mis_keyed_kg", "used_kg", "used_basis", "diff_kg",
			"diff_pct", "flagged"})
		self.assertEqual((first["unit_name"], first["typed_kg"], first["picks_kg"], first["mis_keyed_kg"], first["flagged"]),
			("Block B", 59300, 68300, 9000, True))
		self.assertEqual(sorted(r["season"] for r in out["rows"]),
			["2025 late crop", "2026 early crop", "Season not dated"])
		self.assertEqual(st.rows_for_units([]), [])


if __name__ == "__main__":
	unittest.main()
