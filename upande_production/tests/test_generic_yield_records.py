# The pure pieces that read the yield maths' rows off the generic doctypes (Production Harvest, Yield Sample,
# Dry Matter Test, Sampling Record, Crop Forecast, Budget), and the pure helpers of the patch that copied the old
# avocado records into them. No site needed.
#
# Run: env/bin/python -m unittest upande_production.tests.test_generic_yield_records

import unittest
from datetime import date

from upande_production.api.avocadoapi import (
	dm_readings, forecast_weeks, harvest_row, history_from_harvests, mis_keyed, part_of_entry, ripening_trials, season_part,
)
from upande_production.patches.retire_avocado_doctypes import (
	count_sample, dry_matter, keep_share, monday, ref, test_date, visits,
)
from upande_production.patches.silage_cycle_field_crop import _key, match
from upande_production.production.logic.production_budget import distribution, month_dates


class TestSeasonPart(unittest.TestCase):
	def test_names(self):
		self.assertEqual(season_part(None), "Year")
		self.assertEqual(season_part(""), "Year")
		self.assertEqual(season_part("early"), "Early")
		self.assertEqual(season_part("Late"), "Late")
		self.assertEqual(season_part("Main"), "Early")
		self.assertEqual(season_part("2026 late flowering"), "Late")
		self.assertEqual(part_of_entry(None), "Whole Season")
		self.assertEqual(part_of_entry("Late"), "Late")


class TestHistory(unittest.TestCase):
	def test_picks_and_period_totals(self):
		rows = [
			{"block": "A", "harvest_date": "2026-03-02", "qty": 100, "flowering_season": "Early"},
			{"block": "A", "harvest_date": "2026-03-20", "qty": 50, "flowering_season": "Early"},
			{"block": "A", "harvest_date": "2025-09-01", "harvest_to": "2025-10-30", "qty": 400,
			 "plants_harvested": 80, "flowering_season": "Late"},
			{"block": "A", "harvest_date": "2024-01-01", "harvest_to": "2024-12-31", "qty": 900, "plants_harvested": 90},
			{"block": "B", "harvest_date": "2026-03-02", "qty": 0},  # nothing delivered: left out
		]
		out = history_from_harvests(rows)
		self.assertEqual([(h["year"], h["season_part"]) for h in out], [(2024, "Year"), (2025, "Late"), (2026, "Early")])
		year, late, early = out
		self.assertEqual(year["kg_harvested"], 900)
		self.assertIsNone(year["harvest_start"])  # a year not split into crops has no window
		self.assertEqual(year["trees"], 90)
		self.assertEqual((late["harvest_start"], late["harvest_end"], late["trees"]), ("2025-09-01", "2025-10-30", 80))
		self.assertEqual(early["kg_harvested"], 150)
		self.assertEqual((early["harvest_start"], early["harvest_end"]), ("2026-03-02", "2026-03-20"))
		self.assertIsNone(early["trees"])  # picks only

	def test_picks_win_over_a_typed_total_of_the_same_season(self):
		rows = [
			{"block": "B", "harvest_date": "2026-05-13", "qty": 59300 - 9000, "flowering_season": "Early"},
			{"block": "B", "harvest_date": "2026-05-31", "qty": 9000, "pickers": 6, "flowering_season": "Early"},
			{"block": "B", "harvest_date": "2026-05-13", "harvest_to": "2026-06-19", "qty": 59300,
			 "plants_harvested": 832, "flowering_season": "Early"},
			{"block": "B", "harvest_date": "2025-09-08", "harvest_to": "2025-10-27", "qty": 41300, "flowering_season": "Late"},
		]
		late, early = history_from_harvests(rows, (150, 1200))
		self.assertEqual((early["kg_harvested"], early["basis"], early["typed_kg"]), (59300, "picks", 59300))
		self.assertEqual(early["mis_keyed_kg"], 9000)  # still delivered, only reported
		self.assertEqual((early["harvest_start"], early["harvest_end"]), ("2026-05-13", "2026-05-31"))  # the picks' window
		self.assertEqual(early["trees"], 832)
		self.assertEqual((late["kg_harvested"], late["basis"]), (41300, "typed"))  # no picks: the typed total
		self.assertEqual((late["harvest_start"], late["harvest_end"]), ("2025-09-08", "2025-10-27"))

	def test_a_mis_keyed_pick_is_still_delivered(self):
		rate = (150, 1200)
		pick = {"block": "A", "harvest_date": "2026-07-11", "qty": 9000, "pickers": 6}  # 1,500 kg a picker: several days
		self.assertTrue(mis_keyed(pick, rate))
		self.assertFalse(mis_keyed(dict(pick, pickers=10), rate))
		self.assertFalse(mis_keyed(dict(pick, pickers=0), rate))  # no picker count: cannot be judged
		self.assertFalse(mis_keyed(dict(pick, harvest_batch="HB-1"), rate))  # scanned crates
		self.assertFalse(mis_keyed(dict(pick, harvest_to="2026-07-20"), rate))  # a period total
		self.assertFalse(mis_keyed(pick, None))
		ok = {"block": "A", "harvest_date": "2026-07-01", "qty": 600, "pickers": 1}
		# a recorded pick is the truth: it is delivered; the labour maths alone leaves it out
		self.assertEqual([(h["kg_harvested"], h["mis_keyed_kg"]) for h in history_from_harvests([pick, ok], rate)],
			[(9600, 9000)])
		self.assertEqual([(h["kg_harvested"], h["mis_keyed_kg"]) for h in history_from_harvests([pick, ok])], [(9600, 0)])

	def test_harvest_row(self):
		r = harvest_row({"name": "PH-1", "harvest_date": "2026-03-02", "qty": 120, "plants_harvested": 40,
						 "pickers": 6, "containers": 7, "harvest_batch": "HB-9"}, "A", "Farm",
						{"grade_1_kg": 100, "grade_2_kg": 15, "reject_kg": 5})
		self.assertEqual((r.orchard_block, r.total_kg, r.trees_harvested, r.pickers_count, r.bins_harvested),
						 ("A", 120, 40, 6, 7))
		self.assertEqual((r.grade_1_kg, r.grade_2_kg, r.reject_kg), (100, 15, 5))
		self.assertEqual(r.client_ref, "harvest-batch:HB-9")
		self.assertIsNone(harvest_row({"qty": 1}, "A").client_ref)


