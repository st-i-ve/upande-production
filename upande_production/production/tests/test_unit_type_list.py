import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.doctype.production_section.production_section import slugify


class TestUnitTypeList(IntegrationTestCase):
	"""Crop labels and a block's type are a pick-list; crop key and icon are filled safely. Rolls back."""

	def test_slug(self):
		self.assertEqual(slugify("Passion Fruit"), "passion-fruit")
		for k in ("avocado", "fruits-vegetables"):
			self.assertEqual(slugify(k), k)
		self.assertEqual(slugify("  Hello__World! "), "hello-world")
		self.assertEqual(slugify(None), "")

	def test_crop_key_filled_and_normalised(self):
		doc = frappe.get_doc({"doctype": "Production Section", "crop_name": "Zz Dragon Fruit", "unit_label": "Block"}).insert()
		self.assertEqual(doc.crop_key, "zz-dragon-fruit")
		doc.crop_key = "Zz Other Key"
		doc.save()
		self.assertEqual(doc.crop_key, "zz-other-key")

	def test_label_must_be_in_list(self):
		doc = frappe.get_doc({"doctype": "Production Section", "crop_name": "Zz Bad Label", "crop_key": "zz-bad", "unit_label": "Block 1"})
		self.assertRaises(frappe.LinkValidationError, doc.insert)
