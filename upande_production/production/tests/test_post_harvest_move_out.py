"""Bucket Reuse Anomaly and Scan Location Mapping (+ Items) leave production: custom doctypes in a custom "Post
Harvest" module, data kept, adopted later by the post-harvest app. Nothing here commits: each test rolls back."""

import os

import frappe
from frappe.tests import IntegrationTestCase

from upande_production import hooks
from upande_production.patches import move_out_post_harvest_doctypes as move
from upande_production.production.setup import ownership

APP = os.path.dirname(hooks.__file__)


class TestMoveOutPostHarvest(IntegrationTestCase):
	def setUp(self):
		frappe.db.savepoint("move_out")
		self.addCleanup(frappe.clear_cache)
		self.addCleanup(frappe.db.rollback, save_point="move_out")

	def _as_production_s(self, dt):
		"""Put a doctype back as production owned it before this change (the state an old site migrates from)."""
		if not frappe.db.exists("DocType", dt):
			self.skipTest(f"{dt} is not on this site")
		frappe.db.set_value("DocType", dt, {"module": "Crop Production", "custom": 0}, update_modified=False)

	def test_production_ships_none_of_them(self):
		shipped = ownership.shipped()["DocType"]
		for dt in move.DOCTYPES:
			self.assertNotIn(dt, shipped)
		self.assertNotIn("Post Harvest", open(os.path.join(APP, "modules.txt")).read())

	def test_moves_keeps_rows_and_is_idempotent(self):
		for dt in move.DOCTYPES:
			self._as_production_s(dt)
		frappe.db.delete("Module Def", {"name": move.MODULE})
		farm = frappe.db.get_value("Farm", {}, "name")
		if not farm:
			self.skipTest("needs a Farm")
		before = frappe.db.count("Scan Location Mapping")
		row = frappe.db.get_value("Scan Location Mapping", {}, "name")
		if not row:
			row = f"{farm}-MAP"
			frappe.db.sql("insert into `tabScan Location Mapping` (name, farm, creation, modified, owner, modified_by, docstatus)"
				" values (%s, %s, now(), now(), 'Administrator', 'Administrator', 0)", (row, farm))
			before += 1

		self.assertEqual(sorted(move.move_out(commit=False)), sorted(move.DOCTYPES))
		for dt in move.DOCTYPES:
			self.assertEqual(frappe.db.get_value("DocType", dt, ["module", "custom"]), ("Post Harvest", 1), dt)
			self.assertTrue(frappe.db.table_exists(dt), dt)
		mod = frappe.db.get_value("Module Def", move.MODULE, ["custom", "app_name"], as_dict=True)
		self.assertEqual((mod.custom, mod.app_name), (1, "frappe"))  # never production's: its uninstall drops tables
		self.assertEqual(frappe.db.count("Scan Location Mapping"), before)
		self.assertTrue(frappe.db.exists("Scan Location Mapping", row))

		self.assertEqual(move.move_out(commit=False), [])  # idempotent
		self.assertEqual(frappe.db.count("Scan Location Mapping"), before)

	def test_moves_what_upande_agriculture_owned(self):
		dt = "Bucket Reuse Anomaly"
		self._as_production_s(dt)
		frappe.db.set_value("DocType", dt, "module", "Upande Agriculture", update_modified=False)
		self.assertIn(dt, move.move_out(commit=False))
		self.assertEqual(frappe.db.get_value("DocType", dt, "module"), "Post Harvest")

	def test_leaves_the_post_harvest_app_s_doctypes_alone(self):
		dt = "Bucket Reuse Anomaly"
		self._as_production_s(dt)
		frappe.db.set_value("DocType", dt, "module", "Packhouse", update_modified=False)  # an app adopted it
		self.assertNotIn(dt, move.move_out(commit=False))
		self.assertEqual(frappe.db.get_value("DocType", dt, ["module", "custom"]), ("Packhouse", 0))

	def test_missing_doctypes_are_a_noop(self):
		real = frappe.db.get_value

		def get_value(doctype, *a, **kw):
			if doctype == "DocType" and a and a[0] in move.DOCTYPES:
				return None
			return real(doctype, *a, **kw)

		from unittest import mock

		with mock.patch.object(frappe.db, "get_value", side_effect=get_value):
			self.assertEqual(move.move_out(commit=False), [])

	def test_patch_runs_before_the_model_sync_and_on_install(self):
		from upande_production import install

		pre = open(os.path.join(APP, "patches.txt")).read().split("[post_model_sync]")[0]
		self.assertIn("upande_production.patches.move_out_post_harvest_doctypes", pre)
		self.assertIn("upande_production.patches.move_out_post_harvest_doctypes", install.INSTALL_PATCHES)
		self.assertNotIn("upande_production.patches.move_out_post_harvest_doctypes", install.AFTER_SYNC_PATCHES)

	def test_no_bucket_job_or_field_left_in_production(self):
		from upande_production.production.setup import shared_fields

		daily = (hooks.scheduler_events or {}).get("daily") or []
		self.assertFalse([j for j in daily if "bucket" in j])
		self.assertFalse([f for _dt, target, f in shared_fields.LINKED_FIELDS if target == "Bucket QR Code"])
