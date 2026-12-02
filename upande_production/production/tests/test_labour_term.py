import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api.production import labour_term


class TestLabourTerm(IntegrationTestCase):
	"""Upande Production Settings > Labour Term: the farm's word for its casual workers, sent in the bootstrap."""

	def setUp(self):
		self.was = frappe.db.get_single_value("Upande Production Settings", "labour_term")

	def tearDown(self):
		frappe.db.set_single_value("Upande Production Settings", "labour_term", self.was)

	def test_value_adders(self):
		frappe.db.set_single_value("Upande Production Settings", "labour_term", "Value Adders")
		self.assertEqual(labour_term(), {"plural": "Value Adders", "singular": "Value Adder"})

	def test_casual_labourers(self):
		frappe.db.set_single_value("Upande Production Settings", "labour_term", "Casual Labourers")
		self.assertEqual(labour_term(), {"plural": "Casual Labourers", "singular": "Casual Labourer"})

	def test_unset_falls_back_to_casual_labourers(self):
		frappe.db.set_single_value("Upande Production Settings", "labour_term", None)
		self.assertEqual(labour_term()["plural"], "Casual Labourers")
