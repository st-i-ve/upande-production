"""An operation can be kept for some crops of its crop group ("Napier trimming" for Napier only): the app offers it
only on units growing those crops, and adding it to a task or work on another crop is refused.

bench --site <site> run-tests --module upande_production.production.tests.test_operation_crops
"""

from types import SimpleNamespace
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import production as api
from upande_production.mobile import api as mobile
from upande_production.production.logic import crop_groups, operation_crops
from upande_production.production.logic.weeks import iso_of


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestOperationCrops(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		crop_groups.ensure_groups()
		cls.farm = _make("Farm", farm_name="OCX Farm", company=cls.company, abbreviation="OCX",
			farm_type=[{"farm_type": "Has Blocks"}]).name
		cls.group = _make("Production Section", crop_name="OCX Group", crop_key="ocx-group", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1).name
		cls.other_group = _make("Production Section", crop_name="OCX Other", crop_key="ocx-other", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1).name
		cls.tree = _make("Production Field Crop", crop_name="OCX Tree", crop_group="Fruit Crops", harvest_uom="Kg").name
		cls.grass = _make("Production Field Crop", crop_name="OCX Grass", crop_group="Fruit Crops", harvest_uom="Kg").name
		cls.stray = _make("Production Field Crop", crop_name="OCX Stray", crop_group="Fruit Crops", harvest_uom="Kg").name
		for section, crops in ((cls.group, [cls.tree, cls.grass]), (cls.other_group, [cls.stray])):
			doc = frappe.get_doc("Production Section", section)
			doc.set("section_crops", [{"field_crop": c} for c in crops])
			doc.save()
		cls.tree_block, cls.tree_cycle = cls._planted("OCX Tree Block", "OCX Tree Var", cls.tree)
		cls.grass_block, cls.grass_cycle = cls._planted("OCX Grass Block", "OCX Grass Var", cls.grass)
		cls.bare_block = _make("Production Unit", unit_name="OCX Bare Block", crop=cls.group, farm=cls.farm,
			company=cls.company, unit_type="Orchard Block", area_ha=1).name
		cls.trim = _make("Field Operation", crop=cls.group, operation_name="OCX Grass trimming", category="Other",
			work_uom="Kg", field_crops=[{"field_crop": cls.grass}]).name
		cls.weed = _make("Field Operation", crop=cls.group, operation_name="OCX Weeding", category="Weeding",
			work_uom="Kg").name

	@classmethod
	def _planted(cls, block, variety, field_crop):
		code = f"{variety} Item"
		if not frappe.db.exists("Item", code):
			_make("Item", item_code=code, item_name=code, item_group="All Item Groups", stock_uom="Kg", is_stock_item=1)
		var = _make("Production Variety", variety_name=variety, crop=cls.group, field_crop=field_crop, item=code).name
		unit = _make("Production Unit", unit_name=block, crop=cls.group, farm=cls.farm, company=cls.company,
			unit_type="Orchard Block", area_ha=1).name
		cycle = _make("Production Crop Cycle", unit=unit, variety=var, cycle_type="Season",
			start_date=add_days(today(), -30), status="Active").name
		return unit, cycle

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("ocx")
		# the envelope rolls the whole transaction back on a refusal, which would take the class fixtures with it
		real = frappe.db.rollback
		patcher = mock.patch.object(frappe.db, "rollback", lambda *a, **k: real(*a, **k) if k.get("save_point") else None)
		patcher.start()
		self.addCleanup(patcher.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="ocx")

	def _add(self, unit, cycle, operation):
		y, w = iso_of(today())
		return api.save_plan_tasks(self.group, self.farm, y, w, [{"unit": unit, "cycle": cycle, "operation": operation,
			"planned_qty": 1, "due_date": today()}])

	def test_the_list_says_which_crops_an_operation_is_for(self):
		rows = {r["name"]: r for r in api.list_operations(self.group)["rows"]}
		self.assertEqual(rows[self.trim]["field_crops"], [self.grass])
		self.assertEqual(rows[self.weed]["field_crops"], [])

	def test_a_kept_operation_is_refused_on_another_crop(self):
		r = self._add(self.tree_block, self.tree_cycle, self.trim)
		self.assertIn("error", r)
		self.assertIn("OCX Grass trimming is only for OCX Grass", r["error"])

	def test_a_kept_operation_is_planned_on_its_own_crop(self):
		self.assertNotIn("error", self._add(self.grass_block, self.grass_cycle, self.trim))

	def test_an_open_operation_is_planned_on_every_crop(self):
		self.assertNotIn("error", self._add(self.tree_block, self.tree_cycle, self.weed))
		self.assertNotIn("error", self._add(self.grass_block, self.grass_cycle, self.weed))

	def test_a_unit_with_no_known_crop_is_let_through(self):
		operation_crops.refuse_if_wrong_crop(self.trim, self.bare_block)

	def test_unplanned_work_is_checked_against_every_running_crop(self):
		with self.assertRaises(frappe.ValidationError):
			operation_crops.refuse_if_wrong_crop(self.trim, self.tree_block)
		operation_crops.refuse_if_wrong_crop(self.trim, self.grass_block)

	def test_the_app_saves_crops_as_plain_names(self):
		r = api.save_operation({"name": self.weed, "field_crops": [self.tree]})
		self.assertNotIn("error", r)
		self.assertEqual(operation_crops.crops_by_operation([self.weed]), {self.weed: [self.tree]})
		api.save_operation({"name": self.weed, "field_crops": []})
		self.assertEqual(operation_crops.crops_by_operation([self.weed]), {})

	def test_a_crop_from_another_group_is_refused(self):
		doc = frappe.get_doc("Field Operation", self.weed)
		doc.append("field_crops", {"field_crop": self.stray})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	def test_the_phone_list_narrows_to_the_units_crops(self):
		def call(payload):
			frappe.response.pop("data", None)
			with mock.patch.object(frappe.local, "request", SimpleNamespace(get_json=lambda: payload), create=True):
				mobile.productionListOperations()
			return {r["name"] for r in frappe.response["data"]}

		everything = call({"crop": self.group})
		self.assertTrue({self.trim, self.weed} <= everything)
		on_trees = call({"crop": self.group, "unit": self.tree_block})
		self.assertIn(self.weed, on_trees)
		self.assertNotIn(self.trim, on_trees)
		self.assertIn(self.trim, call({"crop": self.group, "unit": self.grass_block}))
