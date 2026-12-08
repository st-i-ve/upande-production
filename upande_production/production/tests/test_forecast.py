"""The forecast generator (logic/forecast.py): each method, the spread per pattern, losses, sample correction,
lock and override, retired units skipped."""

import unittest
from datetime import date, timedelta

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.production.logic import forecast as F

MON = date(2027, 3, 1)  # a Monday


def _cyc(**kw):
	base = {"name": "CYC-T", "unit": "U", "start_date": "2026-01-01", "expected_harvest_start": str(MON),
		"expected_harvest_end": None, "plant_count": 0, "area_ha": 0}
	return frappe._dict({**base, **kw})


class TestSpread(unittest.TestCase):
	def test_once_is_one_or_two_weeks(self):
		self.assertEqual(F.spread(100, F.ONCE, MON, 1), {MON: 100})
		self.assertEqual(F.spread(100, F.ONCE, MON + timedelta(days=3), 3), {MON: 50, MON + timedelta(weeks=1): 50})

	def test_continuous_is_flat_over_the_window(self):
		out = F.spread(120, F.CONTINUOUS, MON, 4)
		self.assertEqual(sorted(out), [MON + timedelta(weeks=i) for i in range(4)])
		self.assertEqual(set(out.values()), {30})

	def test_interval_picks_each_interval(self):
		out = F.spread(90, F.INTERVAL, MON, 9, 3)
		self.assertEqual(sorted(out), [MON, MON + timedelta(weeks=3), MON + timedelta(weeks=6)])
		self.assertEqual(F.spread(90, F.INTERVAL, MON, 4, 52), {MON: 90})  # interval longer than the window

	def test_nothing_to_spread(self):
		self.assertEqual(F.spread(0, F.ONCE, MON), {})
		self.assertEqual(F.spread(10, F.ONCE, None), {})

	def test_cut_weeks_from_flush_table_or_count(self):
		flushes = [{"weeks_after_first_flush": 8, "stems_per_plant": 2}, {"weeks_after_first_flush": 0, "stems_per_plant": 3}]
		self.assertEqual(F.cut_weeks(MON, flushes), [(MON, 3), (MON + timedelta(weeks=8), 2)])
		self.assertEqual(F.cut_weeks(MON, [], 3, 6), [(MON, None), (MON + timedelta(weeks=6), None), (MON + timedelta(weeks=12), None)])

	def test_losses_and_yield_by_age(self):
		self.assertEqual(F.apply_losses(200, 10), 180)
		self.assertEqual(F.apply_losses(200, 150), 0)
		curve = [{"age_years": 0, "kg_per_plant": 0}, {"age_years": 3, "kg_per_plant": 12}, {"age_years": 6, "kg_per_plant": 90}]
		self.assertEqual((F.kg_per_plant_at(curve, 2.9), F.kg_per_plant_at(curve, 4), F.kg_per_plant_at(curve, 12)), (0, 12, 90))


