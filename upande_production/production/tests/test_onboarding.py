from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import onboarding as api
from upande_production.production.logic import crop_groups
from upande_production.production.logic import onboarding as logic

SETTINGS = "Upande Production Settings"


class TestOnboardingPure(IntegrationTestCase):
	"""The helpers that take no database."""

	def test_layout_mapping(self):
		self.assertEqual(logic.launcher_for("beds"), "Crop Production desk")
		self.assertEqual(logic.launcher_for("fields"), "Production App")
		with self.assertRaises(ValueError):
			logic.launcher_for("rows")
		self.assertEqual(logic.layout_of("Crop Production desk"), "beds")
		self.assertEqual(logic.layout_of("Production App"), "fields")
		self.assertEqual(logic.layout_of(None), "fields")

	def test_mode(self):
		self.assertEqual(logic.mode_for(False), "wizard")
		self.assertEqual(logic.mode_for(True), "review")

	def test_plugin_entries_keep_group_label_url_only(self):
		hooks = [
			{"group": "G", "label": "L", "url": "/x", "icon": "i", "doctype": "D", "section_flag": "f"},
			{"group": "G", "label": "L", "url": "/x"},
			{"label": "No url"},
			"junk",
			{"label": "M", "url": "/y"},
		]
		self.assertEqual(logic.plugin_entries(hooks), [{"group": "G", "label": "L", "url": "/x"}, {"group": "More", "label": "M", "url": "/y"}])

	def test_unit_labels(self):
		self.assertEqual(logic.unit_labels({"parent_unit_label": "OB Zone", "unit_label": " OB Plot ", "sub_unit_label": "OB Zone"}), ["OB Zone", "OB Plot"])


