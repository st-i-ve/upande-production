"""Crop property setup on a site: section flags copied onto crops, idempotent, never over a user's choice;
section tables filled from varieties and cycles; Kaitet-style derivation guarded; crop-first readers; and the
visible views of a tree-crop, a pivot and a bed section unchanged (contract section 11)."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.production.logic import count_sizes, crop_properties as cp, crop_settings
from upande_production.production.setup import crop_properties as setup

FC = "Production Field Crop"

# contract section 9, the view rules, so the parity check below needs no frontend
BOTH = ["approvals", "machines", "allocations", "scan"]
FIELDS_ALWAYS = ["overview", "plan", "map", "supervisors", "casual-labourers", "attendance", "blocks", "costs",
	"forecast", "settings"]
FIELDS_NEEDS = {
	"cycles": (["uses_crop_cycles"], None), "silage": (["grown_for_silage"], None),
	"irrigation": (["has_irrigation"], None), "grading": (["harvest_grading"], None),
	"outlook": (["tree_yield_model"], None), "block-forecast": (["tree_yield_model"], None),
	"harvest-calendar": (["tree_yield_model"], None), "picking-plan": (["tree_yield_model"], None),
	"dry-matter": (["dry_matter_testing"], "Tagged fruit"), "dry-matter-monitoring": (["dry_matter_testing"], "Tagged fruit"),
	"dry-matter-tests": (["dry_matter_testing"], "Samples"),
}
BEDS_ALWAYS = ["flower-overview", "greenhouses", "protocols", "plan-form", "harvesting", "farm-map", "planting-calendars",
	"bed-work-orders", "block-changes"]
BEDS_NEEDS = {"flower-cycles": (["uses_crop_cycles"], None), "cut-stages": (["has_cut_stages"], None)}


def _candidates(payload):
	out = []
	for c in payload.get("section_crops") or []:
		subs = c.get("sub_crops") or []
		out += [{"properties": s["properties"], "dry_matter_method": s.get("dry_matter_method")} for s in subs] or [
			{"properties": c["properties"], "dry_matter_method": c.get("dry_matter_method")}]
	return out or [{"properties": payload.get("properties") or {}, "dry_matter_method": payload.get("dry_matter_method")}]


def visible_views(section):
	p = cp.section_payload(section)
	cands = _candidates(p)
	always, needs = (BEDS_ALWAYS, BEDS_NEEDS) if p["layout"] == "beds" else (FIELDS_ALWAYS, FIELDS_NEEDS)
	shown = set(BOTH) | set(always)
	for view, (keys, method) in needs.items():
		if any(all(c["properties"].get(k) for k in keys) and (not method or c.get("dry_matter_method") == method)
				for c in cands):
			shown.add(view)
	return shown


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def _crop(name, group):
	doc = _make(FC, crop_name=name, crop_group=group, harvest_uom="Kg")
	doc.db_set("properties_set", 0, update_modified=False)  # an existing crop, never set up
	return doc.name


def _item(code):
	if not frappe.db.exists("Item", code):
		_make("Item", item_code=code, item_name=code, item_group="All Item Groups", stock_uom="Kg", is_stock_item=1)
	return code


class TestCropPropertySetup(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		cls.group = _make("Production Crop Group", group_name="Test CP Group").name
		cls.tree_crop = _crop("Test Crop T", cls.group)
		cls.veg_x = _crop("Test Crop X", cls.group)
		cls.veg_y = _crop("Test Crop Y", cls.group)
		cls.bed_crop = _crop("Test Crop B", cls.group)
		cls.cycle_crop = _crop("Test Crop C", cls.group)

		cls.tree = _make("Production Section", crop_name="Test Section Tree", crop_key="test-section-tree", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1, harvests_in_crates=1,
			avg_kg_per_crate=18, dry_matter_testing=1, dry_matter_on="Fruit", dry_matter_target_pct=21,
			dry_matter_max_pct=30, price_per_kg=150, harvest_days_per_week=5,
			count_sizes=[{"count": 16, "min_g": 242, "max_g": 275}, {"count": 18, "min_g": 216, "max_g": 242}]).name
		cls.pivot = _make("Production Section", crop_name="Test Section Pivot", crop_key="test-section-pivot", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1, harvests_in_crates=1,
			avg_kg_per_crate=20, irrigation_mm_week=25,
			grades=[{"grade": "G1", "rank": 1, "is_top_grade": 1}, {"grade": "G2", "rank": 2}]).name
		cls.beds = _make("Production Section", crop_name="Test Section Beds", crop_key="test-section-beds", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1, desk_launcher="Crop Production desk").name
		cls.empty_beds = _make("Production Section", crop_name="Test Section Empty Beds", crop_key="test-section-empty-beds",
			unit_label="Block", yield_uom="Kg", enabled=1, uses_crop_cycles=1, desk_launcher="Crop Production desk").name

		_make("Production Variety", variety_name="Test Var T", crop=cls.tree, field_crop=cls.tree_crop, item=_item("Test CP T"),
			yield_by_age=[{"age_years": 3, "kg_per_plant": 5}, {"age_years": 6, "kg_per_plant": 40}])
		_make("Production Variety", variety_name="Test Var X", crop=cls.pivot, field_crop=cls.veg_x, item=_item("Test CP X"),
			dry_matter_testing="Yes")
		_make("Production Variety", variety_name="Test Var Y", crop=cls.pivot, field_crop=cls.veg_y, item=_item("Test CP Y"))
		_make("Production Variety", variety_name="Test Var B", crop=cls.beds, field_crop=cls.bed_crop, item=_item("Test CP B"))
		# a crop that reaches its section only through a cycle (its variety is disabled)
		var_c = _make("Production Variety", variety_name="Test Var C", crop=cls.pivot, field_crop=cls.cycle_crop,
			item=_item("Test CP C")).name
		unit = _make("Production Unit", unit_name="Test CP Block", crop=cls.pivot, unit_type="Orchard Block",
			company=cls.company, area_ha=1).name
		_make("Production Crop Cycle", unit=unit, crop=cls.pivot, variety=var_c, field_crop=cls.cycle_crop, status="Active",
			start_date=add_days(today(), -10))
		frappe.db.set_value("Production Variety", var_c, "enabled", 0)

	def setUp(self):
		frappe.db.savepoint("cp_setup")

	def tearDown(self):
		frappe.db.rollback(save_point="cp_setup")

	def _row(self, crop, *fields):
		return frappe.db.get_value(FC, crop, list(fields), as_dict=True)

	def _section_crops(self, section):
		return frappe.get_all("Production Section Crop", filters={"parent": section, "parenttype": "Production Section",
			"parentfield": "section_crops"}, pluck="field_crop", order_by="idx asc")

	def test_section_tables_filled_from_varieties_and_cycles(self):
		setup.run()
		self.assertEqual(self._section_crops(self.tree), [self.tree_crop])
		self.assertEqual(self._section_crops(self.pivot), [self.cycle_crop, self.veg_x, self.veg_y])  # crop name order
		self.assertEqual(self._section_crops(self.empty_beds), [])

	def test_copy_fills_properties_and_settings(self):
		setup.run()
		t = self._row(self.tree_crop, "uses_crop_cycles", "tree_yield_model", "dry_matter_testing", "harvested_in_containers",
			"has_count_sizes", "has_irrigation", "harvest_container", "content_per_container", "dry_matter_target_pct",
			"dry_matter_max_pct", "price_per_kg", "dry_matter_method", "properties_set")
		self.assertEqual((t.uses_crop_cycles, t.tree_yield_model, t.dry_matter_testing, t.harvested_in_containers,
			t.has_count_sizes, t.has_irrigation), (1, 1, 1, 1, 1, 0))
		# the section's crate flag and kg per crate become the crop's container and content
		self.assertEqual((t.harvest_container, t.content_per_container, t.dry_matter_target_pct, t.dry_matter_max_pct,
			t.price_per_kg), ("Crate", 18, 21, 30, 150))
		self.assertEqual(t.dry_matter_method, "Tagged fruit")
		self.assertEqual(t.properties_set, 1)
		self.assertEqual(len(crop_settings.rows(self.tree, "count_sizes", self.tree_crop)), 2)

		x = self._row(self.veg_x, "has_irrigation", "harvest_grading", "dry_matter_testing", "irrigation_mm_week",
			"dry_matter_method", "tree_yield_model")
		self.assertEqual((x.has_irrigation, x.harvest_grading, x.dry_matter_testing, x.tree_yield_model), (1, 1, 1, 0))
		self.assertEqual((x.irrigation_mm_week, x.dry_matter_method), (25, "Samples"))
		self.assertEqual(frappe.db.get_value(FC, self.veg_y, "dry_matter_testing"), 0)
		self.assertEqual([r["grade"] for r in frappe.get_all("Production Grade", filters={"parent": self.veg_x,
			"parenttype": FC, "parentfield": "grades"}, fields=["grade"], order_by="idx asc")], ["G1", "G2"])

	def test_second_run_changes_nothing(self):
		setup.run()
		before = (frappe.get_doc(FC, self.veg_x).as_dict(no_default_fields=True),
			self._section_crops(self.pivot))
		setup.run()
		after = (frappe.get_doc(FC, self.veg_x).as_dict(no_default_fields=True), self._section_crops(self.pivot))
		self.assertEqual(before, after)

	def test_a_crop_already_set_up_is_untouched(self):
		frappe.db.set_value(FC, self.veg_y, {"properties_set": 1, "has_irrigation": 0, "harvested_in_containers": 0})
		setup.run()
		y = self._row(self.veg_y, "has_irrigation", "harvested_in_containers", "irrigation_mm_week")
		self.assertEqual((y.has_irrigation, y.harvested_in_containers, y.irrigation_mm_week or 0), (0, 0, 0))

	def test_beds_section_gets_cut_stages(self):
		setup.run()
		self.assertEqual(frappe.db.get_value(FC, self.bed_crop, "has_cut_stages"), 1)
		self.assertEqual(cp.section_layout(self.beds), "beds")

	def test_kaitet_cut_stage_records_fill_the_table(self):
		if not frappe.db.exists("DocType", "Cut Stage"):
			self.skipTest("no Cut Stage doctype")
		for n in ("Test Stage Tight", "Test Stage Open"):
			if not frappe.db.exists("Cut Stage", n):
				_make("Cut Stage", cutstage=n)
		setup.run()
		values = frappe.get_all("Production Crop Option", filters={"parent": self.bed_crop, "parenttype": FC,
			"parentfield": "cut_stages"}, pluck="value")
		self.assertIn("Test Stage Tight", values)
		self.assertIn("Test Stage Open", values)
		# a fields-layout crop gets no Kaitet derivation
		self.assertFalse(frappe.get_all("Production Crop Option", filters={"parent": self.tree_crop, "parenttype": FC}))

	def test_kaitet_skipped_silently_without_other_apps(self):
		real = frappe.db.exists

		def no_kaitet(dt, *a, **kw):
			if dt == "DocType" and a and a[0] in ("Stem Length", "Bucket QR Code", "Head Size Mandatory Item",
					"Production Settings"):
				return None
			return real(dt, *a, **kw)

		with mock.patch.object(frappe.db, "exists", side_effect=no_kaitet):
			setup.run()
		b = self._row(self.bed_crop, "has_stem_lengths", "harvested_in_containers", "has_head_size", "properties_set")
		self.assertEqual((b.has_stem_lengths, b.harvested_in_containers, b.has_head_size, b.properties_set), (0, 0, 0, 1))

	def test_crop_settings_prefers_the_crop(self):
		setup.run()
		self.assertEqual(crop_settings.value(self.pivot, "content_per_container", self.veg_x), 20)
		frappe.db.set_value(FC, self.veg_x, "content_per_container", 23)
		self.assertEqual(crop_settings.value(self.pivot, "content_per_container", self.veg_x), 23)
		# no crop: the section's legacy kg per crate
		self.assertEqual(crop_settings.value(self.pivot, "content_per_container"), 20)
		frappe.db.set_value(FC, self.veg_x, "harvested_in_containers", 0)  # property off: the section again
		self.assertEqual(crop_settings.value(self.pivot, "content_per_container", self.veg_x), 20)
		self.assertIsNone(crop_settings.value(self.pivot, "no_such_field", self.veg_x))

	def test_count_sizes_ignore_same_named_crop_rows(self):
		# a crop named like the section, with its own bands: reading the section by name must not see them
		twin = _make(FC, crop_name="Test Section Tree", crop_group=self.group, harvest_uom="Kg",
			has_count_sizes=1, count_sizes=[{"count": 99, "min_g": 1, "max_g": 1000}]).name
		self.assertEqual(twin, self.tree)
		self.assertEqual(count_sizes.count_for_weight(self.tree, 250), 16)
		self.assertIsNone(count_sizes.count_for_weight(self.tree, 500))
		# with the crop named, its own bands
		self.assertEqual(count_sizes.count_for_weight(self.tree, 500, field_crop=twin), 99)

	def test_parity_of_visible_views(self):
		setup.run()
		self.assertEqual(visible_views(self.tree), set(BOTH + FIELDS_ALWAYS + ["cycles", "outlook", "block-forecast",
			"harvest-calendar", "picking-plan", "dry-matter", "dry-matter-monitoring"]))
		self.assertEqual(visible_views(self.pivot), set(BOTH + FIELDS_ALWAYS + ["irrigation", "grading", "cycles",
			"dry-matter-tests"]))
		bed_views = set(BOTH + BEDS_ALWAYS + ["cut-stages", "flower-cycles"])
		self.assertEqual(visible_views(self.beds), bed_views)
		self.assertEqual(visible_views(self.empty_beds), bed_views)  # a bed section with no crops at all

	# -- a section's crop table is filled once ---------------------------------------------------

	def test_a_section_is_filled_once_and_an_emptied_table_stays_empty(self):
		setup.run()
		self.assertEqual(frappe.db.get_value("Production Section", self.pivot, "crops_set"), 1)
		self.assertEqual(frappe.db.get_value("Production Section", self.empty_beds, "crops_set"), 0)  # nothing to place yet
		from upande_production.api import crop_properties as cp_api

		self.assertNotIn("error", cp_api.set_section_crops(self.pivot, []))  # the user takes every crop out
		setup.run()
		self.assertEqual(self._section_crops(self.pivot), [])

	def test_a_table_the_user_filled_is_marked_set(self):
		doc = frappe.get_doc("Production Section", self.empty_beds)
		doc.append("section_crops", {"field_crop": self.bed_crop})
		doc.save()
		self.assertEqual(frappe.db.get_value("Production Section", self.empty_beds, "crops_set"), 1)

	# -- the tree yield model's section ----------------------------------------------------------

	def test_model_section_follows_the_property(self):
		from upande_production.api import avocado_model as am

		setup.run()
		self.assertIn(self.tree, am.model_sections())
		self.assertNotIn(self.pivot, am.model_sections())
		self.assertEqual(am.section_for(self.pivot), self.pivot)  # a named section is used as named
		self.assertEqual(am.section_for(field_crop=self.tree_crop), self.tree)
		with mock.patch.object(am, "model_sections", return_value=[self.tree]):
			self.assertEqual(am.section_for(), self.tree)
			self.assertEqual(am.load_model()["crop"], self.tree)
			with am.scope(self.pivot):  # the page's section reaches load_model without an argument
				self.assertEqual(am.section_for(), self.pivot)
			self.assertEqual(am.section_for(), self.tree)
		with mock.patch.object(am, "model_sections", return_value=[]):
			with self.assertRaises(frappe.ValidationError) as e:
				am.load_model()
			self.assertNotIn("avocado", str(e.exception).lower())
			self.assertIsNone(am.crop_name())
		with mock.patch.object(am, "model_sections", return_value=[self.tree, self.pivot]):
			with self.assertRaises(frappe.ValidationError) as e:
				am.section_for()
			self.assertIn("say which section", str(e.exception))
			self.assertEqual(am.section_for(field_crop=self.tree_crop), self.tree)
		with self.assertRaises(frappe.ValidationError):
			am.section_for("No Such Section")
		# the property, not a name: take it off and the section no longer has the model
		frappe.db.set_value(FC, self.tree_crop, "tree_yield_model", 0)
		self.assertNotIn(self.tree, am.model_sections())

	# -- sections a role may see -----------------------------------------------------------------

	def test_role_table_seeded_once_from_the_property(self):
		from upande_production.production.logic import settings as st
		from upande_production.production.setup import role_sections

		SETTINGS, CHILD = role_sections.SETTINGS, role_sections.CHILD
		if not frappe.db.exists("Role", role_sections.LIMITED_ROLE):
			_make("Role", role_name=role_sections.LIMITED_ROLE)
		frappe.db.delete(CHILD, {"parenttype": SETTINGS})
		frappe.db.set_single_value(SETTINGS, "role_sections_set", 0)
		setup.run()
		role_sections.run()
		rows = frappe.get_all(CHILD, filters={"parenttype": SETTINGS, "role": role_sections.LIMITED_ROLE}, pluck="section")
		self.assertIn(self.tree, rows)
		self.assertNotIn(self.pivot, rows)
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "role_sections_set"), 1)
		self.assertIn(self.tree, st.role_sections()[role_sections.LIMITED_ROLE])
		# a row the manager removes is not put back
		frappe.db.delete(CHILD, {"parenttype": SETTINGS, "section": self.tree})
		role_sections.run()
		self.assertFalse(frappe.db.exists(CHILD, {"parenttype": SETTINGS, "section": self.tree}))

	def test_role_table_limits_the_bootstrap(self):
		from upande_production.api import production as prod_api
		from upande_production.production.logic import settings as st

		with mock.patch.object(st, "role_sections", return_value={"Test Limited Role": {self.tree}}), \
				mock.patch.object(frappe, "get_roles", return_value=["Test Limited Role", "Employee"]), \
				mock.patch.dict(frappe.local.session, {"user": "limited@x.test"}):
			self.assertEqual(st.limited_sections(), {self.tree})
			self.assertTrue(st.crop_allowed(self.tree))
			self.assertFalse(st.crop_allowed(self.pivot))
			boot = prod_api.get_bootstrap()
		self.assertNotIn("error", boot)
		self.assertEqual({c["name"] for c in boot["crops"]}, {self.tree})
