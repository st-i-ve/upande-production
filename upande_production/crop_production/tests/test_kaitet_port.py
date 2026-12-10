"""The Kaitet rose standard port from upande_agriculture develop (a9594e9).

- Production Plan Form approval: Draft -> Pending Approval -> Approved -> Pending Verification -> Verified
  (or Rejected), for any greenhouse or block whatever its crop, and the mobile plan-action endpoint.
- Head size: its rules live in upande_quality's Production Settings; without that app every rule is a no-op.
- The old upande_agriculture.mobile.api paths resolve to this app; bucket scanning, sea freight and audits forward
  to the post-harvest app (or answer a clear error), and the projection endpoints are left to the app that owns them.
- Crop types a site keeps on its Crop Protocols map to a Production Section by data, not by name.
"""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.model.workflow import apply_workflow
from frappe.tests.utils import FrappeTestCase

from upande_production.tests import make_warehouse, not_coexisting

YEAR, WEEK = 2035, 14


def _hooked_override(path):
	"""The function that answers an old path: an old path production ports is hooked to its legacy_paths dispatcher,
	which answers with hooks.LEGACY_PATHS[path] once production is not coexisting with the old app."""
	from upande_production import hooks, legacy_paths

	hooked = (frappe.get_hooks("override_whitelisted_methods") or {}).get(path, [None])[-1]
	if hooked and hooked.startswith(legacy_paths.__name__ + "."):
		assert hooked == f"{legacy_paths.__name__}.{legacy_paths.dispatcher_name(path)}", hooked
		return hooks.LEGACY_PATHS[path]
	return hooked


