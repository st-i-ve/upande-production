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


def _plc_97(status="Cancelled"):
	"""PLC-2026-00097 as live holds it: 116 beds asked, 4 allocated."""
	rows = [{"bed": f"Karen - Block 10A - Bed {n}", "bed_number": n, "plants": 569, "bed_status": "Reserved"}
		for n in (117, 118, 119, 120)]
	return frappe.get_doc({"doctype": "Planting Calendar", "name": "PLC-2026-00097", "block": "Karen - Block 10A",
		"beds": 116, "plants": 66000, "calendar_status": status, "workflow_state": status, "bed_allocation": rows})


class TestPlantingCalendarBeds(IntegrationTestCase):
	def test_a_cancelled_planting_keeps_its_rows(self):
		doc = _plc_97()
		with mock.patch.object(frappe, "get_all", wraps=frappe.get_all) as get_all:
			doc.allocate_beds()
			self.assertFalse([c for c in get_all.call_args_list if c.args and c.args[0] == "Bed"])
		self.assertEqual([r.bed_number for r in doc.bed_allocation], [117, 118, 119, 120])

	def test_a_plain_save_keeps_a_short_allocation(self):
		doc = _plc_97("Draft")
		before = frappe._dict(beds=116, block="Karen - Block 10A", calendar_status="Draft")
		with mock.patch.object(type(doc), "get_doc_before_save", return_value=before):
			doc.allocate_beds()
		self.assertEqual(len(doc.bed_allocation), 4)

	def test_draft_and_cancelled_never_write_the_beds(self):
		for status in ("Draft", "Cancelled"):
			doc = _plc_97(status)
			with mock.patch.object(frappe.db, "set_value") as set_value, \
					mock.patch.object(type(doc), "get_doc_before_save", return_value=None):
				doc.refresh_block_coverage()
			set_value.assert_not_called()


class TestCycleNoOpSave(IntegrationTestCase):
	def _cycle(self, **extra):
		fields = {"doctype": "Crop Cycle", "name": "CC-Bondet - Block 10A1-2025W39", "custom_cycle_scope": "Block",
			"custom_block": "Kariki Nanyuki - Block 10A1", "variety": "3359", "custom_beds_planted": 35,
			"custom_live_plant_count": 28000, "custom_planting_date": "2025-09-24",
			"planned_uprooting_date": "2027-03-24", "custom_planned_uproot_date": "2027-02-10",
			"custom_uproot_approved_by": "dev@upande.com", "custom_uproot_deviation_days": 42,
			"custom_uproot_deviation_reason": "Date as recorded on the farm's block register."}
		fields.update(extra)
		return frappe.get_doc(fields)

	def test_a_plain_save_leaves_the_block_ledger(self):
		doc = self._cycle()
		before = self._cycle()
		with mock.patch.object(type(doc), "get_doc_before_save", return_value=before), \
				mock.patch.object(type(doc), "write_block_ledger") as write:
			doc.on_update()
		write.assert_not_called()
		with mock.patch.object(type(doc), "get_doc_before_save", return_value=self._cycle(custom_beds_planted=30)), \
				mock.patch.object(type(doc), "write_block_ledger") as write:
			doc.on_update()
		write.assert_called_once()

	def test_signed_off_farm_date_keeps_its_deviation(self):
		doc = self._cycle()
		doc.check_uproot_deviation()
		self.assertEqual(doc.custom_uproot_deviation_days, 42)


class TestLiveDataModelOnSite(IntegrationTestCase):
	def test_the_site_holds_lives_fields(self):
		v = frappe.get_meta("Crop Protocol Version")
		self.assertEqual(v.get_field("cut_from_own_stock").fieldtype, "Check")
		self.assertEqual(v.get_field("suppliers").options, "Summer Flower Protocol Supplier")
		way = frappe.get_meta("Crop Protocol Way")
		for f in ("order_loss_pct", "rooting_success_pct", "field_establishment_pct"):
			self.assertTrue(frappe.db.has_column("Crop Protocol Way", f), f)
			self.assertEqual(way.get_field(f).fieldtype, "Percent")
		self.assertTrue(frappe.get_meta("Crop Protocol").has_field("custom_sf_suppliers"))
		self.assertTrue(frappe.db.table_exists("Summer Flower Protocol Supplier"))

	def test_a_version_with_no_losses_stated_loses_nothing(self):
		doc = frappe.get_doc({"doctype": "Crop Protocol Version", "rooting_success_pct": 0,
			"field_establishment_pct": 0, "cutting_reject_pct": 0, "grade_allocation": []})
		doc.set_grades_and_losses()
		self.assertEqual((doc.rooting_success_pct, doc.field_establishment_pct, doc.cuttings_per_plant_required),
			(100.0, 100.0, 1))
		self.assertFalse(doc.cutting_reject_pct)

	def test_carry_patch_gives_ways_the_protocol_losses(self):
		from upande_production.patches import losses_onto_ways

		if not frappe.db.has_column("Crop Protocol", "custom_sf_rooting_success_pct"):
			self.skipTest("this site has no protocol-wide loss columns to carry")
		proto = frappe.get_all("Crop Protocol", limit=1, pluck="name")
		if not proto:
			self.skipTest("no Crop Protocol on this site")
		way = _raw("Crop Protocol Way", parent=proto[0], parenttype="Crop Protocol", parentfield="custom_sf_ways",
			route=frappe.db.get_value("Material Route", {}, "name"))
		frappe.db.set_value("Crop Protocol", proto[0], {"custom_sf_rooting_success_pct": 88,
			"custom_sf_field_establishment_pct": 0, "custom_sf_tc_order_loss_pct": 4}, update_modified=False)
		with mock.patch.object(coexistence, "coexisting", return_value=False):
			losses_onto_ways.execute()
			losses_onto_ways.execute()
		self.assertEqual(frappe.db.get_value("Crop Protocol Way", way.name,
			["rooting_success_pct", "order_loss_pct"]), (88.0, 4.0))


