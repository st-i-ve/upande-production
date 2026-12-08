"""The crop setup wizard's create_crop: one payload makes the crop, its category, product, crop group, varieties and
first cycles, all or nothing.

bench --site <site> run-tests --module upande_production.production.tests.test_crop_setup
TestCropSetupPure needs no site data. The site tests use invented names (CSX ...) and roll back after each test; the
class fixtures roll back with the class. A refused create_crop rolls the whole transaction back (envelope.run), which
drops the savepoint, so the tests that expect a refusal make nothing that has to outlive them.
"""

import unittest
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import crop_setup as api
from upande_production.production.logic import crop_groups, crop_properties, crop_setup as logic

FIELD_CROP = "Production Field Crop"
SECTION = "Production Section"
VARIETY = "Production Variety"
UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"


def _payload(**kw):
	"""A complete, valid payload for a new crop in a new crop group (names invented)."""
	p = {
		"crop": {"crop_name": "CSX Herb", "crop_group": "Vegetable Crops", "harvest_uom": "Kg", "product": "CSX Herb Item",
			"color": "#2f8f5b"},
		"group": {"new": {"crop_name": "CSX Herbs", "layout": "fields", "unit_label": "CSX Plot"}},
		"properties": {"uses_crop_cycles": 1, "harvested_in_containers": 1},
		"values": {"harvest_container": "Crate", "content_per_container": 12},
		"tables": {},
		"forecast": {"method": "Per hectare", "expected_yield_per_ha": 8000, "losses_pct": 5, "harvest_pattern": "Once",
			"weeks_to_first_harvest": 10, "harvest_window_weeks": 2},
		"varieties": [{"variety_name": "CSX Basil"}, {"variety_name": "CSX Mint", "item": "CSX Mint Item",
			"expected_yield_per_ha": 6000}],
		"units": [],
	}
	for k, v in kw.items():
		p[k] = v
	return p


def _ctx(**kw):
	ctx = {"crops": ["Existing"], "categories": ["Vegetable Crops", "Fruit Crops"], "uoms": ["Kg"],
		"sections": {"Greens": {"crop_name": "Greens", "uses_crop_cycles": 1}, "Bees": {"crop_name": "Bees", "uses_crop_cycles": 0}},
		"varieties": ["Taken"], "units": {}, "settings": {"harvest_container": "harvested_in_containers",
			"content_per_container": "harvested_in_containers", "flushes_per_planting": "has_flushes",
			"dry_matter_target_pct": "dry_matter_testing", "dry_matter_max_pct": "dry_matter_testing"},
		"tables": {"grades": "harvest_grading"}}
	ctx.update(kw)
	return ctx