@not_coexisting
class TestPlanApproval(FrappeTestCase):
	"""One workflow for every section: the plan is a greenhouse (or block) and a week, not a crop."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		from upande_production import plan_workflow

		plan_workflow.setup()
		frappe.db.commit()

	def setUp(self):
		from upande_production import plan

		self.plan = plan
		self.house = make_warehouse("TEST GH PLAN APPROVAL")
		self._clean()

	def tearDown(self):
		self._clean()
		frappe.db.commit()

	def _clean(self):
		for name in frappe.get_all("Production Plan Form", {"greenhouse": self.house, "plan_year": YEAR}, pluck="name"):
			if frappe.db.get_value("Production Plan Form", name, "docstatus") == 1:
				frappe.db.set_value("Production Plan Form", name, "docstatus", 2)
			frappe.delete_doc("Production Plan Form", name, force=1, ignore_permissions=True)

	def _plan(self):
		out = self.plan.add_task(self.house, "Scout the beds", "Scout", "Monday", target=10, year=YEAR, week=WEEK)
		return frappe.get_doc("Production Plan Form", out["plan"])

	def _act(self, doc, action):
		return apply_workflow(frappe.get_doc("Production Plan Form", doc.name), action)

	def test_workflow_is_installed(self):
		wf = frappe.get_doc("Workflow", "Production Plan Approval")
		self.assertEqual(wf.document_type, "Production Plan Form")
		self.assertTrue(wf.is_active)
		self.assertEqual(
			{s.state for s in wf.states},
			{"Draft", "Pending Approval", "Approved", "Pending Verification", "Rejected", "Verified"},
		)
		self.assertTrue(frappe.get_meta("Production Plan Form").is_submittable)

	def test_full_flow_approve_then_verify(self):
		from upande_production.crop_production.doctype.production_plan_form.production_plan_form import (
			can_edit_plan,
			can_enter_actuals,
		)

		doc = self._plan()
		self.assertEqual(doc.workflow_state, "Draft")
		self.assertTrue(doc.company, "company comes from the greenhouse")
		self.assertTrue(can_edit_plan(doc))

		doc = self._act(doc, "Submit for Approval")
		self.assertEqual(doc.workflow_state, "Pending Approval")
		doc = self._act(doc, "Approve")
		self.assertEqual(doc.workflow_state, "Approved")
		self.assertEqual(doc.approved_by, frappe.session.user)
		self.assertTrue(doc.approved_on)
		self.assertFalse(can_edit_plan(doc))
		self.assertTrue(can_enter_actuals(doc))

		# actuals: every task done or skipped before verification; achievement follows actual / target
		doc = frappe.get_doc("Production Plan Form", doc.name)
		doc.tasks[0].actual = 8
		doc.tasks[0].status = "Done"
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.tasks[0].achievement, 80)

		doc = self._act(doc, "Submit for Verification")
		self.assertEqual(doc.workflow_state, "Pending Verification")
		doc = self._act(doc, "Verify")
		self.assertEqual(doc.workflow_state, "Verified")
		self.assertEqual(doc.docstatus, 1)
		self.assertEqual(doc.verified_by, frappe.session.user)

		# a verified (submitted) plan is locked for the board too
		with self.assertRaises(frappe.ValidationError):
			self.plan.add_task(self.house, "Late job", "Scout", "Tuesday", year=YEAR, week=WEEK)

	def test_reject_needs_a_comment(self):
		doc = self._act(self._plan(), "Submit for Approval")
		with self.assertRaises(frappe.ValidationError):
			self._act(doc, "Reject")
		frappe.db.set_value("Production Plan Form", doc.name, "manager_comments", "Targets too low")
		doc = self._act(doc, "Reject")
		self.assertEqual(doc.workflow_state, "Rejected")

	def test_verification_needs_every_task_finished(self):
		doc = self._act(self._act(self._plan(), "Submit for Approval"), "Approve")
		with self.assertRaises(frappe.ValidationError):
			self._act(doc, "Submit for Verification")

	def test_mobile_plan_action(self):
		from upande_production.mobile import crop_production as mobile

		doc = self._plan()
		body = {"name": doc.name, "action": "Submit for Approval"}
		with patch.object(frappe, "request", SimpleNamespace(get_json=lambda *a, **k: body), create=True):
			mobile.productionPlanAction()
		data = frappe.response.get("data") or {}
		self.assertEqual(data.get("status"), "success", data)
		self.assertEqual(data.get("workflow_state"), "Pending Approval")
		self.assertIn("Approve", data.get("actions") or [])

		body = {"name": doc.name, "action": "Reject", "rating": 3}
		with patch.object(frappe, "request", SimpleNamespace(get_json=lambda *a, **k: body), create=True):
			mobile.productionPlanAction()
		self.assertIn("comment", (frappe.response.get("data") or {}).get("error", "").lower())


@not_coexisting
class TestHeadSizeWithoutQuality(FrappeTestCase):
	"""Head size rules are upande_quality's; without it they read as 'not configured'."""

	def setUp(self):
		if frappe.db.exists("DocType", "Production Settings"):
			self.skipTest("upande_quality's Production Settings is on this site")

	def test_rules_are_a_noop(self):
		from upande_production.mobile import crop_production as mobile

		item = frappe.db.get_value("Item", {}, "name")
		self.assertFalse(mobile.quality_settings_has("enable_head_size_mandatory"))
		self.assertFalse(mobile.head_size_mandatory())
		self.assertEqual(mobile.default_head_size(), "")
		self.assertEqual(mobile.head_size_mandatory_rules(), (False, [], ""))
		self.assertEqual(mobile.head_size_rule(item, "Any Greenhouse"), (False, ""))
		self.assertFalse(mobile.variety_needs_head_size(item))
		self.assertEqual(mobile._harvest_item_group_configs(["item_group"]), [])
		self.assertEqual(mobile.resolve_item_group_stem_limit(item)[0], 0)

	def test_head_size_master_and_field_ship_with_production(self):
		self.assertEqual(frappe.db.get_value("DocType", "Head Size", "module"), "Crop Production")
		self.assertTrue(frappe.get_meta("Stock Entry").has_field("custom_head_size"))


