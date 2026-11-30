import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.logic import cycles as cycles_logic


class TestSectionWithoutCycles(IntegrationTestCase):
	def setUp(self):
		self.crop = "No Cycles Test Section"
		if not frappe.db.exists("Production Section", self.crop):
			frappe.get_doc({"doctype": "Production Section", "crop_name": self.crop, "crop_key": "no-cycles-test",
				"unit_label": "Block", "uses_crop_cycles": 0}).insert()
		self.unit = "Test No Cycles Block"
		if not frappe.db.exists("Production Unit", self.unit):
			frappe.get_doc({"doctype": "Production Unit", "unit_name": self.unit, "crop": self.crop,
				"unit_type": "Block"}).insert()

	def tearDown(self):
		frappe.db.rollback()

	def test_flag(self):
		self.assertFalse(cycles_logic.crop_uses_cycles(self.crop))
		self.assertTrue(cycles_logic.crop_uses_cycles(None))

	def test_cycle_refused(self):
		doc = frappe.get_doc({"doctype": "Production Crop Cycle", "unit": self.unit, "cycle_type": "Season",
			"item": frappe.db.get_value("Item", {}, "name"), "start_date": frappe.utils.today(), "status": "Active"})
		self.assertRaises(frappe.ValidationError, doc.insert)