class TestCropSetupPure(unittest.TestCase):
	"""normalize, variety_rows and problems take plain dicts."""

	def test_normalize_trims_and_fills(self):
		p = logic.normalize({"crop": {"crop_name": "  CSX Herb "}, "varieties": [{"variety_name": " A "}, {}, {"variety_name": ""}],
			"units": ["U1", "U1", " ", "U2"], "first_cycle": {"start_date": "2026-12-01"}})
		self.assertEqual(p["crop"]["crop_name"], "CSX Herb")
		self.assertEqual(p["varieties"], [{"variety_name": "A", "item": "A"}])  # item defaults to the name; blank rows go
		self.assertEqual(p["units"], ["U1", "U2"])
		self.assertEqual(p["first_cycle"]["status"], "Planned")
		self.assertIsNone(p["group"]["new"])
		self.assertIsNone(p["crop"]["new_crop_group"])
		self.assertIsNone(logic.normalize({})["first_cycle"])

	def test_variety_rows_take_the_crops_figures_unless_they_give_their_own(self):
		rows = logic.variety_rows(logic.normalize(_payload()))
		self.assertEqual(rows[0], {"variety_name": "CSX Basil", "item": "CSX Basil", "expected_yield_per_ha": 8000.0,
			"weeks_to_first_harvest": 10, "harvest_pattern": "Once", "harvest_window_weeks": 2})
		self.assertEqual(rows[1]["expected_yield_per_ha"], 6000.0)
		self.assertEqual(rows[1]["item"], "CSX Mint Item")

	def test_variety_rows_carry_only_the_methods_fields(self):
		p = logic.normalize(_payload(forecast={"method": "Per cut", "stems_per_cut": 3, "total_flushes": 4,
			"expected_yield_per_ha": 99, "harvest_pattern": "Interval", "harvest_interval_weeks": 3}))
		row = logic.variety_rows(p)[0]
		self.assertEqual((row["stems_per_cut"], row["total_flushes"]), (3.0, 4))
		self.assertNotIn("expected_yield_per_ha", row)
		self.assertEqual(row["harvest_interval_weeks"], 3)
		manual = logic.variety_rows(logic.normalize(_payload(forecast={"method": "Manual", "weeks_to_first_harvest": 8})))[0]
		self.assertEqual(manual, {"variety_name": "CSX Basil", "item": "CSX Basil"})

	def test_tree_model_varieties_get_the_yield_by_age_table(self):
		p = logic.normalize(_payload(properties={"tree_yield_model": 1}, values={},
			forecast={"method": "Tree model", "yield_by_age": [{"age_years": 3, "kg_per_plant": 10}, {"age_years": 1, "kg_per_plant": 0}]}))
		rows = logic.variety_rows(p)
		self.assertEqual(rows[0]["yield_by_age"], [{"age_years": 3.0, "kg_per_plant": 10.0}])
		self.assertEqual(logic.problems(p, _ctx()), [])

	def test_a_valid_payload_has_no_problems(self):
		self.assertEqual(logic.problems(logic.normalize(_payload()), _ctx()), [])
		joined = _payload(group={"section": "Greens"})
		self.assertEqual(logic.problems(logic.normalize(joined), _ctx()), [])

	def test_the_crop_step(self):
		def probs(**crop):
			return logic.problems(logic.normalize(_payload(crop={**_payload()["crop"], **crop})), _ctx())

		self.assertIn("Give the crop a name.", probs(crop_name=" "))
		self.assertTrue(any("already exists" in m for m in probs(crop_name="existing")))  # case does not matter
		self.assertIn("Choose the crop category, or name a new one.", probs(crop_group=None))
		self.assertTrue(any("not found" in m for m in probs(crop_group="Nowhere")))
		self.assertEqual(probs(crop_group=None, new_crop_group={"group_name": "CSX Herbs Cat"}), [])
		self.assertTrue(any("pick it instead" in m for m in probs(crop_group=None, new_crop_group={"group_name": "fruit crops"})))
		self.assertIn("Choose the unit this crop is harvested in.", probs(harvest_uom=""))
		self.assertTrue(any("Unit Stems not found" in m for m in probs(harvest_uom="Stems")))

	def test_the_group_step(self):
		def probs(group):
			return logic.problems(logic.normalize(_payload(group=group)), _ctx())

		self.assertIn("Choose the crop group, or make a new one.", probs({}))
		self.assertTrue(any("not found" in m for m in probs({"section": "Nowhere"})))
		self.assertTrue(any("join it instead" in m for m in probs({"new": {"crop_name": "greens", "unit_label": "Bed"}})))
		self.assertIn("Say what one block of the new crop group is called.", probs({"new": {"crop_name": "CSX New"}}))
		self.assertIn("A crop group is laid out in fields or in beds.", probs({"new": {"crop_name": "CSX New", "unit_label": "Bed",
			"layout": "rows"}}))

	def test_settings_must_belong_to_a_ticked_property(self):
		p = logic.normalize(_payload(values={"flushes_per_planting": 3, "harvest_container": "Crate"}))
		self.assertTrue(any("flushes_per_planting is a setting of a property" in m for m in logic.problems(p, _ctx())))
		p = logic.normalize(_payload(tables={"grades": [{"grade": "A"}]}))
		self.assertTrue(any("grades is a setting of a property" in m for m in logic.problems(p, _ctx())))
		p = logic.normalize(_payload(values={"nonsense": 1}))
		self.assertTrue(any("nonsense is not a crop setting" in m for m in logic.problems(p, _ctx())))
		p = logic.normalize(_payload(properties={"not_a_property": 1}))
		self.assertTrue(any("not a crop property" in m for m in logic.problems(p, _ctx())))
		p = logic.normalize(_payload(properties={"dry_matter_testing": 1},
			values={"dry_matter_target_pct": 30, "dry_matter_max_pct": 25}))
		self.assertTrue(any("cannot be above" in m for m in logic.problems(p, _ctx())))

	def test_the_forecast_needs_its_figures(self):
		def probs(forecast, varieties=None):
			kw = {"forecast": forecast}
			if varieties is not None:
				kw["varieties"] = varieties
			return logic.problems(logic.normalize(_payload(**kw)), _ctx())

		self.assertIn("Choose how this crop is forecast.", probs({}))
		self.assertTrue(any("not a forecast method" in m for m in probs({"method": "Guess"})))
		self.assertTrue(any("No variety has an expected yield per ha" in m
			for m in probs({"method": "Per hectare"}, [{"variety_name": "CSX A"}])))
		self.assertTrue(any("Add a variety" in m for m in probs({"method": "Per hectare", "expected_yield_per_ha": 1}, [])))
		self.assertEqual(probs({"method": "Manual"}, []), [])  # manual needs nothing, not even a variety
		self.assertTrue(any("tree yield model" in m for m in probs({"method": "Tree model", "yield_by_age": [{"age_years": 2,
			"kg_per_plant": 5}]})))  # the property is not ticked
		self.assertEqual(probs({"method": "Per cut", "stems_per_cut": 2, "total_flushes": 3}), [])
		self.assertTrue(any("Per cut cannot be used" in m for m in probs({"method": "Per cut", "stems_per_cut": 2})))
		self.assertTrue(any("between 0 and 100" in m for m in probs({"method": "Manual", "losses_pct": 120})))
		self.assertTrue(any("cannot be negative" in m for m in probs({"method": "Manual", "losses_pct": -1})))
		self.assertTrue(any("weeks apart" in m for m in probs({"method": "Manual", "harvest_pattern": "Interval"})))

	def test_variety_names(self):
		def probs(varieties):
			return logic.problems(logic.normalize(_payload(varieties=varieties, forecast={"method": "Manual"})), _ctx())

		self.assertTrue(any("listed twice" in m for m in probs([{"variety_name": "CSX A"}, {"variety_name": "csx a"}])))
		self.assertTrue(any("already exists" in m for m in probs([{"variety_name": "taken"}])))
		self.assertIn("Give every variety a name.", probs([{"item": "Some Item"}]))

	def test_where_it_grows(self):
		units = {"U1": {"group": "Greens", "status": "Active", "is_group": 0, "running_group": None},
			"U2": {"group": "Bees", "status": "Active", "is_group": 0, "running_group": "Bees"},
			"R": {"group": "Greens", "status": "Retired", "is_group": 0, "running_group": None},
			"G": {"group": "Greens", "status": "Active", "is_group": 1, "running_group": None}}
		ctx = _ctx(units=units)

		def probs(**kw):
			return logic.problems(logic.normalize(_payload(**kw)), ctx)

		self.assertEqual(probs(units=["U1"]), [])
		self.assertTrue(any("Block Nowhere not found" in m for m in probs(units=["Nowhere"])))
		self.assertTrue(any("retired" in m for m in probs(units=["R"])))
		self.assertTrue(any("group of blocks" in m for m in probs(units=["G"])))
		# moving a block that runs another group's cycle is refused; a planned first cycle waits behind it
		self.assertTrue(any("close that cycle" in m for m in probs(units=["U2"])))
		self.assertEqual(probs(units=["U2"], first_cycle={"start_date": "2026-12-01", "status": "Planned"}), [])
		self.assertTrue(any("close that cycle" in m for m in probs(units=["U2"], first_cycle={"start_date": "2026-12-01",
			"status": "Active"})))
		# a first cycle needs blocks, a date, the cycles tick and a group that runs cycles
		self.assertIn("Pick the blocks the first cycle starts on.", probs(first_cycle={"start_date": "2026-12-01"}))
		self.assertIn("Give the first cycle a start date.", probs(units=["U1"], first_cycle={"status": "Planned"}))
		self.assertIn("Tick Uses crop cycles to start a first cycle.", probs(units=["U1"], properties={},
			values={}, first_cycle={"start_date": "2026-12-01"}))
		self.assertTrue(any("does not use crop cycles" in m for m in probs(units=["U1"], group={"section": "Bees"},
			first_cycle={"start_date": "2026-12-01"})))
		self.assertTrue(any("Planned or Active" in m for m in probs(units=["U1"], first_cycle={"start_date": "2026-12-01",
			"status": "Closed"})))
		self.assertTrue(any("not one of this crop's varieties" in m for m in probs(units=["U1"],
			first_cycle={"start_date": "2026-12-01", "variety": "Elsewhere"})))