class TestMethodData(unittest.TestCase):
	TREE_V = {"yield_by_age": [{"age_years": 3, "kg_per_plant": 12}]}
	HA_V = {"expected_yield_per_ha": 30000}
	PLANT_V = {"expected_yield_per_plant": 0.5}
	CUT_V = {"flushes": [{"weeks_after_first_flush": 0, "stems_per_plant": 3}]}

	def test_default_follows_the_data(self):
		self.assertEqual(F.default_method({"tree_yield_model": 1}, [self.HA_V]), F.TREE)
		self.assertEqual(F.default_method({"has_flushes": 1}, [self.HA_V]), F.PER_CUT)
		self.assertEqual(F.default_method({}, [self.CUT_V]), F.PER_CUT)
		self.assertEqual(F.default_method({}, [self.PLANT_V, self.HA_V]), F.PER_HA)
		self.assertEqual(F.default_method({}, [self.PLANT_V]), F.PER_PLANT)
		self.assertEqual(F.default_method({}, []), F.MANUAL)

	def test_missing_inputs_say_what_is_missing(self):
		self.assertIn("tree yield model", F.missing_inputs(F.TREE, {}, [self.TREE_V]))
		self.assertIn("yield-by-age", F.missing_inputs(F.TREE, {"tree_yield_model": 1}, [self.HA_V]))
		self.assertIsNone(F.missing_inputs(F.TREE, {"tree_yield_model": 1}, [self.TREE_V]))
		self.assertIn("per ha", F.missing_inputs(F.PER_HA, {}, [self.PLANT_V]))
		self.assertIn("per plant", F.missing_inputs(F.PER_PLANT, {}, [self.HA_V]))
		self.assertIn("flush", F.missing_inputs(F.PER_CUT, {}, [self.HA_V]))
		# stems per cut with the crop's flush count is enough
		self.assertIsNone(F.missing_inputs(F.PER_CUT, {"flushes_per_planting": 4}, [{"stems_per_cut": 2}]))
		self.assertIsNone(F.missing_inputs(F.MANUAL, {}, []))

	def test_variety_override_wins(self):
		self.assertEqual(F.method_for({"forecast_method": F.PER_HA}, {"forecast_method": F.PER_PLANT}, []), F.PER_PLANT)
		self.assertEqual(F.method_for({"forecast_method": F.PER_HA}, {}, []), F.PER_HA)
		self.assertEqual(F.method_for({}, {}, [self.PLANT_V]), F.PER_PLANT)


