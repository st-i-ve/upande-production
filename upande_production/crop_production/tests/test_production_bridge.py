import frappe
from frappe.tests import IntegrationTestCase

from upande_production.summer_flowers import production_bridge as B


def _item(code, name=None, group=None):
	if not frappe.db.exists("Item", code):
		frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": name or code, "stock_uom": "Nos", "is_stock_item": 0,
			"item_group": group or frappe.db.get_value("Item Group", {"is_group": 0}) or "All Item Groups"}).insert(ignore_permissions=True)
	return code


class TestProductionBridge(IntegrationTestCase):
	"""A Crop Protocol's Production Section and Production Variety (steps 2-3 of the standardisation)."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		for s in (B.SUMMER_FLOWERS, B.STANDARD_ROSES, B.SPRAY_ROSES):
			if not frappe.db.exists("Production Section", s):
				raise cls.skipTest(cls, "needs the Margin Par sections")

	def tearDown(self):
		for n in frappe.get_all("Production Variety", filters={"item": ["like", "TPB-%"]}, pluck="name"):
			frappe.delete_doc("Production Variety", n, force=1, ignore_permissions=True)

	def test_section_from_the_switch_and_spray_from_the_item(self):
		self.assertEqual(B.section_for("Summer Flowers", _item("TPB-SF")), B.SUMMER_FLOWERS)
		self.assertEqual(B.section_for("Roses", _item("TPB-R", "Rose Red Naomi")), B.STANDARD_ROSES)
		self.assertEqual(B.section_for("Roses", _item("TPB-S", "Spray Rose Babe")), B.SPRAY_ROSES)
		self.assertIsNone(B.section_for("", _item("TPB-X")))

	def test_a_variety_s_own_section_wins_over_the_switch(self):
		item = _item("TPB-OWN")
		frappe.get_doc({"doctype": "Production Variety", "variety_name": "TPB Own", "crop": B.SPRAY_ROSES, "item": item}).insert(ignore_permissions=True)
		self.assertEqual(B.section_for("Summer Flowers", item), B.SPRAY_ROSES)

	def test_ensure_variety_makes_one_once_with_a_unique_name(self):
		item = _item("TPB-NEW", "TPB Lily")
		dry, created = B.ensure_variety(item, B.SUMMER_FLOWERS, apply=False)
		self.assertTrue(created)
		self.assertFalse(frappe.db.exists("Production Variety", {"item": item}))
		name, created = B.ensure_variety(item, B.SUMMER_FLOWERS)
		self.assertEqual((name, created), ("TPB Lily", True))
		self.assertEqual(B.ensure_variety(item, B.SUMMER_FLOWERS), ("TPB Lily", False))
		twin = _item("TPB-TWIN", "TPB Lily")  # same item name: the code keeps the variety name unique
		self.assertEqual(B.ensure_variety(twin, B.SUMMER_FLOWERS)[0], "TPB Lily (TPB-TWIN)")

	def test_saving_a_protocol_links_it(self):
		cp = frappe.get_all("Crop Protocol", filters={"section": B.SUMMER_FLOWERS}, pluck="name", limit=1)
		if not cp:
			self.skipTest("no summer-flower Crop Protocol on this site")
		doc = frappe.get_doc("Crop Protocol", cp[0])
		doc.section = doc.production_variety = None
		B.link(doc)
		self.assertEqual(doc.section, B.SUMMER_FLOWERS)
		self.assertEqual(doc.production_variety, frappe.db.get_value("Production Variety", {"item": B.item_of(doc)}))