class TestCreateCrop(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		for uom in ("Kg", "Crate"):
			if not frappe.db.exists("UOM", uom):
				frappe.get_doc({"doctype": "UOM", "uom_name": uom}).insert()
		if not frappe.db.exists("Item Group", "All Item Groups"):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": "All Item Groups", "is_group": 1}).insert()
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			frappe.get_doc({"doctype": "Farm Type", "name": "Has Blocks"}).insert()
		crop_groups.ensure_groups()
		cls.farm = frappe.get_doc({"doctype": "Farm", "farm_name": "CSX Farm", "company": cls.company, "abbreviation": "CSX",
			"farm_type": [{"farm_type": "Has Blocks"}]}).insert().name
		# an existing group without a crop table: its crop comes from its variety
		cls.group = frappe.get_doc({"doctype": SECTION, "crop_name": "CSX Greens", "crop_key": "csx-greens", "unit_label": "Block",
			"yield_uom": "Kg", "enabled": 1, "uses_crop_cycles": 1}).insert().name
		cls.old_crop = frappe.get_doc({"doctype": FIELD_CROP, "crop_name": "CSX Lettuce", "crop_group": "Vegetable Crops",
			"harvest_uom": "Kg"}).insert().name
		if not frappe.db.exists("Item", "CSX Lettuce Item"):
			frappe.get_doc({"doctype": "Item", "item_code": "CSX Lettuce Item", "item_name": "CSX Lettuce Item",
				"item_group": "All Item Groups", "stock_uom": "Kg", "is_stock_item": 1}).insert()
		frappe.get_doc({"doctype": VARIETY, "variety_name": "CSX Butterhead", "crop": cls.group, "field_crop": cls.old_crop,
			"item": "CSX Lettuce Item"}).insert()
		cls.block = frappe.get_doc({"doctype": UNIT, "unit_name": "CSX Block 1", "crop": cls.group, "farm": cls.farm,
			"company": cls.company, "unit_type": "Block", "area_ha": 2, "plant_count": 500}).insert().name
		cls.manager = "manager@cropsetup.test"
		cls.viewer = "viewer@cropsetup.test"
		for user, role in ((cls.manager, "Production Manager"), (cls.viewer, "Production Viewer")):
			if not frappe.db.exists("User", user):
				frappe.get_doc({"doctype": "User", "email": user, "first_name": role, "send_welcome_email": 0,
					"roles": [{"role": role}]}).insert()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("crop_setup_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="crop_setup_test")

	def test_get_crop_setup_shape(self):
		out = api.get_crop_setup()
		self.assertNotIn("error", out)
		for k in ("can_edit", "properties", "sections", "crop_categories", "crops", "unit_types", "units", "methods", "patterns"):
			self.assertIn(k, out)
		self.assertTrue(out["can_edit"])
		keys = [p["key"] for p in out["properties"]]
		self.assertEqual(keys, list(crop_properties.PROPERTY_KEYS))
		containers = next(p for p in out["properties"] if p["key"] == "harvested_in_containers")
		self.assertIn("harvest_container", [s["fieldname"] for s in containers["settings"]])
		self.assertTrue(all(p["value"] == 0 for p in out["properties"]))  # a blank crop ticks nothing
		block = next(u for u in out["units"] if u["name"] == self.block)
		self.assertEqual(block["crop"], self.group)
		self.assertIn("Per cut", out["methods"])

	def test_creates_everything_in_a_new_group(self):
		out = api.create_crop(_payload(units=[self.block], first_cycle={"start_date": add_days(today(), -7),
			"status": "Active", "variety": "CSX Basil"}))
		self.assertNotIn("error", out, out.get("error"))
		crop = frappe.get_doc(FIELD_CROP, out["crop"])
		self.assertEqual((crop.crop_group, crop.harvest_uom, crop.product, crop.color), ("Vegetable Crops", "Kg", "CSX Herb Item",
			"#2f8f5b"))
		self.assertEqual((crop.uses_crop_cycles, crop.harvested_in_containers, crop.tree_yield_model), (1, 1, 0))
		self.assertEqual((crop.harvest_container, crop.content_per_container), ("Crate", 12))
		self.assertEqual((crop.forecast_method, crop.forecast_losses_pct), ("Per hectare", 5))
		self.assertEqual(frappe.db.get_value("Item", "CSX Herb Item", "stock_uom"), "Kg")
		section = frappe.get_doc(SECTION, out["crop_group"])
		self.assertEqual((section.crop_name, section.unit_label, section.desk_launcher, section.uses_crop_cycles),
			("CSX Herbs", "CSX Plot", "Production App", 1))
		self.assertEqual(section.accent_color, "#2f8f5b")  # the crop's colour when the group names none
		self.assertEqual(out["crop_key"], "csx-herbs")
		self.assertTrue(frappe.db.exists("Production Unit Type", "CSX Plot"))
		self.assertEqual(crop_properties.crops_in_section(section.name), [crop.name])
		self.assertEqual(crop_properties.group_of(crop.name), section.name)
		basil = frappe.get_doc(VARIETY, "CSX Basil")
		self.assertEqual((basil.crop, basil.field_crop, basil.item, basil.expected_yield_per_ha, basil.weeks_to_first_harvest),
			(section.name, crop.name, "CSX Basil", 8000, 10))
		self.assertEqual(frappe.db.get_value(VARIETY, "CSX Mint", ["item", "expected_yield_per_ha"]), ("CSX Mint Item", 6000))
		self.assertEqual(len(out["cycles"]), 1)
		cyc = frappe.get_doc(CYCLE, out["cycles"][0])
		self.assertEqual((cyc.unit, cyc.field_crop, cyc.variety, cyc.crop, cyc.status, cyc.item),
			(self.block, crop.name, "CSX Basil", section.name, "Active", "CSX Basil"))
		self.assertEqual((cyc.area_ha, cyc.plant_count), (2, 500))
		self.assertEqual(frappe.db.get_value(UNIT, self.block, "crop"), section.name)  # the block follows its cycle

	def test_joining_a_group_without_a_crop_table_keeps_its_crops(self):
		out = api.create_crop(_payload(group={"section": self.group}, crop={**_payload()["crop"], "crop_group": None,
			"new_crop_group": {"group_name": "CSX Herb Category", "parent": "Vegetable Crops"}}))
		self.assertNotIn("error", out, out.get("error"))
		self.assertEqual(out["crop_group"], self.group)
		self.assertEqual(crop_properties.crops_in_section(self.group), [self.old_crop, out["crop"]])
		self.assertEqual(frappe.db.get_value("Production Crop Group", "CSX Herb Category", "parent_production_crop_group"),
			"Vegetable Crops")
		self.assertEqual(frappe.db.get_value(FIELD_CROP, out["crop"], "crop_group"), "CSX Herb Category")

	def test_blocks_without_a_cycle_move_into_the_group(self):
		out = api.create_crop(_payload(units=[self.block]))
		self.assertNotIn("error", out, out.get("error"))
		self.assertEqual(out["units"], [self.block])
		self.assertEqual(out["cycles"], [])
		self.assertEqual(frappe.db.get_value(UNIT, self.block, "crop"), out["crop_group"])

	def test_a_manual_crop_needs_no_variety(self):
		out = api.create_crop(_payload(forecast={"method": "Manual"}, varieties=[], properties={}, values={}))
		self.assertNotIn("error", out, out.get("error"))
		self.assertEqual(out["varieties"], [])
		self.assertEqual(frappe.db.get_value(FIELD_CROP, out["crop"], "forecast_method"), "Manual")

	def test_a_refused_payload_makes_nothing(self):
		# logic.create raises before writing anything (the endpoint would then roll back): checked without the
		# endpoint, so the class fixtures survive
		with self.assertRaises(frappe.ValidationError) as cm:
			logic.create(_payload(forecast={"method": "Per hectare"}, varieties=[{"variety_name": "CSX Basil"}]))  # no yield per ha anywhere
		self.assertIn("No variety has an expected yield per ha", str(cm.exception))
		self.assertFalse(frappe.db.exists(FIELD_CROP, "CSX Herb"))
		self.assertFalse(frappe.db.exists(SECTION, "CSX Herbs"))
		self.assertFalse(frappe.db.exists("Item", "CSX Herb Item"))

	def test_managers_only(self):
		frappe.set_user(self.viewer)
		with self.assertRaises(frappe.PermissionError):
			logic.create(_payload())
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists(FIELD_CROP, "CSX Herb"))

	def test_a_production_manager_may_create(self):
		frappe.set_user(self.manager)
		out = api.create_crop(_payload())
		frappe.set_user("Administrator")
		self.assertNotIn("error", out, out.get("error"))
		self.assertTrue(frappe.db.exists(FIELD_CROP, out["crop"]))


class TestCreateCropRollsBack(IntegrationTestCase):
	"""A failure half way through create_crop leaves nothing behind. The endpoint rolls the whole transaction back,
	so this class keeps no fixtures: whatever it makes is made inside the test and goes with the rollback."""

	def test_a_failure_half_way_rolls_back_everything(self):
		frappe.set_user("Administrator")
		if not frappe.db.exists("UOM", "Kg"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Kg"}).insert()
		if not frappe.db.exists("Item Group", "All Item Groups"):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": "All Item Groups", "is_group": 1}).insert()
		crop_groups.ensure_groups()
		real = logic.ensure_item

		def failing(code, uom):
			if code == "CSX Mint Item":  # the second variety: the crop, group, product and first variety are made
				frappe.throw("boom", frappe.ValidationError)
			return real(code, uom)

		with mock.patch.object(logic, "ensure_item", side_effect=failing):
			out = api.create_crop(_payload())
		self.assertEqual(out.get("error"), "boom")
		for doctype, name in ((FIELD_CROP, "CSX Herb"), (SECTION, "CSX Herbs"), ("Item", "CSX Herb Item"), (VARIETY, "CSX Basil"),
				("Item", "CSX Basil"), ("Production Unit Type", "CSX Plot")):
			self.assertFalse(frappe.db.exists(doctype, name), f"{doctype} {name} was left behind")
