import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api.production import labour_term

SETTINGS = "Upande Production Settings"


class TestLabourTerm(IntegrationTestCase):
	"""Upande Production Settings > Labour Term: the farm's word for its casual workers (free text), sent in the
	bootstrap with its singular."""

	def setUp(self):
		get = frappe.db.get_single_value
		self.was = (get(SETTINGS, "labour_term"), get(SETTINGS, "labour_term_singular"))
		frappe.db.set_single_value(SETTINGS, "labour_term_singular", None)

	def tearDown(self):
		frappe.db.set_single_value(SETTINGS, "labour_term", self.was[0])
		frappe.db.set_single_value(SETTINGS, "labour_term_singular", self.was[1])

	def test_value_adders(self):
		frappe.db.set_single_value(SETTINGS, "labour_term", "Value Adders")
		self.assertEqual(labour_term(), {"plural": "Value Adders", "singular": "Value Adder"})

	def test_casual_labourers(self):
		frappe.db.set_single_value(SETTINGS, "labour_term", "Casual Labourers")
		self.assertEqual(labour_term(), {"plural": "Casual Labourers", "singular": "Casual Labourer"})

	def test_unset_falls_back_to_casual_labourers(self):
		frappe.db.set_single_value(SETTINGS, "labour_term", None)
		self.assertEqual(labour_term()["plural"], "Casual Labourers")

	def test_any_word_with_its_singular(self):
		from upande_production.api import labourpay

		out = labourpay.save_labour_settings({"labour_term": "Farm Hands", "labour_term_singular": ""})
		self.assertEqual(out["term"], {"plural": "Farm Hands", "singular": "Farm Hand"})
		labourpay.save_labour_settings({"labour_term": "Staff", "labour_term_singular": "Staff member"})
		self.assertEqual(labour_term(), {"plural": "Staff", "singular": "Staff member"})
		self.assertIn("error", labourpay.save_labour_settings({"labour_term": "  "}))
