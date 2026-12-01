from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import record as R


class TestRecordPlugins(IntegrationTestCase):
	"""Plug-in apps add doctypes to the record modal (production_record_doctypes); the modal can open a new one."""

	def _hooks(self, extra):
		real = frappe.get_hooks

		def hooks(name=None, *a, **kw):
			return extra if name == "production_record_doctypes" else real(name, *a, **kw)

		return mock.patch("frappe.get_hooks", side_effect=hooks)

	def test_plugin_doctypes_join_the_allowed_list(self):
		with self._hooks(["Production Section", 42]):
			self.assertIn("Production Section", R.record_doctypes())
			self.assertIn("Crop Cycle", R.record_doctypes())  # production's own stay
			R._check_doctype("Production Section")
		self.assertRaises(frappe.PermissionError, R._check_doctype, "Production Section")

	def test_a_new_record_comes_back_blank_with_its_layout(self):
		with self._hooks(["Production Section"]):
			out = R.record("Production Section", "new")
		self.assertTrue(out["is_new"])
		self.assertTrue(out["doc"].get("__islocal"))
		self.assertEqual((out["workflow"], out["operations"], out["related"]), (None, [], {}))
		self.assertTrue(any(f["fieldname"] == "crop_name" for f in out["meta"]["fields"]))

	def test_guest_cannot_open_a_new_record(self):
		frappe.set_user("Guest")
		try:
			with self._hooks(["Production Section"]):
				self.assertRaises(frappe.PermissionError, R.record, "Production Section", "new")
		finally:
			frappe.set_user("Administrator")
