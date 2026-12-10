from datetime import date

from frappe import _dict
from frappe.tests import IntegrationTestCase

from upande_production.production.logic import schedule as S

START = date(2026, 1, 5)


def cyc(no=1):
	return _dict(name="CY", start_date=START, cycle_no=no)


def proto(key=(), cultural=()):
	return _dict(key_activities=[_dict(name=f"k{i}", **r) for i, r in enumerate(key)],
		cultural_activities=[_dict(name=f"c{i}", **r) for i, r in enumerate(cultural)])


def spray(**kw):
	return {"operation": "Spray", "schedule": "Interval", "interval_weeks": 1, "establishment_period_weeks": 0,
		"pre_harvest_interval_days": 0, **kw}


class TestSchedule(IntegrationTestCase):
	def test_key_week_7(self):
		p = proto(key=[{"operation": "Prune", "week": 7, "repeats": "Every cycle"}])
		r = S.due_items(cyc(), p, date(2026, 1, 1), date(2026, 12, 31), None)
		self.assertEqual([(i["due_date"], i["ref"], i["kind"]) for i in r], [(date(2026, 2, 16), "CY:k0:k", "key")])

	def test_first_cycle_only_skipped_in_cycle_2(self):
		p = proto(key=[{"operation": "Plant", "week": 1, "repeats": "First cycle only"}])
		self.assertEqual(len(S.due_items(cyc(1), p, START, date(2026, 3, 1), None)), 1)
		self.assertEqual(S.due_items(cyc(2), p, START, date(2026, 3, 1), None), [])

	def test_interval_after_establishment(self):
		p = proto(cultural=[spray(interval_weeks=2, establishment_period_weeks=3)])
		r = S.due_items(cyc(), p, START, date(2026, 3, 1), None)
		self.assertEqual([i["due_date"] for i in r][:3], [date(2026, 1, 26), date(2026, 2, 9), date(2026, 2, 23)])
		self.assertEqual(r[1]["ref"], "CY:c0:1")

	def test_phi_suppresses_last_spray(self):
		p = proto(cultural=[spray(interval_weeks=1, establishment_period_weeks=3, pre_harvest_interval_days=14)])
		r = S.due_items(cyc(), p, START, date(2026, 3, 15), date(2026, 3, 2))
		dues = [i["due_date"] for i in r]
		self.assertIn(date(2026, 2, 9), dues)
		self.assertFalse([d for d in dues if date(2026, 2, 17) <= d < date(2026, 3, 2)])

	def test_continuous_phi_between_picks(self):
		p = proto(cultural=[spray(interval_weeks=1, pre_harvest_interval_days=3)])
		r = S.due_items(cyc(), p, date(2026, 3, 2), date(2026, 3, 8), date(2026, 3, 2), picks=[date(2026, 3, 2)],
			harvest_interval_weeks=1)
		dues = [i["due_date"] for i in r]
		# weekly from Monday 2026-01-05: 03-02 is a spray day; 03-02 is a pick day (inside PHI)
		self.assertNotIn(date(2026, 3, 2), dues)
		p2 = proto(cultural=[spray(interval_weeks=1, pre_harvest_interval_days=3, establishment_period_weeks=0)])
		self.assertEqual(S.next_pick(date(2026, 3, 4), date(2026, 3, 2), [date(2026, 3, 2)], 1), date(2026, 3, 9))
		self.assertEqual(S.next_pick(date(2026, 3, 7), date(2026, 3, 2), [date(2026, 3, 2)], 1), date(2026, 3, 9))
		# a daily-offset schedule: 5 days before the pick is kept, 2 days before is dropped
		kept = proto(cultural=[spray(interval_weeks=1, pre_harvest_interval_days=3)])
		kept.cultural_activities[0].establishment_period_weeks = 8  # first due 2026-03-02 + 0
		ds = S.due_items(_dict(name="CY", start_date=date(2026, 3, 4), cycle_no=1), kept, date(2026, 3, 4),
			date(2026, 3, 11), date(2026, 3, 2), picks=[date(2026, 3, 2)], harvest_interval_weeks=1)
		self.assertEqual(ds, [])  # first due = start + 8 weeks, outside the window
		ds = S.due_items(_dict(name="CY", start_date=date(2026, 3, 4), cycle_no=1), proto(cultural=[spray(
			interval_weeks=1, pre_harvest_interval_days=3)]), date(2026, 3, 4), date(2026, 3, 11), date(2026, 3, 2),
			picks=[date(2026, 3, 2)], harvest_interval_weeks=1)
		self.assertEqual([i["due_date"] for i in ds], [date(2026, 3, 4), date(2026, 3, 11)])  # 5 days before 03-09 kept

	def test_as_needed_never_generated(self):
		p = proto(cultural=[{"operation": "Spray", "schedule": "As needed", "interval_weeks": 0}])
		self.assertEqual(S.due_items(cyc(), p, START, date(2027, 1, 1), None), [])

	def test_due_items_without_harvest_date(self):
		p = proto(cultural=[spray(interval_weeks=2, establishment_period_weeks=30, pre_harvest_interval_days=14)])
		r = S.due_items(cyc(), p, START, date(2026, 12, 1), None)
		self.assertTrue(r)
		self.assertEqual(S.next_pick(date(2026, 3, 1), None, [], None), None)

	def test_next_pick_imminent_when_overdue_and_no_pick(self):
		hs = date(2026, 3, 2)
		self.assertEqual(S.next_pick(date(2026, 3, 20), hs, [], 0), date(2026, 3, 20))
		self.assertEqual(S.next_pick(date(2026, 3, 20), hs, [], None), date(2026, 3, 20))

	def test_next_pick_once_after_pick_is_none(self):
		hs = date(2026, 3, 2)
		self.assertIsNone(S.next_pick(date(2026, 3, 20), hs, [date(2026, 3, 10)], 0))

	def test_phi_holds_when_harvest_overdue(self):
		p = proto(cultural=[spray(interval_weeks=1, pre_harvest_interval_days=14)])
		r = S.due_items(cyc(), p, date(2026, 3, 2), date(2026, 3, 20), date(2026, 2, 20), picks=[])
		self.assertEqual(r, [])
		r = S.due_items(cyc(), p, date(2026, 3, 2), date(2026, 3, 20), date(2026, 2, 20), picks=[date(2026, 2, 25)])
		self.assertTrue(r)

	def test_occurrences_stop_after_n(self):
		p = proto(cultural=[spray(interval_weeks=1, occurrences=3)])
		r = S.due_items(cyc(), p, START, date(2026, 12, 31), None)
		self.assertEqual([i["ref"] for i in r], ["CY:c0:0", "CY:c0:1", "CY:c0:2"])
		p = proto(cultural=[spray(interval_weeks=1, occurrences=0)])
		self.assertGreater(len(S.due_items(cyc(), p, START, date(2026, 6, 30), None)), 10)

	def test_times_per_week_multiplies_qty_and_notes_the_week(self):
		p = proto(cultural=[spray(interval_weeks=2, times_per_week=3, planned_qty=10, description="Irrigate")])
		r = S.due_items(cyc(), p, START, date(2026, 1, 25), None)
		self.assertEqual([i["due_date"] for i in r], [date(2026, 1, 5), date(2026, 1, 19)])  # one item per due week
		self.assertEqual(r[0]["planned_qty"], 30)
		self.assertEqual(r[0]["times_per_week"], 3)
		self.assertEqual(r[0]["note"], "\u00d73 this week. Irrigate")

	def test_times_per_week_default_empty_and_clamped(self):
		for kw, times in (({}, 1), ({"times_per_week": None}, 1), ({"times_per_week": 0}, 1), ({"times_per_week": 1}, 1),
				({"times_per_week": 9}, 7)):
			r = S.due_items(cyc(), proto(cultural=[spray(planned_qty=4, **kw)]), START, START, None)
			self.assertEqual((r[0]["times_per_week"], r[0]["planned_qty"]), (times, 4 * times), kw)
		r = S.due_items(cyc(), proto(cultural=[spray(description="Walk")]), START, START, None)
		self.assertEqual((r[0]["note"], r[0]["planned_qty"]), ("Walk", None))

	def test_occurrences_count_weeks_not_visits(self):
		p = proto(cultural=[spray(interval_weeks=1, occurrences=2, times_per_week=3)])
		r = S.due_items(cyc(), p, START, date(2026, 12, 31), None)
		self.assertEqual(len(r), 2)

	# -- later cycles (from cutback) and pre-planting weeks ---------------------------------------------

	def test_later_cycle_week_used_from_cycle_2(self):
		# Hypericum: first harvest week 22 from planting, week 20 from cutback in later cycles
		p = proto(key=[{"operation": "Harvest", "week": 22, "later_cycle_week": 20, "repeats": "Every cycle"}])
		end = date(2026, 12, 31)
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(1), p, START, end)], [date(2026, 6, 1)])
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(2), p, START, end)], [date(2026, 5, 18)])
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(3), p, START, end)], [date(2026, 5, 18)])

	def test_no_later_cycle_week_keeps_week(self):
		for later in (None, 0):
			p = proto(key=[{"operation": "Prune", "week": 7, "later_cycle_week": later, "repeats": "Every cycle"}])
			self.assertEqual([i["due_date"] for i in S.due_items(cyc(2), p, START, date(2026, 12, 31))],
				[date(2026, 2, 16)], later)
		old = proto(key=[{"operation": "Prune", "week": 7, "repeats": "Every cycle"}])  # rows without the field
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(2), old, START, date(2026, 12, 31))], [date(2026, 2, 16)])

	def test_first_cycle_only_ignores_later_cycle_week(self):
		p = proto(key=[{"operation": "Plant", "week": 1, "later_cycle_week": 3, "repeats": "First cycle only"}])
		self.assertEqual(S.due_items(cyc(2), p, START, date(2026, 12, 31)), [])

	def test_pre_planting_weeks(self):
		p = proto(key=[{"operation": "Bed making", "week": -2, "repeats": "First cycle only"},
			{"operation": "Side mulch", "week": -1, "repeats": "Every cycle"},
			{"operation": "Poles", "week": 0, "repeats": "Every cycle", "later_cycle_week": 2},
			{"operation": "Plant", "week": 1, "repeats": "First cycle only"}])
		r = S.due_items(cyc(1), p, date(2025, 12, 1), date(2026, 1, 31))
		self.assertEqual([(i["operation"], i["due_date"]) for i in r], [
			("Bed making", date(2025, 12, 15)), ("Side mulch", date(2025, 12, 22)), ("Poles", date(2025, 12, 29)),
			("Plant", START)])
		# a later cycle has no planting: pre-planting rows are skipped unless they give a later-cycle week
		r = S.due_items(cyc(2), p, date(2025, 12, 1), date(2026, 1, 31))
		self.assertEqual([(i["operation"], i["due_date"]) for i in r], [("Poles", date(2026, 1, 12))])

	def test_key_week_helper(self):
		row = {"week": 16, "later_cycle_week": 12, "repeats": "Every cycle"}  # Eryngium
		self.assertEqual((S.key_week(row, 1), S.key_week(row, 2)), (16, 12))
		self.assertEqual(S.key_week({"week": -1, "repeats": "Every cycle"}, 1), -1)
		self.assertIsNone(S.key_week({"week": -1, "repeats": "Every cycle"}, 2))

	def test_cultural_later_establishment_and_occurrences(self):
		row = spray(interval_weeks=1, establishment_period_weeks=4, occurrences=2,
			later_cycle_establishment_weeks=1, later_cycle_occurrences=3)
		end = date(2026, 12, 31)
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(1), proto(cultural=[row]), START, end)],
			[date(2026, 2, 2), date(2026, 2, 9)])
		self.assertEqual([i["due_date"] for i in S.due_items(cyc(2), proto(cultural=[row]), START, end)],
			[date(2026, 1, 12), date(2026, 1, 19), date(2026, 1, 26)])

	def test_cultural_later_timing_blank_is_first_cycle(self):
		row = spray(interval_weeks=1, establishment_period_weeks=4, occurrences=2)
		got = [i["due_date"] for i in S.due_items(cyc(2), proto(cultural=[row]), START, date(2026, 12, 31))]
		self.assertEqual(got, [date(2026, 2, 2), date(2026, 2, 9)])

	def test_cultural_later_fields_each_fall_back(self):
		row = spray(interval_weeks=1, establishment_period_weeks=4, occurrences=2, later_cycle_establishment_weeks=1)
		self.assertEqual(S.cultural_timing(row, 2), (1, 2))  # occurrences: the first cycle's
		row = spray(interval_weeks=1, establishment_period_weeks=4, occurrences=2, later_cycle_occurrences=5)
		self.assertEqual(S.cultural_timing(row, 2), (4, 5))

	def test_cultural_later_timing_flag_allows_zero(self):
		# ticked with both later fields empty: from the cutback week, until the cycle ends
		row = spray(interval_weeks=1, establishment_period_weeks=4, occurrences=2, later_cycle_timing=1)
		got = S.due_items(cyc(2), proto(cultural=[row]), START, date(2026, 6, 30))
		self.assertEqual(got[0]["due_date"], START)
		self.assertGreater(len(got), 10)
		self.assertEqual(S.cultural_timing(row, 1), (4, 2))
		self.assertEqual(S.cultural_timing(row, 2), (0, 0))
