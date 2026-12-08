"""Crop properties on a site: sections group crops, crops carry properties, sub-crops override them.

bench --site <site> run-tests --module upande_production.production.tests.test_crop_properties
Everything is made with invented names and rolled back after each test.
"""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import production as api
from upande_production.production.logic import crop_groups, field_crops
from upande_production.production.logic import crop_properties as cp

GROUP = "Vegetable Crops"


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestCropProperties(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		crop_groups.ensure_groups()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("cpx_test")
		self._n = 0

	def tearDown(self):
		frappe.db.rollback(save_point="cpx_test")

	# -- helpers ------------------------------------------------------------------------------

	def section(self, name, **kw):
		return _make("Production Section", crop_name=name, crop_key=None, unit_label="Block", yield_uom="Kg", enabled=1, **kw)

	def crop(self, name, **props):
		return _make("Production Field Crop", crop_name=name, crop_group=GROUP, harvest_uom="Kg", **props)

	def sub(self, name, field_crop, **overrides):
		return _make("Production Sub Crop", sub_crop_name=name, field_crop=field_crop, **overrides)

	def variety(self, section, field_crop=None, sub_crop=None, **kw):
		self._n += 1
		code = f"CPX Item {frappe.generate_hash(length=6)}"
		_make("Item", item_code=code, item_name=code, item_group="All Item Groups", stock_uom="Kg", is_stock_item=1)
		return _make("Production Variety", variety_name=f"CPX Variety {code[-6:]}", crop=section, field_crop=field_crop,
			sub_crop=sub_crop, item=code, **kw)

	def place(self, section, *crops):
		doc = frappe.get_doc("Production Section", section)
		doc.set("section_crops", [{"field_crop": c} for c in crops])
		doc.save()
		return doc

	# -- crops made from varieties: unit and group from the item, never from the crop's name ------

	def test_new_crop_unit_and_group_come_from_the_item(self):
		self.assertEqual(field_crops._default_uom("Nos"), "Nos")
		self.assertEqual(field_crops._default_uom(None), field_crops.DEFAULT_UOM)
		code = f"CPX Product {frappe.generate_hash(length=6)}"
		_make("Item", item_code=code, item_name="Cabbage", item_group="All Item Groups", stock_uom="Kg", is_stock_item=1)
		self.assertIsNone(crop_groups.group_for_item(code))  # no crop group is named like the item group
		self.assertIsNone(crop_groups.group_for_item(None))
		if not frappe.db.exists("Item Group", GROUP):
			_make("Item Group", item_group_name=GROUP, parent_item_group="All Item Groups")
		frappe.db.set_value("Item", code, "item_group", GROUP)
		self.assertEqual(crop_groups.group_for_item(code), GROUP)
		self.assertFalse(hasattr(crop_groups, "group_of"))
		self.assertFalse(hasattr(field_crops, "PIECE_CROPS"))

	# -- crops of a section --------------------------------------------------------------------

	def test_crops_in_section_table_order(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X")
		self.crop("Test Crop Y")
		self.crop("Test Crop Z", enabled=0)
		self.place(s.name, "Test Crop Y", "Test Crop X", "Test Crop Z")
		self.assertEqual(cp.crops_in_section(s.name), ["Test Crop Y", "Test Crop X"])  # table order, enabled only
		self.assertEqual(field_crops.crops_of(s.name), ["Test Crop Y", "Test Crop X"])
		self.assertTrue(field_crops.has_field_crops(s.name))

	def test_duplicate_crops_dropped(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X")
		self.crop("Test Crop Y")
		doc = self.place(s.name, "Test Crop X", "Test Crop Y", "Test Crop X")
		self.assertEqual([r.field_crop for r in doc.section_crops], ["Test Crop X", "Test Crop Y"])

	def test_variety_fallback(self):
		s = self.section("Test Section A")
		self.crop("Test Crop Y")
		self.crop("Test Crop X")
		self.variety(s.name, "Test Crop Y")
		self.variety(s.name, "Test Crop X")
		self.variety(s.name, "Test Crop X", enabled=0)
		self.assertEqual(cp.crops_in_section(s.name), ["Test Crop X", "Test Crop Y"])  # crop name order
		self.place(s.name, "Test Crop Y")
		self.assertEqual(cp.crops_in_section(s.name), ["Test Crop Y"])  # the table wins once filled

	def test_crop_in_one_section_only(self):
		# a crop is in one crop group: a second section listing it is refused, naming the first
		a = self.section("Test Section A")
		b = self.section("Test Section B")
		self.crop("Test Crop X", has_irrigation=1)
		self.place(a.name, "Test Crop X")
		with self.assertRaises(frappe.ValidationError) as e:
			self.place(b.name, "Test Crop X")
		self.assertIn("Test Section A", str(e.exception))
		self.assertEqual(cp.crops_in_section(a.name), ["Test Crop X"])
		self.assertEqual(cp.crops_in_section(b.name), [])
		self.assertEqual(cp.group_of("Test Crop X"), a.name)
		self.assertTrue(cp.has_property(a.name, "has_irrigation"))

	# -- properties ----------------------------------------------------------------------------

	def test_new_crop_has_properties_set(self):
		self.assertEqual(self.crop("Test Crop X").properties_set, 1)

	def test_dry_matter_target_above_max(self):
		with self.assertRaises(frappe.ValidationError):
			self.crop("Test Crop X", dry_matter_testing=1, dry_matter_target_pct=40, dry_matter_max_pct=30)

	def test_sub_crop_override_wins(self):
		self.crop("Test Crop X", has_flowering=1, has_cut_stages=1)
		self.sub("Test Sub X1", "Test Crop X", has_flowering="No", has_head_size="Yes")
		props = cp.properties_of("Test Crop X", "Test Sub X1")
		self.assertEqual(props["has_flowering"], 0)
		self.assertEqual(props["has_head_size"], 1)
		self.assertEqual(props["has_cut_stages"], 1)  # blank inherits
		self.assertEqual(cp.properties_of("Test Crop X")["has_flowering"], 1)
		self.assertFalse(cp.has_property("any", "has_flowering", field_crop="Test Crop X", sub_crop="Test Sub X1"))

	def test_section_properties_is_or_over_candidates(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X", has_stem_lengths=1, has_flowering=1)
		self.crop("Test Crop Y", has_count_sizes=1)
		# Test Crop X counts as its sub-crops: one switches flowering off, the other leaves it as the crop
		self.sub("Test Sub X1", "Test Crop X", has_flowering="No", harvested_in_containers="Yes")
		self.sub("Test Sub X2", "Test Crop X", has_stem_lengths="No")
		self.place(s.name, "Test Crop X", "Test Crop Y")
		props = cp.section_properties(s.name)
		self.assertEqual(props["has_flowering"], 1)  # X2 inherits it
		self.assertEqual(props["harvested_in_containers"], 1)  # X1 overrides it on
		self.assertEqual(props["has_stem_lengths"], 1)  # X1 inherits it
		self.assertEqual(props["has_count_sizes"], 1)  # Y itself
		self.assertEqual(props["tree_yield_model"], 0)

	def test_sub_crops_replace_the_crop_as_candidates(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X", has_head_size=1)
		self.sub("Test Sub X1", "Test Crop X", has_head_size="No")
		self.place(s.name, "Test Crop X")
		self.assertEqual(cp.section_properties(s.name)["has_head_size"], 0)

	# -- section defaults -----------------------------------------------------------------------

	def test_section_defaults_beds(self):
		s = self.section("Test Section A", desk_launcher="Crop Production desk")
		self.assertEqual(cp.section_layout(s.name), "beds")
		d = cp.section_defaults(s.name)
		self.assertEqual(d["has_cut_stages"], 1)
		self.assertEqual(d["uses_crop_cycles"], 1)
		# a section with no crops is its own defaults
		self.assertEqual(cp.section_properties(s.name), d)

	def test_section_defaults_flags(self):
		s = self.section("Test Section A", irrigation_mm_week=20, harvests_in_crates=1, grown_for_silage=1, uses_crop_cycles=0,
			grades=[{"grade": "Test Grade 1", "rank": 1}], count_sizes=[{"count": 10, "min_g": 100, "max_g": 200}])
		self.assertEqual(cp.section_layout(s.name), "fields")
		d = cp.section_defaults(s.name)
		self.assertEqual(d["has_irrigation"], 1)
		self.assertEqual(d["harvest_grading"], 1)
		self.assertEqual(d["has_count_sizes"], 1)
		self.assertEqual(d["harvested_in_containers"], 1)
		self.assertEqual(d["grown_for_silage"], 1)
		self.assertEqual(d["uses_crop_cycles"], 0)
		self.assertEqual(d["has_cut_stages"], 0)
		self.assertEqual(cp.section_defaults(self.section("Test Section B").name)["has_irrigation"], 0)

	def test_section_defaults_from_varieties(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X")
		self.crop("Test Crop Y")
		self.variety(s.name, "Test Crop X", yield_by_age=[{"age_years": 3, "kg_per_plant": 10}], dry_matter_testing="Yes")
		self.variety(s.name, "Test Crop Y", total_flushes=3)
		d = cp.section_defaults(s.name)
		self.assertEqual(d["tree_yield_model"], 1)
		self.assertEqual(d["dry_matter_testing"], 1)
		self.assertEqual(d["has_flushes"], 1)
		x = cp.section_defaults(s.name, "Test Crop X")
		self.assertEqual((x["tree_yield_model"], x["has_flushes"]), (1, 0))
		y = cp.section_defaults(s.name, "Test Crop Y")
		self.assertEqual((y["tree_yield_model"], y["dry_matter_testing"], y["has_flushes"]), (0, 0, 1))

	def test_child_rows_filtered_by_parenttype(self):
		# a crop and a section with the same name: the crop's count sizes and grades are not the section's
		self.crop("Test Same Name", has_count_sizes=1, count_sizes=[{"count": 12, "min_g": 50, "max_g": 80}],
			harvest_grading=1, grades=[{"grade": "Test Grade 1", "rank": 1}])
		s = self.section("Test Same Name")
		self.assertEqual(s.name, "Test Same Name")
		d = cp.section_defaults(s.name)
		self.assertEqual(d["has_count_sizes"], 0)
		self.assertEqual(d["harvest_grading"], 0)

	# -- payload and bootstrap -----------------------------------------------------------------------

	def test_section_payload_shape(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X", dry_matter_testing=1, tree_yield_model=1)
		self.crop("Test Crop Y", has_cut_stages=1)
		self.sub("Test Sub Y1", "Test Crop Y", harvested_in_containers="Yes")
		self.place(s.name, "Test Crop X", "Test Crop Y")
		p = cp.section_payload(s.name)
		self.assertEqual(set(p), {"layout", "properties", "dry_matter_method", "section_crops"})
		self.assertEqual(p["layout"], "fields")
		self.assertEqual(set(p["properties"]), set(cp.PROPERTY_KEYS))
		self.assertEqual(p["dry_matter_method"], "Tagged fruit")
		x, y = p["section_crops"]
		self.assertEqual(x["name"], "Test Crop X")
		self.assertEqual(set(x), {"name", "crop_name", "crop_group", "color", "harvest_uom", "properties", "dry_matter_method", "sub_crops",
			"harvest_container", "content_per_container"})
		self.assertEqual(x["dry_matter_method"], "Tagged fruit")
		self.assertEqual(x["sub_crops"], [])
		self.assertEqual(y["dry_matter_method"], "Samples")
		self.assertEqual(y["properties"]["harvested_in_containers"], 0)
		self.assertEqual(y["sub_crops"][0]["name"], "Test Sub Y1")
		self.assertEqual(y["sub_crops"][0]["properties"]["harvested_in_containers"], 1)
		self.assertEqual(y["sub_crops"][0]["properties"]["has_cut_stages"], 1)
		self.assertEqual(p["properties"]["harvested_in_containers"], 1)

	def test_explicit_dry_matter_method(self):
		s = self.section("Test Section A")
		self.crop("Test Crop X", dry_matter_testing=1, tree_yield_model=1, dry_matter_method="Samples")
		self.place(s.name, "Test Crop X")
		p = cp.section_payload(s.name)
		self.assertEqual(p["section_crops"][0]["dry_matter_method"], "Samples")
		self.assertEqual(p["dry_matter_method"], "Samples")

	def test_bootstrap_carries_properties(self):
		s = self.section("Test Section A", desk_launcher="Crop Production desk")
		self.crop("Test Crop X", has_cut_stages=1)
		self.place(s.name, "Test Crop X")
		boot = api.get_bootstrap()
		self.assertNotIn("error", boot)
		row = next(c for c in boot["crops"] if c["name"] == s.name)
		for key in ("layout", "properties", "dry_matter_method", "section_crops"):
			self.assertIn(key, row)
		self.assertEqual(row["layout"], "beds")
		self.assertEqual(row["properties"]["has_cut_stages"], 1)
		self.assertEqual(row["section_crops"][0]["name"], "Test Crop X")
		self.assertEqual(set(boot["onboarding"]), {"needed", "completed"})
		self.assertFalse(boot["onboarding"]["needed"])  # an enabled section exists

	def test_section_properties_endpoint(self):
		s = self.section("Test Section A", irrigation_mm_week=10)
		out = api.section_properties(s.name)
		self.assertEqual(out["layout"], "fields")
		self.assertEqual(out["properties"]["has_irrigation"], 1)
		# the envelope rolls the whole transaction back on an error, which would drop this test's savepoint
		with mock.patch.object(frappe.db, "rollback"):
			self.assertIn("error", api.section_properties("Test Section Missing"))
