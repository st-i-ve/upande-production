"""Integration tests for the summer-flowers take-over defects the live-data stress test found
(bench --site <site> run-tests --module upande_production.crop_production.tests.test_sf_take_over).

Live-shaped rows go in with db_insert, as the take-over finds them: no controller ran on them in production.
The pure side is test_sf_take_over_pure.py."""

from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.logic import coexistence


def _raw(doctype, **fields):
	"""A row as live left it: inserted without its controller."""
	doc = frappe.new_doc(doctype)
	doc.update(fields)
	doc.name = fields.get("name") or frappe.generate_hash(length=10)
	doc.db_insert()
	for row in doc.get_all_children():
		row.db_insert()
	return doc


class TestVersionWorkflowState(IntegrationTestCase):
	def test_patch_aligns_approved_versions_and_is_idempotent(self):
		from upande_production.patches import align_protocol_version_workflow_state as patch

		active = _raw("Crop Protocol Version", name="_T SF Align-v1", version=1, version_status="Active",
			workflow_state="Draft", is_current=1)
		old = _raw("Crop Protocol Version", name="_T SF Align-v0", version=0, version_status="Superseded",
			workflow_state="Draft")
		draft = _raw("Crop Protocol Version", name="_T SF Align-v2", version=2, version_status="Draft",
			workflow_state="Draft")
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence, "legacy_apps", return_value=("upande_summer_flowers",)):
			patch.execute()
		self.assertEqual(frappe.db.get_value("Crop Protocol Version", active.name, "workflow_state"), "Draft")
		with mock.patch.object(coexistence, "coexisting", return_value=False):
			patch.execute()
			patch.execute()
		get = lambda n: frappe.db.get_value("Crop Protocol Version", n, ["workflow_state", "version_status"])  # noqa: E731
		self.assertEqual(get(active.name), ("Active", "Active"))
		self.assertEqual(get(old.name), ("Superseded", "Superseded"))
		self.assertEqual(get(draft.name), ("Draft", "Draft"))
		self.assertTrue(frappe.db.exists("Workflow State", "Superseded"))

	def test_saving_an_active_version_keeps_it_active(self):
		doc = frappe.get_doc({"doctype": "Crop Protocol Version", "version_status": "Active",
			"workflow_state": "Draft", "is_current": 1})
		doc.sync_status()
		self.assertEqual(doc.version_status, "Active")