class TestPlanCycle(unittest.TestCase):
	ON = MON - timedelta(weeks=4)

	def test_per_hectare_once(self):
		v = {"expected_yield_per_ha": 30000, "harvest_pattern": F.ONCE, "harvest_window_weeks": 2}
		p = F.plan_cycle(_cyc(area_ha=2), {}, {"forecast_method": F.PER_HA}, v, [v], on=self.ON)
		self.assertEqual((p["method"], p["total"], p["uom"], p["season"]), (F.PER_HA, 60000, "Kg", 2027))
		self.assertEqual(p["weeks"], {MON: 30000, MON + timedelta(weeks=1): 30000})

	def test_per_plant_continuous_with_losses(self):
		v = {"expected_yield_per_plant": 2, "harvest_pattern": F.CONTINUOUS, "harvest_window_weeks": 4}
		p = F.plan_cycle(_cyc(plant_count=100), {}, {"forecast_method": F.PER_PLANT, "forecast_losses_pct": 10}, v, [v], on=self.ON)
		self.assertEqual(p["total"], 180)
		self.assertEqual(len(p["weeks"]), 4)
		self.assertIn("less 10% losses", p["basis"])

	def test_per_cut_reads_the_flush_table(self):
		v = {"flushes": [{"weeks_after_first_flush": 0, "stems_per_plant": 3}, {"weeks_after_first_flush": 10, "stems_per_plant": 2}]}
		p = F.plan_cycle(_cyc(plant_count=1000), {}, {"forecast_method": F.PER_CUT, "harvest_uom": "Stems"}, v, [v], on=self.ON)
		self.assertEqual(p["weeks"], {MON: 3000, MON + timedelta(weeks=10): 2000})
		self.assertEqual(p["uom"], "Stems")

	def test_per_cut_from_stems_per_cut_and_crop_timing(self):
		v = {"stems_per_cut": 1.5, "total_flushes": 3}
		crop = {"forecast_method": F.PER_CUT, "weeks_between_cuts": 8}
		p = F.plan_cycle(_cyc(plant_count=100), {}, crop, v, [v], on=self.ON)
		self.assertEqual(sorted(p["weeks"]), [MON, MON + timedelta(weeks=8), MON + timedelta(weeks=16)])
		self.assertEqual(p["total"], 450)

	CURVE_V = {"yield_by_age": [{"age_years": 0, "kg_per_plant": 0}, {"age_years": 4, "kg_per_plant": 40}],
		"harvest_pattern": F.CONTINUOUS, "harvest_window_weeks": 2}
	TREE_CROP = {"forecast_method": F.TREE, "tree_yield_model": 1}

	@staticmethod
	def _tree(planting_year=2022, counts=None, blocks=None, on=None):
		"""A tree model context: one block on unit U (cycle CYC-T, 10 Hass trees); Hass bears from 3 years at 40 kg,
		on in even years, 0.5 in odd ones."""
		from upande_production.api.avocadoapi import yield_curve

		model = {"stale_sample_weeks": 8, "min_trees_to_override_curve": 1000, "varieties": {"Hass": {"name": "Hass",
			"curve": [(0, 2, 0.0), (3, 99, 40.0)], "off_factor": 0.5, "on_years_even": True, "late_share": None,
			"dm_min": 24}}}
		blk = {"name": "B1", "unit": "U", "variety": "Hass", "planting_year": planting_year,
			"cycles": [{"cycle": "CYC-T", "plants": 10, "planting_year": planting_year}]}
		return {"model": model, "curves": yield_curve([], [], model), "counts": counts or {}, "cal": 1.0, "keep": 1.0,
			"blocks": {"U": blk} if blocks is None else blocks, "unsized": {"U": "no tree count"}, "on": on}

	def test_curve_fallback_swings_for_the_off_year(self):
		v = {**self.CURVE_V, "biennial_off_factor": 0.5, "on_years": "Even"}
		cyc = _cyc(plant_count=10, planting_date=str(MON - timedelta(days=int(365.25 * 5))))
		p = F.plan_cycle(cyc, {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON)
		self.assertEqual(p["total"], 400)  # no biennial setting: not swung
		p = F.plan_cycle(cyc, {}, self.TREE_CROP, v, [v], on=self.ON)
		self.assertEqual(p["total"], 200)  # 2027 is an off year
		self.assertIn("season 2027: 10 trees x 40 kg per tree", p["basis"])
		self.assertIn("x0.5 (2027 is an off year)", p["basis"])
		self.assertEqual(F.biennial(v, 2028), 1.0)

	def test_tree_model_sizes_the_cycles_own_season(self):
		cyc = _cyc(plant_count=10)
		p = F.plan_cycle(cyc, {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON, tree=self._tree(on=self.ON))
		# season 2027 (the cycle's harvest), age 5, 40 kg, off year x0.5; not this year's late crop
		self.assertEqual((p["total"], p["season"]), (200, 2027))
		self.assertIn("season 2027, harvest 2027-03-01 to 2027-03-14", p["basis"])
		self.assertIn("(2027 is an off year)", p["basis"])
		self.assertNotIn("tree_fallback", p)

	def test_young_trees_bear_in_the_season_they_reach_bearing_age(self):
		# planted 2025: nothing in 2027 (2 years old), a crop in 2028 (3 years old, an on year)
		p = F.plan_cycle(_cyc(plant_count=10), {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON,
			tree=self._tree(planting_year=2025, on=self.ON))
		self.assertIn("The tree model sizes it at 0 kg", p["skip"])
		self.assertIn("2 years old in 2027 bear nothing yet (Hass first crop at 3 years)", p["skip"])
		mon28 = date(2028, 3, 6)
		p = F.plan_cycle(_cyc(plant_count=10, expected_harvest_start=str(mon28)), {}, self.TREE_CROP, self.CURVE_V,
			[self.CURVE_V], on=mon28 - timedelta(weeks=4), tree=self._tree(planting_year=2025, on=mon28 - timedelta(weeks=4)))
		self.assertEqual((p["total"], p["season"]), (400, 2028))
		self.assertIn("(2028 is an on year)", p["basis"])

	def test_count_for_this_harvest_is_used_and_never_swung(self):
		fresh = {"B1": {"count_date": str(self.ON - timedelta(weeks=1)), "est_kg_per_tree": 30, "source": "fruit count"}}
		p = F.plan_cycle(_cyc(plant_count=10), {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON,
			tree=self._tree(counts=fresh, on=self.ON))
		self.assertEqual(p["total"], 300)  # 10 x 30, an off year but not swung
		self.assertIn("tree model, fruit count", p["basis"])
		self.assertIn("not swung", p["basis"])
		# a count too old today, or made long before this harvest, is not about this crop: the curve
		old = {"B1": {**fresh["B1"], "count_date": str(self.ON - timedelta(weeks=16))}}
		p = F.plan_cycle(_cyc(plant_count=10), {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON,
			tree=self._tree(counts=old, on=self.ON))
		self.assertEqual(p["total"], 200)
		# a yield sample is evidence the same way, and the generic sample correction is not applied on top
		smp = {"B1": {**fresh["B1"], "source": "yield sample"}}
		p = F.plan_cycle(_cyc(plant_count=10), {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON,
			tree=self._tree(counts=smp, on=self.ON), sample={"est_unit_yield": 999, "sample_date": str(self.ON)})
		self.assertEqual(p["total"], 300)
		self.assertIn("tree model, yield sample", p["basis"])

	def test_tree_model_fallback_says_why(self):
		# Regression (Mutara, 2026-12): the model answered for no block and every cycle fell back without a word.
		cyc = _cyc(plant_count=10, planting_date=str(MON - timedelta(days=int(365.25 * 5))))
		p = F.plan_cycle(cyc, {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON, tree=self._tree(blocks={}))
		self.assertEqual(p["total"], 400)  # the curve
		self.assertEqual(p["tree_fallback"], "the tree model has no block for unit U (no tree count)")
		p = F.plan_cycle(cyc, {}, self.TREE_CROP, self.CURVE_V, [self.CURVE_V], on=self.ON)
		self.assertEqual(p["tree_fallback"], "the tree model did not run")

	def test_block_coverage_names_live_units_the_model_cannot_size(self):
		from upande_production.api.avocadoapi import block_coverage

		units = [{"name": "PH1-AV1B1", "avocado_block_code": "PH1-AV1B1"}, {"name": "Pivot Avo", "avocado_block_code": None},
			{"name": "Old", "avocado_block_code": "PH1-B1"}]
		issues = block_coverage(units, ["PH1-B1"], "Avocado Orchard Block")
		self.assertEqual([(i["unit"], i["issue"]) for i in issues],
			[("PH1-AV1B1", "no block master row"), ("Pivot Avo", "no block code")])
		self.assertEqual(block_coverage(units[2:], ["PH1-B1"]), [])


	def test_sample_replaces_the_norm(self):
		v = {"expected_yield_per_ha": 30000}
		crop = {"forecast_method": F.PER_HA}
		p = F.plan_cycle(_cyc(area_ha=1), {}, crop, v, [v], on=self.ON, sample={"est_unit_yield": 21000, "sample_date": "2026-12-01"})
		self.assertEqual(p["total"], 21000)
		self.assertIn("yield sample", p["basis"])
		# a sample older than the cycle says nothing about it
		p = F.plan_cycle(_cyc(area_ha=1), {}, crop, v, [v], on=self.ON, sample={"est_unit_yield": 1, "sample_date": "2025-01-01"})
		self.assertEqual(p["total"], 30000)

	def test_skips_say_why(self):
		v = {"expected_yield_per_ha": 30000}
		self.assertIn("Manual", F.plan_cycle(_cyc(), {}, {"forecast_method": F.MANUAL}, v, [v])["skip"])
		self.assertIn("no area", F.plan_cycle(_cyc(), {}, {"forecast_method": F.PER_HA}, v, [v], on=self.ON)["skip"])
		self.assertIn("per plant", F.plan_cycle(_cyc(), {}, {"forecast_method": F.PER_PLANT}, v, [v])["skip"])
		self.assertIn("harvest date", F.plan_cycle(_cyc(expected_harvest_start=None, start_date=None), {},
			{"forecast_method": F.PER_HA}, v, [v])["skip"])

	def test_perennial_rolls_to_the_next_window(self):
		v = {"expected_yield_per_ha": 1000, "harvest_pattern": F.CONTINUOUS, "harvest_window_weeks": 4}
		p = F.plan_cycle(_cyc(area_ha=1), {}, {"forecast_method": F.PER_HA}, v, [v], on=MON + timedelta(weeks=10))
		self.assertEqual(min(p["weeks"]), MON + timedelta(weeks=52))

	def test_merge_keeps_overridden_weeks(self):
		existing = [{"week_start": MON, "overridden": 1, "override_qty": 5, "note": "hail", "generated_qty": 10},
			{"week_start": MON + timedelta(weeks=1), "overridden": 0, "generated_qty": 7}]
		rows = F.merge_weeks(existing, {MON: 12, MON + timedelta(weeks=2): 8})
		self.assertEqual([r["week_start"] for r in rows], [MON, MON + timedelta(weeks=2)])
		self.assertEqual((rows[0]["override_qty"], rows[0]["note"], rows[0]["generated_qty"]), (5, "hail", 12))


class TestTreeModelBlocks(unittest.TestCase):
	"""The tree model's blocks from Production Units and cycles (avocadoapi.blocks_from_units), pure."""

	MODEL = {"varieties": {"Hass": {"name": "Hass", "curve": [(0, 2, 0.0), (3, 99, 40.0)], "off_factor": None,
		"on_years_even": False, "late_share": None, "dm_min": 24}, "Fuerte": {"name": "Fuerte",
		"curve": [(0, 3, 0.0), (4, 99, 30.0)], "off_factor": None, "on_years_even": False, "late_share": None,
		"dm_min": 24}}}

	def test_units_and_cycles_size_the_blocks(self):
		from upande_production.api.avocadoapi import blocks_from_units

		units = [
			{"name": "U1", "avocado_block_code": "C1", "farm": "F", "area_ha": 2, "plant_count": 999},
			{"name": "U2", "avocado_block_code": None, "farm": "F", "area_ha": 1, "plant_count": 50},
			{"name": "U3", "avocado_block_code": "OLD3", "farm": "F", "area_ha": 1, "plant_count": 0},
			{"name": "U4", "avocado_block_code": "C4", "farm": "F", "area_ha": 1, "plant_count": 0},
			{"name": "U5", "avocado_block_code": "C5", "farm": "F", "area_ha": 1, "plant_count": 0},
		]
		cycles = [
			{"name": "H1", "unit": "U1", "variety": "Hass", "plant_count": 100, "planting_date": None},
			{"name": "F1", "unit": "U1", "variety": "Fuerte", "plant_count": 20, "planting_date": "2023-03-01"},
			{"name": "H5", "unit": "U5", "variety": "Hass", "plant_count": 40, "planting_date": "2025-04-01"},
		]
		masters = {"U2": {"name": "U2", "variety": "Hass", "planting_year": 2019},
			"OLD3": {"name": "OLD3", "variety": "Hass", "planting_year": 2015, "live_trees": 70, "bearing_trees": 66}}
		blocks, unsized = blocks_from_units(units, cycles, masters, self.MODEL, "2026-06-01", "Avocado Orchard Block")
		by = {b["unit"]: b for b in blocks}
		u1 = by["U1"]
		# the cycles' trees, not the unit's own figure; Hass shares its sibling's planting date (2023: age 3 bears,
		# Fuerte at 3 does not yet)
		self.assertEqual((u1["name"], u1["live_trees"], u1["bearing_trees"], u1["variety"], u1["planting_year"],
			u1["source"]), ("C1", 100 + 20, 100, "Hass, Fuerte", 2023, "cycles"))
		self.assertEqual(u1["trees_per_ha"], 60)
		# a unit with a plant count and no cycle: the master only fills what the unit lacks
		self.assertEqual((by["U2"]["name"], by["U2"]["live_trees"], by["U2"]["bearing_trees"], by["U2"]["source"]),
			("U2", 50, 50, "unit"))
		# no cycle plants and no plant count: the old master row stands in
		self.assertEqual((by["U3"]["source"], by["U3"]["bearing_trees"]), ("Avocado Orchard Block", 66))
		# planted 2025: no bearing trees in 2026
		self.assertEqual(by["U5"]["bearing_trees"], 0)
		self.assertEqual([(u["unit"], u["issue"]) for u in unsized], [("U4", "no tree count")])
		blocks, _ = blocks_from_units(units[4:], cycles, {}, self.MODEL, "2028-06-01")
		self.assertEqual(blocks[0]["bearing_trees"], 40)  # 3 years old in 2028: bearing

	def test_yield_sample_per_tree(self):
		from upande_production.api.avocadoapi import yield_sample_per_tree

		self.assertEqual(yield_sample_per_tree({"sample_basis": "Trees", "sample_size": 10, "sampled_yield": 300, "uom": "Kg"}), 30)
		self.assertIsNone(yield_sample_per_tree({"sample_basis": "Square Metres", "sample_size": 10, "sampled_yield": 300}))
		self.assertIsNone(yield_sample_per_tree({"sample_basis": "Plants", "sample_size": 10, "sampled_yield": 300, "uom": "Stems"}))


class TestGenerate(IntegrationTestCase):
	"""Writes real forecasts; the class rolls back."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		for u in ("Kg", "Stems"):
			if not frappe.db.exists("UOM", u):
				frappe.get_doc({"doctype": "UOM", "uom_name": u}).insert()
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			frappe.get_doc({"doctype": "Farm Type", "name": "Has Blocks"}).insert()
		if not frappe.db.exists("Item Group", "All Item Groups"):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": "All Item Groups", "is_group": 1}).insert()
		group = frappe.db.get_value("Production Crop Group", {}) or frappe.get_doc({"doctype": "Production Crop Group",
			"group_name": "Test FC Group"}).insert().name
		cls.farm = frappe.get_doc({"doctype": "Farm", "farm_name": "FC Farm", "company": cls.company, "abbreviation": "FCF",
			"farm_type": [{"farm_type": "Has Blocks"}]}).insert().name
		cls.section = frappe.get_doc({"doctype": "Production Section", "crop_name": "FC Section", "crop_key": "fc-section",
			"unit_label": "Block", "yield_uom": "Kg", "enabled": 1, "uses_crop_cycles": 1}).insert().name
		cls.crop = frappe.get_doc({"doctype": "Production Field Crop", "crop_name": "FC Veg", "crop_group": group,
			"harvest_uom": "Kg", "forecast_method": "Per hectare", "forecast_losses_pct": 10}).insert().name
		cls.item = frappe.get_doc({"doctype": "Item", "item_code": "FC Veg Item", "item_group": "All Item Groups",
			"stock_uom": "Kg", "is_stock_item": 1}).insert().name
		cls.variety = frappe.get_doc({"doctype": "Production Variety", "variety_name": "FC Var", "crop": cls.section,
			"field_crop": cls.crop, "item": cls.item, "expected_yield_per_ha": 20000, "expected_yield_per_plant": 0.5,
			"harvest_pattern": "Once", "harvest_window_weeks": 2}).insert().name
		cls.units = [frappe.get_doc({"doctype": "Production Unit", "unit_name": f"FC Block {i}", "crop": cls.section,
			"farm": cls.farm, "unit_type": "Block", "company": cls.company, "area_ha": 2}).insert().name for i in (1, 2)]
		cls.start = add_days(today(), 21)
		cls.cycles = [frappe.get_doc({"doctype": "Production Crop Cycle", "unit": u, "crop": cls.section, "field_crop": cls.crop,
			"variety": cls.variety, "item": cls.item, "cycle_type": "Season", "start_date": add_days(today(), -60),
			"expected_harvest_start": cls.start, "status": "Active", "area_ha": 2, "plant_count": 50000}).insert().name
			for u in cls.units]

	def _fc(self, cycle):
		name = frappe.db.get_value("Crop Forecast", {"cycle": cycle})
		return frappe.get_doc("Crop Forecast", name) if name else None

	def test_generate_writes_one_forecast_per_cycle(self):
		s = F.generate(crop=self.section)
		self.assertEqual(len(s["written"]), 2)
		fc = self._fc(self.cycles[0])
		self.assertEqual((fc.source, fc.method, fc.uom, fc.farm, fc.locked), ("Model", "Per hectare", "Kg", self.farm, 0))
		self.assertEqual(fc.total_expected, 36000)  # 2 ha x 20 000 less 10 %
		self.assertEqual([w.expected_qty for w in fc.weeks], [18000, 18000])
		self.assertTrue(fc.generated_on and fc.basis)
		F.generate(crop=self.crop)  # a second run (by field crop) updates the same records
		self.assertEqual(frappe.db.count("Crop Forecast", {"cycle": ("in", self.cycles)}), 2)

	def test_variety_override_and_farm_filter(self):
		frappe.db.set_value("Production Variety", self.variety, "forecast_method", "Per plant")
		try:
			F.generate(farm=self.farm)
			self.assertEqual(self._fc(self.cycles[0]).total_expected, 22500)  # 50 000 plants x 0.5 less 10 %
			self.assertEqual(F.generate(farm="No Such Farm")["written"], [])
		finally:
			frappe.db.set_value("Production Variety", self.variety, "forecast_method", None)

	def test_locked_and_overridden_weeks_are_left_alone(self):
		F.generate(unit=self.units[0])
		fc = self._fc(self.cycles[0])
		fc.weeks[0].overridden, fc.weeks[0].override_qty, fc.weeks[0].note = 1, 5000, "storm"
		fc.save()
		self.assertEqual(fc.weeks[0].expected_qty, 5000)  # the effective figure
		frappe.db.set_value("Production Field Crop", self.crop, "forecast_losses_pct", 0)
		try:
			F.generate(unit=self.units[0])
			fc.reload()
			self.assertEqual((fc.weeks[0].expected_qty, fc.weeks[0].generated_qty, fc.weeks[0].note), (5000, 20000, "storm"))
			self.assertEqual(fc.weeks[1].expected_qty, 20000)
			fc.locked = 1
			fc.save()
			frappe.db.set_value("Production Field Crop", self.crop, "forecast_losses_pct", 50)
			s = F.generate(unit=self.units[0])
			self.assertEqual(s["locked"], [fc.name])
			fc.reload()
			self.assertEqual(fc.weeks[1].expected_qty, 20000)
		finally:
			frappe.db.set_value("Production Field Crop", self.crop, "forecast_losses_pct", 10)
			frappe.db.delete("Crop Forecast Week", {"parent": fc.name})
			frappe.db.delete("Crop Forecast", {"name": fc.name})

	def test_sample_corrects_when_on(self):
		frappe.get_doc({"doctype": "Yield Sample", "sample_date": today(), "unit": self.units[1], "crop": self.section,
			"cycle": self.cycles[1], "sample_size": 10, "sampled_yield": 5, "unit_population": 20000, "uom": "Kg"}).insert()
		F.generate(unit=self.units[1])
		self.assertEqual(self._fc(self.cycles[1]).total_expected, 36000)  # off: the norm
		frappe.db.set_value("Production Field Crop", self.crop, "forecast_samples_correct", 1)
		try:
			F.generate(unit=self.units[1])
			self.assertEqual(self._fc(self.cycles[1]).total_expected, 9000)  # the sample, less 10 %
		finally:
			frappe.db.set_value("Production Field Crop", self.crop, "forecast_samples_correct", 0)

	def test_retired_units_and_manual_crops_skipped(self):
		frappe.db.set_value("Production Unit", self.units[1], "status", "Retired")
		try:
			s = F.generate(crop=self.section)
			self.assertNotIn(self.cycles[1], [frappe.db.get_value("Crop Forecast", n, "cycle") for n in s["written"]])
		finally:
			frappe.db.set_value("Production Unit", self.units[1], "status", "Active")
		frappe.db.set_value("Production Field Crop", self.crop, "forecast_method", "Manual")
		try:
			s = F.generate(crop=self.section)
			self.assertEqual(s["written"], [])
			self.assertTrue(all("Manual" in x["reason"] for x in s["skipped"]))
		finally:
			frappe.db.set_value("Production Field Crop", self.crop, "forecast_method", "Per hectare")

	def test_patches(self):
		from upande_production.patches import forecast_method_defaults, lock_manual_forecasts

		frappe.db.set_value("Production Field Crop", self.crop, "forecast_method", None)
		forecast_method_defaults.execute()
		self.assertEqual(frappe.db.get_value("Production Field Crop", self.crop, "forecast_method"), "Per hectare")
		frappe.db.set_value("Production Field Crop", self.crop, "forecast_method", "Per plant")
		forecast_method_defaults.execute()  # a method already picked stays
		self.assertEqual(frappe.db.get_value("Production Field Crop", self.crop, "forecast_method"), "Per plant")
		frappe.db.set_value("Production Field Crop", self.crop, "forecast_method", "Per hectare")
		manual = frappe.get_doc({"doctype": "Crop Forecast", "unit": self.units[0], "source": "Manual", "season": 2030,
			"weeks": [{"week_start": "2030-01-07", "expected_qty": 10}]}).insert()
		lock_manual_forecasts.execute()
		self.assertEqual(frappe.db.get_value("Crop Forecast", manual.name, "locked"), 1)
		self.assertEqual(getdate(manual.weeks[0].week_start), getdate("2030-01-07"))

	# -- desk API
	def test_matrix_and_settings(self):
		from upande_production.api import forecast as api

		frappe.get_doc("Production Section", self.section).append("section_crops", {"field_crop": self.crop}).save()
		m = api.forecast_matrix()
		self.assertTrue(m["can_edit"])
		row = next(c for s in m["sections"] if s["name"] == self.section for c in s["crops"] if c["name"] == self.crop)
		self.assertEqual((row["effective_method"], row["unit"], row["losses_pct"]), ("Per hectare", "Kg", 10))
		missing = {x["method"]: x["missing"] for x in row["methods"]}
		self.assertIsNone(missing["Per hectare"])
		self.assertIn("tree yield model", missing["Tree model"])
		self.assertEqual(row["varieties"][0]["name"], self.variety)
		# a method missing its inputs is refused (checked directly: the endpoint's refusal rolls the transaction back)
		with self.assertRaises(frappe.ValidationError):
			api._check_method("Per cut", F.crop_config(self.crop), F.crop_varieties(self.crop))
		r = api.save_crop_forecast(self.crop, {"method": "Per plant", "losses_pct": 5, "samples_correct": 1})
		self.assertEqual((r["method"], r["losses_pct"], r["samples_correct"]), ("Per plant", 5, 1))
		api.save_crop_forecast(self.crop, {"method": "Per hectare", "losses_pct": 10, "samples_correct": 0})
		self.assertEqual(api.save_variety_forecast(self.variety, "Per plant")["method"], "Per plant")
		with self.assertRaises(frappe.ValidationError):
			api._check_method("Tree model", F.crop_config(self.crop), [F.variety_data(self.variety)])
		api.save_variety_forecast(self.variety, None)

	def test_review_override_and_lock(self):
		from upande_production.api import forecast as api

		r = api.regenerate(self.section, farm=self.farm, block=self.units[0])
		self.assertEqual(r["written"], 1)
		review = api.forecast_review(self.section, farm=self.farm)
		fc = next(f for f in review["forecasts"] if f["unit"] == self.units[0] and f["source"] == "Model")
		self.assertEqual(fc["method"], "Per hectare")
		ws = fc["weeks"][0]["week_start"]
		saved = api.save_forecast_weeks(fc["name"], [{"week_start": ws, "overridden": 1, "override_qty": 123, "note": "frost"}])
		self.assertEqual((saved["weeks"][0]["expected_qty"], saved["weeks"][0]["note"]), (123, "frost"))
		self.assertEqual(api.set_forecast_lock(fc["name"], 1)["locked"], 1)
		self.assertEqual(api.regenerate(self.section, block=self.units[0])["locked"], 1)
		api.set_forecast_lock(fc["name"], 0)
		frappe.db.delete("Crop Forecast Week", {"parent": fc["name"]})
		frappe.db.delete("Crop Forecast", {"name": fc["name"]})
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				api._need_manager()
		finally:
			frappe.set_user("Administrator")