class TestOldMobilePaths(FrappeTestCase):
	PORTED = ("productionPlanAction", "productionListCompanies", "productionListEmployees", "productionListTasks",
		"productionListFieldRejects", "productionGetPlanForm", "productionSavePlanForm", "productionUpdatePlanTask",
		"getGreenhouseData")
	# the post-harvest app's: production forwards the old paths and keeps none of their code
	FORWARDED = ("createHarvestStockEntry", "createGradingStockEntry", "fetchBucketContents", "getBucketStatus",
		"amendHarvestEntry", "productionListSeaFreightOrders", "productionMarkSeaFreightDone",
		"productionListUnderHarvestReasons", "productionListAudits", "productionGetAudit", "productionSaveAudit")
	# owned elsewhere: a site that still runs upande_agriculture keeps serving them itself
	NOT_PORTED = ("getProductionProjection", "updateRevisedForecast")

	def test_ported_endpoints_resolve(self):
		for name in self.PORTED:
			target = _hooked_override(f"upande_agriculture.mobile.api.{name}")
			self.assertEqual(target, f"upande_production.mobile.crop_production.{name}", name)
			fn = frappe.get_attr(target)
			self.assertIn(fn, frappe.whitelisted, f"{name} must be whitelisted")

	def test_post_harvest_paths_forward(self):
		from upande_production.mobile import crop_production as mobile
		from upande_production.production.logic import post_harvest

		self.assertEqual(set(self.FORWARDED), set(post_harvest.LEGACY_ENDPOINTS))
		for name in self.FORWARDED:
			target = _hooked_override(f"upande_agriculture.mobile.api.{name}")
			self.assertEqual(target, f"upande_production.mobile.post_harvest_paths.{name}", name)
			self.assertIn(frappe.get_attr(target), frappe.whitelisted, name)
			self.assertFalse(hasattr(mobile, name), f"{name} belongs to the post-harvest app")

	def test_week_forecast_is_production_s(self):
		target = _hooked_override("upande_agriculture.mobile.api.getWeekForecast")
		self.assertEqual(target, "upande_production.mobile.week_forecast.getWeekForecast")
		self.assertIn(frappe.get_attr(target), frappe.whitelisted)

	def test_owned_elsewhere_not_overridden(self):
		from upande_production.mobile import crop_production as mobile

		for name in self.NOT_PORTED:
			# another app may take the path (upande_crop_material_planning takes the forecast ones); never production
			target = _hooked_override(f"upande_agriculture.mobile.api.{name}") or ""
			self.assertFalse(target.startswith("upande_production."), f"{name} -> {target}")
			self.assertFalse(hasattr(mobile, name), f"{name} belongs to another app")

	def test_bucket_harvest_is_refused_without_a_post_harvest_app(self):
		if "upande_agriculture" in frappe.get_installed_apps():
			self.skipTest("upande_agriculture is installed: it records bucket harvests itself")
		from upande_production.mobile import post_harvest_paths as paths
		from upande_production.production.tests.post_harvest_fake import no_post_harvest_app

		body = {"sales_order": "SO-0001", "sales_order_item": "x", "item_code": "x", "quantity": 1}
		frappe.response.update({"message": None, "error": None})
		with no_post_harvest_app(), patch.object(frappe, "request", SimpleNamespace(get_json=lambda *a, **k: body), create=True):
			paths.createHarvestStockEntry()
		self.assertEqual(frappe.response.get("http_status_code"), 400)
		self.assertIn("post-harvest module", frappe.response.get("error") or "")
		self.assertTrue(frappe.response["data"]["needs_post_harvest"])
		frappe.response.pop("http_status_code", None)

	def test_forwarded_to_the_post_harvest_app(self):
		from upande_production.mobile import post_harvest_paths as paths
		from upande_production.production.tests.post_harvest_fake import OWNER_PATH, post_harvest_app

		with post_harvest_app(OWNER_PATH):
			self.assertEqual(paths.getBucketStatus(), {"bucket": "from post-harvest"})


