"""Crop properties API: the get/save round trip, managers only for writes, unknown fieldnames refused,
set_section_crops drops duplicates."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import crop_properties as api
from upande_production.production.logic import crop_properties as cp

FC = "Production Field Crop"


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert(ignore_permissions=True)
	return doc


class TestCropPropertiesApi(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		cls.group = _make("Production Crop Group", group_name="Test CPA Group").name
		cls.crop = _make(FC, crop_name="Test Crop CPA", crop_group=cls.group, harvest_uom="Kg").name
		cls.other = _make(FC, crop_name="Test Crop CPA Two", crop_group=cls.group, harvest_uom="Kg").name
		cls.sub = _make("Production Sub Crop", sub_crop_name="Test Sub CPA", field_crop=cls.crop).name
		cls.section = _make("Production Section", crop_name="Test Section CPA", crop_key="test-section-cpa",
			unit_label="Block", yield_uom="Kg", enabled=1).name
		cls.viewer = "test_cpa_viewer@example.com"
		if not frappe.db.exists("User", cls.viewer):
			_make("User", email=cls.viewer, first_name="CPA", send_welcome_email=0,
				roles=[{"role": "Production Viewer"}] if frappe.db.exists("Role", "Production Viewer") else [])

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("cpa")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback(save_point="cpa")

	def _error(self, fn, *args):
		"""The call returns {"error"}. The envelope rolls the whole transaction back on an error, which would drop
		the class fixtures, so that rollback is held off here (nothing was written before the refusal)."""
		with mock.patch.object(frappe.db, "rollback"):
			r = fn(*args)
		self.assertIn("error", r, (fn.__name__, args))
		return r

	def test_catalog_is_the_canonical_order(self):
		r = api.get_property_catalog()
		self.assertEqual([p["key"] for p in r["properties"]], list(cp.PROPERTY_KEYS))

	def test_round_trip(self):
		r = api.save_crop_properties(self.crop, {
			"properties": {"harvested_in_containers": 1, "has_count_sizes": 1, "has_cut_stages": 1},
			"values": {"harvest_container": "Crate", "content_per_container": "17.5"},
			"tables": {"count_sizes": [{"count": 16, "min_g": 242, "max_g": 275}],
				"cut_stages": [{"value": "Test Stage A"}, {"value": "Test Stage B"}, {"value": ""}]},
		})
		self.assertEqual(r, {"name": self.crop})
		self.assertEqual(frappe.db.get_value(FC, self.crop, "properties_set"), 1)
		got = api.get_crop_properties(self.crop)
		self.assertTrue(got["can_edit"])
		by_key = {p["key"]: p for p in got["properties"]}
		self.assertEqual(by_key["harvested_in_containers"]["value"], 1)
		self.assertEqual(by_key["has_flowering"]["value"], 0)
		self.assertEqual({s["fieldname"]: s["value"] for s in by_key["harvested_in_containers"]["settings"]},
			{"harvest_container": "Crate", "content_per_container": 17.5})
		box = {s["fieldname"]: s for s in by_key["harvested_in_containers"]["settings"]}["harvest_container"]
		self.assertEqual(box["choices"][:4], ["Crate", "Bucket", "Bunch", "Bag"])
		self.assertEqual(box["clear_label"], "None (weighed)")
		cut = {t["fieldname"]: t for t in by_key["has_cut_stages"]["tables"]}["cut_stages"]
		self.assertEqual([r["value"] for r in cut["rows"]], ["Test Stage A", "Test Stage B"])  # the blank row dropped
		self.assertEqual([s["name"] for s in got["sub_crops"]], [self.sub])
		self.assertEqual(api.get_properties(self.crop)["properties"]["harvested_in_containers"], 1)

	def test_sub_crop_override(self):
		api.save_crop_properties(self.crop, {"properties": {"has_flowering": 1}})
		self.assertEqual(api.save_sub_crop_overrides(self.sub, {"has_flowering": "No"}), {"name": self.sub})
		self.assertEqual(api.get_properties(self.crop, self.sub)["properties"]["has_flowering"], 0)
		self.assertEqual(api.get_properties(self.crop)["properties"]["has_flowering"], 1)
		self._error(api.save_sub_crop_overrides, self.sub, {"has_flowering": "Maybe"})
		self._error(api.save_sub_crop_overrides, self.sub, {"crop_name": "Yes"})

	def test_unknown_fieldnames_rejected(self):
		for data in ({"properties": {"is_purple": 1}}, {"values": {"crop_name": "Renamed"}},
				{"tables": {"stages": []}}, {"other": 1}):
			self._error(api.save_crop_properties, self.crop, data)
		self.assertEqual(frappe.db.get_value(FC, self.crop, "crop_name"), "Test Crop CPA")

	def test_non_manager_refused(self):
		frappe.set_user(self.viewer)
		self._error(api.save_crop_properties, self.crop, {"properties": {"has_irrigation": 1}})
		self._error(api.save_sub_crop_overrides, self.sub, {"has_irrigation": "Yes"})
		self._error(api.set_section_crops, self.section, [self.crop])
		frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value(FC, self.crop, "has_irrigation"), 0)

	def test_set_section_crops_drops_duplicates(self):
		r = api.set_section_crops(self.section, [self.other, self.crop, self.other])
		self.assertEqual(r, {"section": self.section, "crops": [self.other, self.crop]})
		self.assertEqual(frappe.get_all("Production Section Crop", filters={"parent": self.section,
			"parenttype": "Production Section", "parentfield": "section_crops"}, pluck="field_crop", order_by="idx asc"),
			[self.other, self.crop])
		self._error(api.set_section_crops, self.section, ["No Such Crop"])
		self._error(api.set_section_crops, "No Such Section", [self.crop])

	def test_setup_snapshot_is_read_only(self):
		api.set_section_crops(self.section, [self.crop])
		before = frappe.get_doc(FC, self.crop).modified
		snap = api.setup_snapshot()
		row = next(s for s in snap["sections"] if s["name"] == self.section)
		self.assertEqual([c["name"] for c in row["crops"]], [self.crop])
		self.assertIn(row["layout"], ("fields", "beds"))
		self.assertEqual(frappe.get_doc(FC, self.crop).modified, before)
