"""A Production Supervisor is named after its Employee. When the Employee id changes (MO-003 -> MOP-003, a new
naming series) the supervisor record follows, so pickers never offer an id no Employee link accepts.

bench --site <site> run-tests --module upande_production.production.tests.test_supervisor_rename
"""

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.patches import production_supervisor_follow_employee_rename as patch
from upande_production.production.logic import supervisors

SUP = "Production Supervisor"


def _employee(first):
	company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	return frappe.get_doc({"doctype": "Employee", "first_name": first, "gender": "Male", "date_of_birth": "1990-01-01",
		"date_of_joining": "2020-01-01", "company": company}).insert().name


class TestSupervisorRename(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.savepoint("sren")

	def tearDown(self):
		frappe.db.rollback(save_point="sren")

	def test_renaming_the_employee_renames_the_supervisor(self):
		old = _employee("SRN One")
		frappe.get_doc({"doctype": SUP, "employee": old}).insert()
		new = f"SRNX-{frappe.generate_hash(length=5)}"
		frappe.rename_doc("Employee", old, new, force=True)
		self.assertFalse(frappe.db.exists(SUP, old))
		self.assertEqual(frappe.db.get_value(SUP, new, "employee"), new)
		self.assertIn(new, {r["name"] for r in supervisors.supervisor_options()})

	def test_the_patch_mends_a_record_left_on_the_old_id(self):
		emp = _employee("SRN Two")
		frappe.get_doc({"doctype": SUP, "employee": emp}).insert()
		stale = f"SRNOLD-{frappe.generate_hash(length=5)}"
		frappe.db.sql(f"update `tab{SUP}` set name=%s where name=%s", (stale, emp))  # as live was before the hook
		frappe.db.sql(f"update `tabProduction Supervisor Crop` set parent=%s where parent=%s", (stale, emp))
		self.assertEqual([r["name"] for r in supervisors.supervisor_options() if r["name"] in (stale, emp)], [emp])
		patch.execute()
		self.assertFalse(frappe.db.exists(SUP, stale))
		self.assertTrue(frappe.db.exists(SUP, emp))
