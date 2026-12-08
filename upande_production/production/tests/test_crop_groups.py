"""Crop groups: the dashboards follow the crop group (Production Section) of the crop a block grows, not the land.

bench --site <site> run-tests --module upande_production.production.tests.test_crop_groups
The site tests make everything with invented names and roll back after each test; the class fixtures roll back with
the class. TestMembersPure needs no site.
"""

import unittest

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, add_to_date, now_datetime, today

from upande_production.api import production as api
from upande_production.production.logic import crop_groups, crop_properties, unit_groups

UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestMembersPure(unittest.TestCase):
	def test_a_parent_is_in_each_group_of_its_units(self):
		rows = [
			{"name": "P", "crop": "A", "parent": None},
			{"name": "S1", "crop": "B", "parent": "P"},
			{"name": "S2", "crop": "A", "parent": "P"},
			{"name": "Q", "crop": "A", "parent": None},
			{"name": "Q1", "crop": "A", "parent": "Q"},
		]
		self.assertEqual(unit_groups._members(rows, "A"), {"P", "S2", "Q", "Q1"})
		self.assertEqual(unit_groups._members(rows, "B"), {"P", "S1"})  # the pivot, only this group's slice
		self.assertEqual(unit_groups._members(rows, "C"), set())

	def test_a_parent_left_out_of_the_rows_is_not_added(self):
		# the rows are the live units: a retired parent is not in them, so a live slice does not bring it in
		rows = [{"name": "S1", "crop": "B", "parent": "GONE"}]
		self.assertEqual(unit_groups._members(rows, "B"), {"S1"})


