import frappe
from frappe.tests import IntegrationTestCase

from upande_production.patches import merge_field_activity_into_field_operation as P


class TestMergeFieldActivity(IntegrationTestCase):
	"""Field Activity -> Field Operation: reuse an operation by name on the section, else make one, with the role."""

	def setUp(self):
		self.section = frappe.db.get_value("Production Section", {}, "name")
		if not self.section:
			self.skipTest("needs a Production Section")

	def tearDown(self):
		for n in frappe.get_all("Field Operation", filters={"operation_name": ["like", "TMFA %"]}, pluck="name"):
			frappe.delete_doc("Field Operation", n, force=1, ignore_permissions=True)

	def test_reuses_by_name_and_fills_a_missing_role(self):
		existing = frappe.get_doc({"doctype": "Field Operation", "crop": self.section, "operation_name": "TMFA Pinch", "activity_type": "Key activity"}).insert(ignore_permissions=True)
		self.assertEqual(P.operation_for("TMFA Pinch", "Pinching", self.section), existing.name)
		self.assertEqual(frappe.db.get_value("Field Operation", existing.name, "role"), "Pinching")

	def test_makes_a_missing_one_with_type_and_role(self):
		name = P.operation_for("TMFA Plant", "Planting", self.section)
		self.assertEqual(frappe.db.get_value("Field Operation", name, ["activity_type", "role", "is_harvest"]), ("Planting", "Planting", 0))
		cut = P.operation_for("TMFA Cut", "Harvesting", self.section)
		self.assertEqual(frappe.db.get_value("Field Operation", cut, ["activity_type", "is_harvest"]), ("Harvesting", 1))
		bend = P.operation_for("TMFA Bend", "", self.section)
		self.assertEqual(frappe.db.get_value("Field Operation", bend, "activity_type"), "Key activity")
		self.assertFalse(frappe.db.get_value("Field Operation", bend, "role"))

	def test_patch_is_a_no_op_once_field_activity_is_gone(self):
		self.assertFalse(frappe.db.table_exists("Field Activity"))
		self.assertIsNone(P.execute())