class TestPlantIssue(IntegrationTestCase):
	def test_an_item_nobody_made_is_skipped_not_fatal(self):
		from upande_production.summer_flowers import plant_issue

		doc = frappe.get_doc({"doctype": "Planting Calendar", "name": "PLC-TEST-ISSUE",
			"variety": "NO-SUCH-ITEM-XYZ", "plants": 10})
		out = plant_issue.issue_for(doc)
		self.assertIn("skipped", out)
		self.assertRaises(frappe.ValidationError, plant_issue.issue_for, doc, throw=True)

	def test_warehouse_falls_back_to_the_greenhouse(self):
		from upande_production.summer_flowers import plant_issue

		doc = frappe.get_doc({"doctype": "Planting Calendar", "name": "PLC-TEST-ISSUE",
			"greenhouse": "GH-TEST", "company": None})
		self.assertEqual(plant_issue.source_warehouse(doc), "GH-TEST")


class TestCycleDetailWithoutVersion(IntegrationTestCase):
	def test_detail_of_a_cycle_with_no_version(self):
		from upande_production.summer_flowers import operations_api

		name = frappe.db.get_value("Crop Cycle", {"custom_is_summer_flower_cycle": 1,
			"custom_crop_protocol_version": ("is", "not set")}, "name")
		if not name:
			self.skipTest("no summer flower cycle without a version on this site")
		with mock.patch.object(operations_api, "_guard", return_value=None):
			out = operations_api.crop_cycle_detail(name)
		self.assertEqual(out["cycle"], name)
		self.assertEqual(out["protocol_is_current"], 0)


class TestAmendment(IntegrationTestCase):
	def test_amending_an_older_active_version_takes_the_next_free_number(self):
		v = frappe.get_all("Crop Protocol Version", filters={"version_status": "Active"},
			fields=["name", "crop_protocol", "variety", "farm", "version"], limit=1)
		if not v:
			self.skipTest("no Active version on this site")
		v = v[0]
		top = frappe.db.sql("""select max(version) from `tabCrop Protocol Version`
			where crop_protocol = %s or (variety = %s and farm = %s)""",
			(v.crop_protocol or "", v.variety, v.farm))[0][0]
		name = frappe.get_doc("Crop Protocol Version", v.name).create_amendment(change_reason="test")
		self.assertEqual(frappe.db.get_value("Crop Protocol Version", name, "version"), int(top) + 1)


class TestLateLinks(IntegrationTestCase):
	def test_a_row_arriving_with_the_old_activity_is_repointed_on_migrate(self):
		from upande_production.summer_flowers import late_links

		if not frappe.db.table_exists("Field Activity"):
			self.skipTest("no old Field Activity table on this site")
		old = frappe.db.sql("select name from `tabField Activity` limit 1")
		proto = frappe.get_all("Crop Protocol", limit=1, pluck="name")
		if not old or not proto:
			self.skipTest("no Field Activity or Crop Protocol rows to test with")
		row = _raw("Crop Field Activity", parent=proto[0], parenttype="Crop Protocol",
			parentfield="custom_sf_field_activities", activity=old[0][0])
		with mock.patch.object(coexistence, "coexisting", return_value=False):
			late_links.after_migrate()
			late_links.after_migrate()
		now = frappe.db.get_value("Crop Field Activity", row.name, "activity")
		self.assertNotEqual(now, old[0][0])
		self.assertTrue(frappe.db.exists("Field Operation", now))