class TestCropGroups(IntegrationTestCase):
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
		cls.farm = _make("Farm", farm_name="CGX Farm", company=cls.company, abbreviation="CGX",
			farm_type=[{"farm_type": "Has Blocks"}]).name
		cls.ga = _make("Production Section", crop_name="CGX Trees", crop_key="cgx-trees", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1).name
		cls.gb = _make("Production Section", crop_name="CGX Vines", crop_key="cgx-vines", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1).name
		cls.fa = _make("Production Field Crop", crop_name="CGX Tree Crop", crop_group="Fruit Crops", harvest_uom="Kg").name
		cls.fb = _make("Production Field Crop", crop_name="CGX Vine Crop", crop_group="Fruit Crops", harvest_uom="Kg").name
		cls.fc = _make("Production Field Crop", crop_name="CGX Loose Crop", crop_group="Fruit Crops", harvest_uom="Kg").name
		for section, crop in ((cls.ga, cls.fa), (cls.gb, cls.fb)):
			doc = frappe.get_doc("Production Section", section)
			doc.set("section_crops", [{"field_crop": crop}])
			doc.save()
		cls.va = cls._variety("CGX Tree Var", cls.ga, cls.fa)
		cls.vb = cls._variety("CGX Vine Var", cls.gb, cls.fb)
		cls.vc = cls._variety("CGX Loose Var", cls.ga, cls.fc)  # its crop is in no group's table
		# a pivot (land) with two slices, and a block on its own; all start under the Trees group
		cls.pivot = cls._unit("CGX Pivot", unit_type="Pivot", is_group=1)
		cls.s1 = cls._unit("CGX Slice 1", parent_production_unit=cls.pivot)
		cls.s2 = cls._unit("CGX Slice 2", parent_production_unit=cls.pivot)
		cls.block = cls._unit("CGX Block")

	@classmethod
	def _variety(cls, name, section, field_crop):
		code = f"{name} Item"
		if not frappe.db.exists("Item", code):
			_make("Item", item_code=code, item_name=code, item_group="All Item Groups", stock_uom="Kg", is_stock_item=1)
		return _make("Production Variety", variety_name=name, crop=section, field_crop=field_crop, item=code).name

	@classmethod
	def _unit(cls, name, **kw):
		kw.setdefault("unit_type", "Orchard Block")
		return _make(UNIT, unit_name=name, crop=cls.ga, farm=cls.farm, company=cls.company, area_ha=1, **kw).name

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("cgx")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="cgx")

	def _cycle(self, unit, variety, status="Active", **kw):
		return _make(CYCLE, unit=unit, variety=variety, cycle_type="Season", start_date=add_days(today(), -30), status=status,
			**kw)

	def _group(self, unit):
		return frappe.db.get_value(UNIT, unit, "crop")

	# -- 1. a crop is in one group ------------------------------------------------------------------

	def test_a_crop_is_in_one_group(self):
		self.assertEqual(crop_properties.group_of(self.fa), self.ga)
		self.assertEqual(crop_properties.group_of(self.fb), self.gb)
		self.assertIsNone(crop_properties.group_of(None))
		doc = frappe.get_doc("Production Section", self.gb)
		doc.append("section_crops", {"field_crop": self.fa})
		with self.assertRaises(frappe.ValidationError) as e:
			doc.save()
		self.assertIn("CGX Trees", str(e.exception))
		self.assertEqual(crop_properties.group_of(self.fa), self.ga)

	def test_a_crop_no_table_lists_takes_its_varieties_group_only_when_unambiguous(self):
		# CGX Loose Crop's variety sits in the Trees group, which has its own crop table: no group
		self.assertIsNone(crop_properties.group_of(self.fc))

	# -- 2. a cycle's group comes from its crop -----------------------------------------------------

	def test_cycle_group_is_its_crops_group(self):
		cyc = self._cycle(self.s1, self.vb)
		self.assertEqual(cyc.crop, self.gb)  # the slice was under Trees; the vine crop is in Vines
		self.assertFalse(frappe.get_meta(CYCLE).get_field("crop").fetch_from)  # set on save, not fetched from the block

	def test_cycle_of_a_crop_in_no_group_takes_the_blocks_group(self):
		cyc = self._cycle(self.block, self.vc)
		self.assertEqual(cyc.crop, self.ga)

	# -- 3. a unit's group follows what it grows ----------------------------------------------------

	def test_unit_follows_its_active_cycle(self):
		self._cycle(self.s1, self.vb)
		self.assertEqual(self._group(self.s1), self.gb)
		self.assertEqual(self._group(self.s2), self.ga)
		self.assertEqual(self._group(self.pivot), self.ga)  # the land keeps its own group

	def test_planned_cycle_moves_a_fallow_block_but_waits_behind_a_running_one(self):
		self._cycle(self.block, self.vb, status="Planned")
		self.assertEqual(self._group(self.block), self.gb)  # nothing runs there: it is going to grow vines
		running = self._cycle(self.s2, self.va)
		planned = self._cycle(self.s2, self.vb, status="Planned")
		self.assertEqual(planned.crop, self.gb)
		self.assertEqual(self._group(self.s2), self.ga)  # the trees still run there
		frappe.db.set_value(CYCLE, running.name, "status", "Closed")
		planned.reload()
		planned.status = "Active"
		planned.save()
		self.assertEqual(self._group(self.s2), self.gb)

	def test_one_group_per_unit_at_a_time(self):
		self._cycle(self.s2, self.va)
		with self.assertRaises(frappe.ValidationError) as e:
			self._cycle(self.s2, self.vb)
		self.assertIn("CGX Trees", str(e.exception))
		self.assertIn("CGX Vines", str(e.exception))
		self._cycle(self.s2, self.va)  # a second cycle of the same group is fine (Hass and Fuerte)

	def test_a_running_units_group_cannot_be_changed_by_hand(self):
		cyc = self._cycle(self.s1, self.vb)
		unit = frappe.get_doc(UNIT, self.s1)
		unit.crop = self.ga
		with self.assertRaises(frappe.ValidationError):
			unit.save()
		frappe.db.set_value(CYCLE, cyc.name, "status", "Closed")
		unit = frappe.get_doc(UNIT, self.s1)
		self.assertEqual(unit.crop, self.gb)  # a fallow block keeps its last group ...
		unit.crop = self.ga
		unit.save()  # ... and stays editable
		self.assertEqual(self._group(self.s1), self.ga)

	# -- 4. parents belong to every group a live child is in ----------------------------------------

	def test_pivot_shows_under_both_groups_with_its_own_slices(self):
		self._cycle(self.s1, self.vb)
		in_a, in_b = unit_groups.names_in_group(self.ga), unit_groups.names_in_group(self.gb)
		self.assertTrue({self.pivot, self.s2, self.block} <= in_a)
		self.assertNotIn(self.s1, in_a)
		self.assertEqual(in_b & {self.pivot, self.s1, self.s2, self.block}, {self.pivot, self.s1})
		self.assertEqual(unit_groups.groups_of_unit(self.pivot), {self.ga, self.gb})
		self.assertTrue(unit_groups.in_group(self.pivot, self.gb))
		self.assertFalse(unit_groups.in_group(self.s2, self.gb))
		# the Blocks tree of each group lists the pivot with only that group's slices
		listed = {u["name"] for u in api.list_units(self.gb)["units"]}
		self.assertEqual(listed & {self.pivot, self.s1, self.s2, self.block}, {self.pivot, self.s1})
		listed = {u["name"] for u in api.list_units(self.ga)["units"]}
		self.assertEqual(listed & {self.pivot, self.s1, self.s2, self.block}, {self.pivot, self.s2, self.block})

	def test_a_retired_slice_takes_its_pivot_out_of_the_group(self):
		self._cycle(self.s1, self.vb)
		frappe.db.set_value(UNIT, self.s1, "status", "Retired")
		self.assertFalse({self.pivot, self.s1} & unit_groups.names_in_group(self.gb))
		self.assertIn(self.s1, unit_groups.names_in_group(self.gb, include_retired=True))

	def test_unit_words_see_the_shared_pivot_in_both_groups(self):
		from upande_production.production.logic import unit_words

		self._cycle(self.s1, self.vb)
		by = unit_words._units_by_section([self.ga, self.gb])
		self.assertIn(self.pivot, {u.name for u in by[self.gb]})
		self.assertIn(self.pivot, {u.name for u in by[self.ga]})
		self.assertNotIn(self.s2, {u.name for u in by[self.gb]})

	# -- 5. records follow the cycle ----------------------------------------------------------------

	def test_records_take_the_cycles_group(self):
		cyc = self._cycle(self.s1, self.vb)
		frappe.db.set_value(UNIT, self.s1, "crop", self.ga)  # the block's group says otherwise: the cycle wins
		self.assertEqual(unit_groups.record_group(cyc.name, self.s1), self.gb)
		self.assertEqual(unit_groups.record_group(None, self.s1), self.ga)
		self.assertEqual(unit_groups.record_group(None, self.s1, self.gb), self.gb)
		item = frappe.db.get_value("Production Variety", self.vb, "item")
		h = _make("Production Harvest", unit=self.s1, crop=self.ga, cycle=cyc.name, item=item, qty=5, uom="Kg",
			harvest_date=today())
		self.assertEqual(h.crop, self.gb)
		h2 = _make("Production Harvest", unit=self.block, item=item, qty=5, uom="Kg", harvest_date=today())
		self.assertEqual(h2.crop, self.ga)  # no cycle: the block's group

	# -- 8. the patch's backfill --------------------------------------------------------------------

	def test_backfill_moves_cycles_and_units_and_resolves_duplicates(self):
		cyc = self._cycle(self.s1, self.vb)
		frappe.db.set_value(CYCLE, cyc.name, "crop", self.ga)  # as before: the cycle took the block's section
		frappe.db.set_value(UNIT, self.s1, "crop", self.ga)
		# a listing made before the rule (straight into the table, as an old setup did), after the Trees one
		later = add_to_date(now_datetime(), minutes=5)
		frappe.get_doc({"doctype": "Production Section Crop", "name": frappe.generate_hash(length=10), "parent": self.gb,
			"parenttype": "Production Section", "parentfield": "section_crops", "field_crop": self.fa, "idx": 9,
			"creation": later, "modified": later}).db_insert()
		out = unit_groups.backfill()
		self.assertEqual(out["duplicates"][self.fa], {"kept": self.ga, "removed_from": [self.gb]})
		self.assertEqual(crop_properties.groups_listing(self.fa), [self.ga])
		self.assertIn((cyc.name, self.ga, self.gb), out["cycles"])
		self.assertIn((self.s1, self.ga, self.gb), out["units"])
		self.assertEqual(frappe.db.get_value(CYCLE, cyc.name, "crop"), self.gb)
		self.assertEqual(self._group(self.s1), self.gb)
		# a second run moves nothing of ours (the site's own records are not this test's business)
		again = unit_groups.backfill()
		self.assertNotIn(self.fa, again["duplicates"])
		self.assertFalse([c for c in again["cycles"] if c[0] == cyc.name])
		self.assertFalse([u for u in again["units"] if u[0] == self.s1])