class TestDryMatter(unittest.TestCase):
	def test_block_and_cohort_readings(self):
		tests = [
			{"block": "B1", "date": "2026-02-02", "dm": 22, "group": False},
			{"block": "B1", "date": "2026-02-02", "dm": 24, "group": False},
			{"block": "G", "date": "2026-02-02", "dm": 20, "group": True},
			{"block": "B1", "date": "2026-02-09", "dm": 0, "group": False},  # no reading: skipped
		]
		out = dm_readings(tests, {"G": ["B1", "B2"]}, {}, 21)
		by = {(r.orchard_block, r.measured_on): r for r in out}
		self.assertEqual(len(out), 2)
		self.assertEqual(by[("B1", "block")].avg_dry_matter_pct, 23)  # one visit: the mean of its tests
		self.assertEqual(by[("B2", "cohort")].avg_dry_matter_pct, 20)  # B1 keeps its own reading that day
		self.assertIn("G", by[("B2", "cohort")].cohort)


class TestRipening(unittest.TestCase):
	def test_trials_per_size(self):
		out = ripening_trials([{"date": "2026-03-01", "samples": [
			{"label": "18", "value": 8}, {"label": "18", "value": 10}, {"label": "18", "value": 0},
			{"label": "20", "value": 0}]}])
		by = {t["size_class"]: t for t in out}
		self.assertEqual((by["18"]["fruit_harvested"], by["18"]["fruit_ripe"], by["18"]["avg_days_to_ripen"]), (3, 2, 9.0))
		self.assertEqual((by["20"]["fruit_ripe"], by["20"]["avg_days_to_ripen"]), (0, 0))