class TestOnboardingApi(IntegrationTestCase):
	"""Endpoints of the setup wizard. Rolled back per test; invented names only."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		crop_groups.ensure_groups()
		if not frappe.db.exists("UOM", "Kg"):
			frappe.get_doc({"doctype": "UOM", "uom_name": "Kg"}).insert()
		cls.viewer = "viewer@onboarding.test"
		if not frappe.db.exists("User", cls.viewer):
			frappe.get_doc({"doctype": "User", "email": cls.viewer, "first_name": "Viewer", "send_welcome_email": 0,
				"roles": [{"role": "Production Viewer"}]}).insert()
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		self.savepoint = True
		frappe.db.savepoint("onboarding_test")

	def tearDown(self):
		frappe.set_user("Administrator")
		if self.savepoint:
			frappe.db.rollback(save_point="onboarding_test")

	def _refusals_ahead(self):
		"""A refused endpoint rolls the whole transaction back, which drops the savepoint: the test that expects
		errors makes nothing that outlives it, so it only skips the savepoint."""
		frappe.db.commit()
		self.savepoint = False

	def test_get_onboarding_shape(self):
		out = api.get_onboarding()
		self.assertNotIn("error", out)
		self.assertIn(out["mode"], ("wizard", "review"))
		for k in ("completed", "can_edit", "sections", "unit_types", "crop_groups", "crops", "plugins", "labour_term"):
			self.assertIn(k, out)
		self.assertTrue(out["can_edit"])
		self.assertEqual(set(out["labour_term"]), {"plural", "singular"})
		for p in out["plugins"]:
			self.assertEqual(set(p), {"group", "label", "url"})

	def test_wizard_vs_review(self):
		with mock.patch.object(logic, "has_data", return_value=False):
			self.assertEqual(api.get_onboarding()["mode"], "wizard")
		with mock.patch.object(logic, "has_data", return_value=True):
			self.assertEqual(api.get_onboarding()["mode"], "review")

	def test_a_section_with_a_variety_is_data(self):
		name = api.save_section({"crop_name": "Test Section A", "layout": "fields", "unit_label": "Test Plot"})["name"]
		fc = api.save_crop({"crop_name": "Test Crop X", "crop_group": "Vegetable Crops", "harvest_uom": "Kg"})["name"]
		if not frappe.db.exists("Item Group", "All Item Groups"):
			frappe.get_doc({"doctype": "Item Group", "item_group_name": "All Item Groups", "is_group": 1}).insert()
		if not frappe.db.exists("Item", "Test Onboarding Item"):
			frappe.get_doc({"doctype": "Item", "item_code": "Test Onboarding Item", "item_name": "Test Onboarding Item",
				"item_group": "All Item Groups", "stock_uom": "Kg", "is_stock_item": 1}).insert()
		frappe.get_doc({"doctype": "Production Variety", "variety_name": "Test Variety X", "crop": name,
			"field_crop": fc, "item": "Test Onboarding Item"}).insert()
		self.assertTrue(logic.has_data())
		self.assertEqual(api.get_onboarding()["mode"], "review")

	def test_save_section_round_trip(self):
		out = api.save_section({"crop_name": "Test Section A", "layout": "beds", "parent_unit_label": "Test Zone",
			"unit_label": "Test House", "sub_unit_label": "Test Bed", "accent_color": "#123456"})
		self.assertNotIn("error", out)
		doc = frappe.get_doc("Production Section", out["name"])
		self.assertEqual(doc.desk_launcher, "Crop Production desk")
		self.assertEqual(doc.crop_key, "test-section-a")
		self.assertEqual((doc.parent_unit_label, doc.unit_label, doc.sub_unit_label), ("Test Zone", "Test House", "Test Bed"))
		self.assertEqual(doc.accent_color, "#123456")
		for t in ("Test Zone", "Test House", "Test Bed"):
			self.assertTrue(frappe.db.exists("Production Unit Type", t))
		row = next(s for s in api.get_onboarding()["sections"] if s["name"] == out["name"])
		self.assertEqual(row["layout"], "beds")
		self.assertEqual(row["unit_label"], "Test House")
		self.assertIn("properties", row)
		self.assertIsInstance(row["crops"], list)
		# switching the layout back
		again = api.save_section({"name": out["name"], "layout": "fields", "unit_label": "Test House"})
		self.assertEqual(again["name"], out["name"])
		self.assertEqual(frappe.db.get_value("Production Section", out["name"], "desk_launcher"), "Production App")
		# ticking the unit type as the primary production unit
		if frappe.db.has_column("Production Unit Type", "is_primary"):
			api.save_section({"name": out["name"], "layout": "fields", "unit_label": "Test House", "unit_is_primary": 1})
			self.assertEqual(frappe.db.get_value("Production Unit Type", "Test House", "is_primary"), 1)
			self.assertIn("Test House", api.get_onboarding()["primary_unit_types"])
			api.save_section({"name": out["name"], "layout": "fields", "unit_label": "Test House", "unit_is_primary": 0})
			self.assertEqual(frappe.db.get_value("Production Unit Type", "Test House", "is_primary"), 0)

	def test_save_section_needs_a_unit_label_and_a_known_layout(self):
		self._refusals_ahead()
		self.assertIn("error", api.save_section({"crop_name": "Test Section B", "layout": "fields"}))
		self.assertIn("error", api.save_section({"crop_name": "Test Section B", "layout": "rows", "unit_label": "Test Plot"}))

	def test_save_crop_needs_a_group(self):
		self._refusals_ahead()
		self.assertIn("error", api.save_crop({"crop_name": "Test Crop Y"}))
		self.assertFalse(frappe.db.exists("Production Field Crop", "Test Crop Y"))

	def test_save_crop(self):
		out = api.save_crop({"crop_name": "Test Crop Y", "crop_group": "Fruit Crops"})
		self.assertNotIn("error", out)
		self.assertEqual(frappe.db.get_value("Production Field Crop", out["name"], ["crop_group", "harvest_uom"]), ("Fruit Crops", "Kg"))
		crops = {c["name"]: c for c in api.get_onboarding()["crops"]}
		self.assertIn(out["name"], crops)
		self.assertIn("properties", crops[out["name"]])

	def test_non_manager_is_refused(self):
		self._refusals_ahead()
		frappe.set_user(self.viewer)
		self.assertIn("error", api.save_section({"crop_name": "Test Section C", "layout": "fields", "unit_label": "Test Plot"}))
		self.assertIn("error", api.save_crop({"crop_name": "Test Crop Z", "crop_group": "Fruit Crops"}))
		self.assertIn("error", api.complete_onboarding())
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Production Section", "Test Section C"))

	def test_complete_onboarding_sets_the_flag(self):
		before = frappe.db.get_single_value(SETTINGS, "onboarding_completed")
		try:
			frappe.db.set_single_value(SETTINGS, "onboarding_completed", 0)
			self.assertFalse(api.get_onboarding()["completed"])
			self.assertEqual(api.complete_onboarding(), {"completed": True})
			self.assertTrue(api.get_onboarding()["completed"])
		finally:
			frappe.db.set_single_value(SETTINGS, "onboarding_completed", before or 0)
