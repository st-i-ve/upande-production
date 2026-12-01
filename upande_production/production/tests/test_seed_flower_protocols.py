import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.setup import marginpar as M


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.flags.ignore_mandatory = True
	doc.flags.ignore_validate = True
	doc.insert(ignore_permissions=True)
	return doc


class TestSeedFlowerProtocols(IntegrationTestCase):
	"""Margin Par's Production Protocols start from the Field Activities and Crop Protocols already there."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Production Section", M.SF_CROP) or not frappe.db.exists("DocType", "Crop Protocol"):
			raise cls.skipTest(cls, "needs the Margin Par flower crops and Crop Production")
		cls.item = "TSF Item"
		if not frappe.db.exists("Item", cls.item):
			_make("Item", item_code=cls.item, item_name=cls.item, item_group=M._item_group(), stock_uom="Nos", is_stock_item=0)
		_make("Field Activity", activity_name="TSF Plant", role="Planting")
		_make("Field Activity", activity_name="TSF Pinch", role="Pinching")
		_make("Field Activity", activity_name="TSF Bend", role="")
		_make("Production Variety", variety_name="TSF Variety", crop=M.SF_CROP, item=cls.item)
		# an Approved protocol on one farm and a Draft on another: the Approved one is the source
		farms = frappe.get_all("Farm", pluck="name", limit=2)
		if len(farms) < 2:
			raise cls.skipTest(cls, "needs two farms")
		cls.cp_a = _make("Crop Protocol", protocol_name="TSF-A", crop_type="Summer Flowers", variety=cls.item, variety_item=cls.item, farm=farms[0],
			custom_sf_protocol_status="Draft").name
		cls.version = _make("Crop Protocol Version", crop_protocol=cls.cp_a, variety=cls.item, version=1,
			field_activities=[
				{"activity": "TSF Pinch", "weeks_from_planting": 7, "notes": "first pinch"},
				{"activity": "TSF Plant", "weeks_from_planting": 0},
				{"activity": "TSF Bend", "weeks_from_planting": 10},
			]).name
		frappe.db.set_value("Crop Protocol", cls.cp_a, {"custom_sf_current_version": cls.version, "custom_sf_protocol_status": "Approved"})  # past the workflow
		cls.cp_b = _make("Crop Protocol", protocol_name="TSF-B", crop_type="Summer Flowers", variety=cls.item, variety_item=cls.item, farm=farms[1],
			custom_sf_protocol_status="Draft").name

	@classmethod
	def tearDownClass(cls):
		for dt, flt in [("Production Protocol", {"protocol_name": "TSF Variety"}), ("Production Variety", {"variety_name": "TSF Variety"}),
				("Crop Protocol Version", {"crop_protocol": ["in", [cls.cp_a, cls.cp_b]]}),
				("Crop Protocol", {"name": ["in", [cls.cp_a, cls.cp_b]]}),
				("Field Operation", {"operation_name": ["like", "TSF %"]}), ("Field Activity", {"activity_name": ["like", "TSF %"]})]:
			for n in frappe.get_all(dt, filters=flt, pluck="name"):
				frappe.delete_doc(dt, n, force=1, ignore_permissions=True)
		super().tearDownClass()

	def setUp(self):
		# each test starts from the same place: A approved, no protocol or operations made yet
		frappe.db.set_value("Crop Protocol", self.cp_a, "custom_sf_protocol_status", "Approved")
		for dt, flt in [("Production Protocol", {"protocol_name": "TSF Variety"}), ("Field Operation", {"operation_name": ["like", "TSF %"]})]:
			for n in frappe.get_all(dt, filters=flt, pluck="name"):
				frappe.delete_doc(dt, n, force=1, ignore_permissions=True)

	def _entry(self, rep):
		return next((p for p in rep["protocols_created"] if p["protocol"] == "TSF Variety"), None)

	def test_dry_run_writes_nothing(self):
		before = frappe.db.count("Production Protocol")
		ops_before = frappe.db.count("Field Operation")
		rep = M.seed_flower_protocols(apply=False)
		self.assertFalse(rep["applied"])
		self.assertEqual(frappe.db.count("Production Protocol"), before)
		self.assertEqual(frappe.db.count("Field Operation"), ops_before)
		e = self._entry(rep)
		self.assertEqual((e["status"], e["key_activities"]), ("Active", 3))
		types = {o["operation"]: o["activity_type"] for o in rep["operations_created"]}
		self.assertEqual((types["TSF Plant"], types["TSF Pinch"], types["TSF Bend"]), ("Planting", "Key activity", "Key activity"))

	def test_apply_makes_operations_and_one_protocol_per_variety_and_is_idempotent(self):
		rep = M.seed_flower_protocols(apply=True)
		self.assertTrue(rep["applied"])
		p = frappe.get_doc("Production Protocol", "TSF Variety")
		self.assertEqual((p.crop, p.variety, p.item, p.version, p.version_status), (M.SF_CROP, "TSF Variety", self.item, 1, "Active"))
		self.assertEqual(len(p.cultural_activities), 0)
		rows = [(frappe.db.get_value("Field Operation", r.operation, "operation_name"), r.week, r.description) for r in p.key_activities]
		# planting at week 0 is raised to week 1; rows end up in week order
		self.assertEqual(rows, [("TSF Plant", 1, None), ("TSF Pinch", 7, "first pinch"), ("TSF Bend", 10, None)])
		self.assertEqual(frappe.db.get_value("Field Operation", {"crop": M.SF_CROP, "operation_name": "TSF Plant"}, "activity_type"), "Planting")
		self.assertEqual([x for x in rep["farms_not_used"] if x["protocol"] == "TSF Variety"][0]["crop_protocol"], self.cp_b)
		# a second run adds nothing and leaves an edited protocol alone
		frappe.db.set_value("Production Protocol", "TSF Variety", "lifespan_years", 3)
		ops = frappe.db.count("Field Operation")
		again = M.seed_flower_protocols(apply=True)
		self.assertIn("TSF Variety", again["protocols_existing"])
		self.assertIsNone(self._entry(again))
		self.assertEqual(frappe.db.count("Field Operation"), ops)
		self.assertEqual(frappe.db.get_value("Production Protocol", "TSF Variety", "lifespan_years"), 3)

	def test_a_draft_source_makes_a_draft(self):
		frappe.db.set_value("Crop Protocol", self.cp_a, "custom_sf_protocol_status", "Draft")
		rep = M.seed_flower_protocols(apply=False)
		self.assertEqual(self._entry(rep)["status"], "Draft")

	def test_roses_have_nothing_to_seed(self):
		rep = M.seed_flower_protocols(apply=False)
		self.assertEqual(rep["roses"].get("Standard Roses"), {"production_protocols_seeded": 0})