class TestForecastWeeks(unittest.TestCase):
	def test_scaled_and_even(self):
		self.assertEqual(forecast_weeks(300, [("2026-03-02", 1), ("2026-03-09", 2)]),
						 [(date(2026, 3, 2), 100.0), (date(2026, 3, 9), 200.0)])
		self.assertEqual(forecast_weeks(100, [("2026-03-02", 0), ("2026-03-09", 0)]),
						 [(date(2026, 3, 2), 50.0), (date(2026, 3, 9), 50.0)])
		self.assertEqual(forecast_weeks(100, []), [])


class TestBudgetQuantities(unittest.TestCase):
	def test_month_dates(self):
		self.assertEqual(month_dates(2026, [{"month": "march", "qty": 5}, {"month": "January", "qty": 1},
											{"month": "March", "qty": 2}]),
						 [(date(2026, 1, 1), "January", 1.0), (date(2026, 3, 1), "March", 7.0)])
		with self.assertRaises(ValueError):
			month_dates(2026, [{"month": "Smarch", "qty": 1}])

	def test_distribution_adds_up(self):
		rows = [{"start_date": f"2026-{m:02d}-01"} for m in range(1, 13)]
		total = distribution(rows, {(2026, 1): 1, (2026, 2): 1, (2026, 3): 1}, 10)
		self.assertEqual(total, 30)
		self.assertAlmostEqual(sum(r["amount"] for r in rows), 30)
		self.assertAlmostEqual(sum(r["percent"] for r in rows), 100)
		self.assertEqual([r["production_qty"] for r in rows[:4]], [1, 1, 1, 0])
		self.assertEqual(rows[5]["amount"], 0)


class TestPatchHelpers(unittest.TestCase):
	def test_ref(self):
		self.assertEqual(ref("Avocado Fruit Count", "FC-1"), "Avocado Fruit Count: FC-1")
		self.assertEqual(len(ref("X", "y" * 300)), 140)

	def test_count_sample_puts_the_drop_back(self):
		self.assertAlmostEqual(keep_share(95), 0.1)  # clamped at 90%
		s = count_sample({"trees_counted": 10, "est_kg_per_tree": 40, "drop_pct": 20, "fruit_per_tree": 200})
		self.assertEqual(s["sampled_yield"], 500)  # 40 / 0.8 = 50 kg a tree before the drop, on 10 trees
		self.assertEqual((s["avg_piece_weight_g"], s["expected_loss_pct"]), (250, 20))
		s = count_sample({"trees_counted": 2, "fruit_per_tree": 100, "avg_fruit_weight_g": 200})
		self.assertEqual(s["sampled_yield"], 40)
		self.assertIsNone(count_sample({"trees_counted": 5}))

	def test_dry_matter(self):
		self.assertEqual(dry_matter({"dry_matter_pct": 23.456}), 23.46)
		self.assertEqual(dry_matter({"moisture_pct": 0.75}), 25)
		self.assertEqual(dry_matter({"moisture_pct": 76}), 24)
		self.assertEqual(dry_matter({"moisture_pct": 22}), 22)  # a dry matter figure typed in the moisture column
		self.assertEqual(dry_matter({}), 0)

	def test_dates_and_visits(self):
		self.assertEqual(test_date({"test_date": "2026-02-03"}), date(2026, 2, 3))
		self.assertEqual(test_date({"week_number": 6, "creation": "2026-02-10 08:00:00"}), date(2026, 2, 2))
		self.assertIsNone(test_date({"creation": "2026-02-10"}))
		self.assertEqual(monday("2026-02-05"), date(2026, 2, 2))
		tests = [{"name": "T2", "test_date": "2026-02-03", "u": "A"}, {"name": "T1", "test_date": "2026-02-03", "u": "A"},
				 {"name": "T3", "test_date": "2026-02-03", "u": None}]
		v = visits(tests, lambda t: t["u"])
		self.assertEqual([t["name"] for t in v[("A", date(2026, 2, 3))]], ["T1", "T2"])
		self.assertEqual([t["name"] for t in v[None]], ["T3"])

	def test_silage_crop_match(self):
		crops = {_key("Silage Maize"): "PFC-1", _key("PFC-1"): "PFC-1"}
		self.assertEqual(match("silage  maize", crops), "PFC-1")
		self.assertEqual(match("PFC-1", crops), "PFC-1")
		self.assertIsNone(match("Other", crops))


if __name__ == "__main__":
	unittest.main()
