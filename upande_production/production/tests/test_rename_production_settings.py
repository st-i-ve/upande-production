"""Production Settings -> Upande Production Settings (patches/rename_production_settings.py).

Driven with throwaway single doctypes so the site's real settings are never touched: the rename keeps
values and child rows, a same-named doctype of another app is left alone, and a half-done rename (the
new doctype synced first) carries the values over without overwriting what the new one already has.
"""

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.patches import rename_production_settings as patch

OLD, NEW = "Zz Rename Settings Old", "Zz Rename Settings New"


def _single(name, module="Production"):
	if frappe.db.exists("DocType", name):
		frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
	frappe.get_doc({
		"doctype": "DocType", "name": name, "module": module, "custom": 1, "issingle": 1,
		"fields": [
			{"fieldname": "labour_term", "fieldtype": "Data", "label": "Labour Term"},
			{"fieldname": "bands", "fieldtype": "Table", "label": "Bands", "options": "Production Band"},
		],
		"permissions": [{"role": "System Manager", "read": 1, "write": 1}],
	}).insert(ignore_permissions=True)


def _drop(*names):
	for name in names:
		if frappe.db.exists("DocType", name):
			frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
		frappe.db.delete("Singles", {"doctype": name})
		frappe.db.delete("Production Band", {"parent": name})
	frappe.db.commit()


class TestRenameProductionSettings(IntegrationTestCase):
	def tearDown(self):
		_drop(OLD, NEW)

	def test_real_settings_renamed_on_this_site(self):
		self.assertEqual(frappe.db.get_value("DocType", "Upande Production Settings", "module"), "Production")
		self.assertEqual(frappe.db.get_value("DocType", "Upande Production Settings", "issingle"), 1)
		self.assertFalse(frappe.db.get_value("DocType", {"name": "Production Settings", "module": "Production"}))
		if not frappe.db.exists("DocType", "Production Settings"):
			# nothing left behind under the old name (where no other app owns that name)
			self.assertFalse(frappe.db.exists("Singles", {"doctype": "Production Settings"}))

	def test_rename_keeps_values_and_child_rows(self):
		_single(OLD)
		frappe.db.set_single_value(OLD, "labour_term", "Value Adders")
		frappe.get_doc({"doctype": "Production Band", "parent": OLD, "parenttype": OLD, "parentfield": "bands",
			"band_set": "Forecast error", "label": "Good"}).db_insert()
		patch.rename(OLD, NEW)
		self.assertFalse(frappe.db.exists("DocType", OLD))
		self.assertTrue(frappe.db.exists("DocType", NEW))
		self.assertEqual(frappe.db.get_single_value(NEW, "labour_term"), "Value Adders")
		self.assertFalse(frappe.db.exists("Singles", {"doctype": OLD}))
		rows = frappe.get_all("Production Band", filters={"parent": NEW}, fields=["parenttype", "label"])
		self.assertEqual([(r.parenttype, r.label) for r in rows], [(NEW, "Good")])

	def test_other_apps_doctype_left_alone(self):
		# upande_quality's "Production Settings" on Kaitet: another module, never renamed or emptied
		_single(OLD, module="Core")
		frappe.db.set_single_value(OLD, "labour_term", "kept")
		patch.rename(OLD, NEW)
		self.assertEqual(frappe.db.get_value("DocType", OLD, "module"), "Core")
		self.assertFalse(frappe.db.exists("DocType", NEW))
		self.assertEqual(frappe.db.get_single_value(OLD, "labour_term"), "kept")

	def test_half_done_rename_does_not_overwrite(self):
		# the new doctype was synced first and already holds a value; the old one still has values and rows
		_single(OLD)
		_single(NEW)
		frappe.db.set_single_value(OLD, "labour_term", "old value")
		frappe.db.set_single_value(NEW, "labour_term", "new value")
		frappe.get_doc({"doctype": "Production Band", "parent": OLD, "parenttype": OLD, "parentfield": "bands",
			"band_set": "Forecast error", "label": "Kept row"}).db_insert()
		patch.rename(OLD, NEW)
		self.assertFalse(frappe.db.exists("DocType", OLD))
		self.assertEqual(frappe.db.get_single_value(NEW, "labour_term"), "new value")
		self.assertEqual(frappe.get_all("Production Band", filters={"parent": NEW}, pluck="label"), ["Kept row"])

	def test_idempotent(self):
		_single(OLD)
		frappe.db.set_single_value(OLD, "labour_term", "once")
		patch.rename(OLD, NEW)
		patch.rename(OLD, NEW)
		self.assertEqual(frappe.db.get_single_value(NEW, "labour_term"), "once")
