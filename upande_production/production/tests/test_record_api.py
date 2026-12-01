import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import record as rec


def _first(doctype, **filters):
	return frappe.db.get_value(doctype, filters or {}, "name")


class TestRecordApi(IntegrationTestCase):
	"""The modal's read endpoint and operations registry."""

	def test_unknown_doctype_refused(self):
		with self.assertRaises(frappe.PermissionError):
			rec.record("User", "Administrator")

	def test_unregistered_operation_refused(self):
		name = _first("Crop Protocol")
		if not name:
			return
		with self.assertRaises(frappe.ValidationError):
			rec.act("Crop Protocol", name, "delete_everything")

	def test_protocol_payload_shape(self):
		name = _first("Crop Protocol", crop_type="Summer Flowers")
		if not name:
			return
		out = rec.record("Crop Protocol", name)
		self.assertEqual(out["name"], name)
		self.assertEqual(out["doc"]["name"], name)
		self.assertIn("modified", out["doc"])
		kinds = {f["fieldtype"] for f in out["meta"]["fields"]}
		self.assertIn("Tab Break", kinds)
		labels = [f["label"] for f in out["meta"]["fields"] if f["fieldtype"] == "Tab Break"]
		self.assertIn("Growing Cycle", labels)
		self.assertIn("custom_sf_flush_schedule", out["meta"]["tables"])
		self.assertTrue(out["perms"]["read"])
		self.assertEqual(out["workflow"]["name"], "Crop Protocol Approval")
		self.assertIn("versions", out["related"])
		# the variety link carries its item name
		v = out["doc"]["variety"]
		self.assertIn(f"Item::{v}", out["titles"]) if frappe.db.get_value("Item", v, "item_name") != v else None

	def test_other_doctypes_load(self):
		for dt in ("Planting Calendar", "Crop Cycle", "Block", "Bed", "Greenhouse", "Crop Protocol Version"):
			name = _first(dt)
			if not name:
				continue
			out = rec.record(dt, name)
			self.assertEqual(out["doctype"], dt)
			self.assertIsInstance(out["operations"], list)
			self.assertTrue(out["meta"]["fields"])

	def test_guest_refused(self):
		frappe.set_user("Guest")
		try:
			with self.assertRaises(frappe.PermissionError):
				rec.record("Crop Protocol", "x")
		finally:
			frappe.set_user("Administrator")

	def test_required_prompt_values_checked(self):
		name = _first("Crop Cycle")
		if not name:
			return
		doc = frappe.get_doc("Crop Cycle", name)
		ops = {o.key: o for o in rec.OPERATIONS["Crop Cycle"]}
		self.assertIn("record_harvest", ops)
		spec = ops["record_cuttings"].spec(doc)
		self.assertTrue(any(f["fieldname"] == "quantity" and f["reqd"] for f in spec["fields"]))
		if ops["record_cuttings"].when(doc):
			with self.assertRaises(frappe.ValidationError):
				rec.act("Crop Cycle", name, "record_cuttings", {})

	def test_bed_work_order_operations_follow_status(self):
		ops = {o.key: o for o in rec.OPERATIONS["Bed Work Order"]}
		d = frappe._dict(status="Paused")
		self.assertTrue(ops["resume"].when(d))
		self.assertFalse(ops["pause"].when(d))
		self.assertTrue(ops["cancel_job"].when(d))
		self.assertFalse(ops["cancel_job"].when(frappe._dict(status="Cancelled")))

	def test_block_change_request_operations_follow_status(self):
		ops = {o.key: o for o in rec.OPERATIONS["Block Change Request"]}
		self.assertTrue(ops["approve"].when(frappe._dict(status="Pending Approval")))
		self.assertFalse(ops["execute"].when(frappe._dict(status="Pending Approval")))
		self.assertTrue(ops["execute"].when(frappe._dict(status="Approved")))