@not_coexisting
class TestCropTypeMap(FrappeTestCase):
	"""A site's own crop types stay as they are and map to a section by data."""

	VALUE = "Zz Test Spray Rose"

	def setUp(self):
		from upande_production.summer_flowers import crop_type_map

		self.map = crop_type_map
		self.ps = frappe.db.get_value("Property Setter", crop_type_map.PROPERTY_SETTER, ["name", "value"], as_dict=True)
		self.section = frappe.db.get_value("Production Section", {}, "name")

	def tearDown(self):
		settings = frappe.get_single("Upande Production Settings")
		settings.set("crop_type_sections", [r for r in settings.crop_type_sections if r.crop_type != self.VALUE])
		settings.save(ignore_permissions=True)
		if self.ps:
			frappe.db.set_value("Property Setter", self.ps.name, "value", self.ps.value)
		else:
			frappe.db.delete("Property Setter", {"name": self.map.PROPERTY_SETTER})
		frappe.clear_cache(doctype="Crop Protocol")
		self.map.clear_cache()
		frappe.db.commit()

	def _map(self, section):
		settings = frappe.get_single("Upande Production Settings")
		settings.append("crop_type_sections", {"crop_type": self.VALUE, "section": section})
		settings.save(ignore_permissions=True)
		self.map.clear_cache()

	def test_unmapped_value_is_not_kept(self):
		self.assertFalse(self.map.is_kept(self.VALUE))
		self.assertIsNone(self.map.section_of(self.VALUE))

	def test_mapped_value_has_its_section_and_is_accepted(self):
		from upande_production.summer_flowers import production_bridge

		if not self.section:
			self.skipTest("no Production Section on this site")
		self._map(self.section)
		self.assertTrue(self.map.is_kept(self.VALUE))
		self.assertEqual(self.map.section_of(self.VALUE), self.section)
		self.assertEqual(production_bridge.section_for(self.VALUE, None), self.section)
		field = frappe.get_meta("Crop Protocol").get_field("crop_type")
		if field and field.fieldtype == "Select":
			options = (field.options or "").split("\n")
			self.assertIn(self.VALUE, options)
			for switch in self.map.SWITCH:
				self.assertIn(switch, options, "the form's own switch stays")

	def test_blank_section_is_kept_without_one(self):
		self._map(None)
		self.assertTrue(self.map.is_kept(self.VALUE))
		self.assertIsNone(self.map.section_of(self.VALUE))

	def test_kept_value_is_not_moved_to_the_switch(self):
		from upande_production.summer_flowers import protocol_merge

		name = frappe.db.get_value("Crop Protocol", {}, "name")
		if not name:
			self.skipTest("no Crop Protocol on this site")
		was = frappe.db.get_value("Crop Protocol", name, "crop_type")
		try:
			self._map(self.section)
			frappe.db.set_value("Crop Protocol", name, "crop_type", self.VALUE, update_modified=False)
			with patch.dict(protocol_merge.CROP_TYPE, {self.VALUE: "Roses"}):
				protocol_merge.move_crop_type_to_the_switch()
				protocol_merge.rescue_unmapped_crop_type()
			self.assertEqual(frappe.db.get_value("Crop Protocol", name, "crop_type"), self.VALUE)
		finally:
			frappe.db.set_value("Crop Protocol", name, "crop_type", was, update_modified=False)

	def test_seed_needs_a_crop_type_list(self):
		if frappe.db.table_exists("Crop Type"):
			self.skipTest("this site still has a Crop Type list")
		self.assertEqual(self.map.site_crop_types(), [])
		self.assertEqual(self.map.seed(), [])

	def test_sections_are_data(self):
		# the defaults are only defaults: every value maps through the settings rows
		self.assertNotIn(self.VALUE, self.map.DEFAULT_SECTIONS)
		self.assertEqual(json.loads(json.dumps(self.map.mapped())), self.map.mapped())
