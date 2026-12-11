"""The supervisor phone app plans for every crop, not only crops harvested in containers.

get_crops(mode="plan") lists every enabled section the user may see (roses, summer flowers ... beside avocado), and
the planning endpoints the app calls (week plans, generate, detail, add task, unplanned work, sent back, approvals,
progress, protocol check) work for a section that is not harvested in containers.
"""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.mobile import api, approvals as mobile_approvals, harvest as mobile_harvest, progress as mobile_progress
from upande_production.production.logic import approvals, containers, harvest as H
from upande_production.production.logic.weeks import iso_of
from upande_production.production.tests.labour_mode import use_builtin_labour
from upande_production.production.tests.role_limits import limit_role, unlimit


class TestVisibleSections(TestCase):
	def test_unlimited_keeps_every_section_in_order(self):
		self.assertEqual(mobile_harvest.visible_sections(["B", "A", "C"], None), ["B", "A", "C"])

	def test_limited_keeps_only_the_allowed_in_order(self):
		self.assertEqual(mobile_harvest.visible_sections(["B", "A", "C"], {"C", "B"}), ["B", "C"])

	def test_limited_to_none_lists_nothing(self):
		self.assertEqual(mobile_harvest.visible_sections(["A"], set()), [])


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert(ignore_permissions=True)
	return doc


class TestPlanAnyCrop(IntegrationTestCase):
	"""A section like roses or summer flowers: runs cycles, has protocols, is not harvested in containers."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		frappe.set_user("Administrator")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make("Farm", farm_name="PAC Farm", company=cls.company, abbreviation="PACF",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="PAC Flowers", crop_key="pac-flowers", unit_label="Bed",
			yield_uom="Kg", uses_crop_cycles=1, sort_order=0)
		cls.hidden = _make("Production Section", crop_name="PAC Hidden", crop_key="pac-hidden", unit_label="Bed",
			yield_uom="Kg", uses_crop_cycles=1, sort_order=0)
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name="PAC Disbudding", category="Other",
			work_uom="Kg")
		cls.emp = _make("Employee", first_name="PACEmp", gender="Female", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company)
		cls.unit = _make("Production Unit", unit_name="PAC Bed 1", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company)
		cls.proto = _make("Production Protocol", protocol_name="PAC Proto", crop=cls.crop.name, version_status="Active",
			cultural_activities=[{"operation": cls.op.name, "schedule": "Interval", "interval_weeks": 1, "planned_qty": 5}])
		start = getdate(today())
		cls.cycle = _make("Production Crop Cycle", unit=cls.unit.name, crop=cls.crop.name,
			start_date=add_days(start, -start.weekday()), protocol=cls.proto.name, status="Active")
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		crop, unit = cls.crop.name, cls.unit.name
		ccs = [c for c in [frappe.db.get_value("Production Unit", unit, "cost_center")] if c]
		ccs += frappe.get_all("Cost Center", filters={"cost_center_name": ("like", "PAC %")}, pluck="name")
		for n in frappe.get_all("Task Progress Log", filters={"crop": crop}, pluck="name"):
			frappe.delete_doc("Task Progress Log", n, force=True, ignore_permissions=True)
		for n in frappe.get_all("Casual Labour Work", filters={"unit": unit}, pluck="name"):
			d = frappe.get_doc("Casual Labour Work", n)
			if d.docstatus == 1:
				d.flags.ignore_permissions = True
				d.cancel()
			frappe.delete_doc("Casual Labour Work", n, force=True, ignore_permissions=True)
		for n in frappe.get_all("Production Work Plan", filters={"crop": crop}, pluck="name"):
			frappe.delete_doc("Production Work Plan", n, force=True, ignore_permissions=True)
		for dt, filt in (
			("Production Crop Cycle", {"unit": unit}),
			("Production Protocol", {"crop": crop}),
			("Production Unit", {"name": unit}),
			("Field Operation", {"crop": crop}),
			("Production Section", {"name": ("in", [crop, cls.hidden.name])}),
			("Employee", {"name": cls.emp.name}),
			("Farm", {"name": cls.farm.name}),
		):
			for n in frappe.get_all(dt, filters=filt, pluck="name"):
				frappe.delete_doc(dt, n, force=True, ignore_permissions=True)
		for n in ccs:
			if frappe.db.exists("Cost Center", n) and not frappe.db.exists("Cost Center", {"parent_cost_center": n}):
				frappe.delete_doc("Cost Center", n, force=True, ignore_permissions=True)
		frappe.db.commit()
		super().tearDownClass()

	def _call(self, fn, payload):
		frappe.response.pop("data", None)
		with patch.object(frappe.local, "request", SimpleNamespace(get_json=lambda: payload), create=True):
			fn()
		return frappe.response["data"]

	def _ok(self, res):
		self.assertIsInstance(res, dict)
		self.assertNotIn("error", res, res)
		return res

	# ------------------------------------------------------------ the crop chooser

	def test_section_is_not_harvested_in_containers(self):
		self.assertFalse(containers.harvests_in_containers(self.crop.name))
		self.assertNotIn(self.crop.name, H.crate_crops() or [])

	def test_plan_mode_lists_every_crop_default_mode_only_container_crops(self):
		plan = {c["name"]: c for c in mobile_harvest.get_crops(mode="plan")}
		self.assertIn(self.crop.name, plan)
		row = plan[self.crop.name]
		self.assertEqual(row["crop_key"], "pac-flowers")
		self.assertEqual(row["label"], "PAC Flowers")
		self.assertIsNone(row["container"])
		self.assertIn("icon_key", row)
		self.assertNotIn(self.crop.name, {c["name"] for c in mobile_harvest.get_crops()})
		self.assertFalse(any("icon_key" in c for c in mobile_harvest.get_crops()))  # the default answer is unchanged
		# every container crop the default lists is in the plan list too
		self.assertLessEqual({c["name"] for c in mobile_harvest.get_crops()}, set(plan))

	def test_plan_mode_follows_section_order(self):
		frappe.db.set_value("Production Section", self.hidden.name, "sort_order", -1)
		self.addCleanup(frappe.db.set_value, "Production Section", self.hidden.name, "sort_order", 0)
		names = [c["name"] for c in mobile_harvest.get_crops(mode="plan")]
		self.assertLess(names.index(self.hidden.name), names.index(self.crop.name))

	def test_plan_mode_skips_disabled_sections(self):
		frappe.db.set_value("Production Section", self.hidden.name, "enabled", 0)
		self.addCleanup(frappe.db.set_value, "Production Section", self.hidden.name, "enabled", 1)
		self.assertNotIn(self.hidden.name, {c["name"] for c in mobile_harvest.get_crops(mode="plan")})

	def test_plan_mode_respects_sections_a_role_may_see(self):
		role = "PAC Limited Role"
		if not frappe.db.exists("Role", role):
			_make("Role", role_name=role, desk_access=1)
		user = "pac.limited@example.com"
		if not frappe.db.exists("User", user):
			_make("User", email=user, first_name="PAC", send_welcome_email=0, roles=[{"role": role}])
		rows = limit_role(role, self.crop.name)
		self.addCleanup(lambda: (unlimit(rows), frappe.delete_doc("User", user, force=True, ignore_permissions=True),
			frappe.db.commit()))
		frappe.set_user(user)
		try:
			names = {c["name"] for c in mobile_harvest.get_crops(mode="plan")}
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(names, {self.crop.name})
		self.assertIn(self.hidden.name, {c["name"] for c in mobile_harvest.get_crops(mode="plan")})

	# ------------------------------------------------------------ the plan screens on that crop

	def test_phone_plan_flow_on_a_crop_without_containers(self):
		crop, farm = self.crop.name, self.farm.name
		y, w = iso_of(today())
		weeks = self._ok(self._call(api.productionListWeekPlans, {"crop": crop}))
		self.assertEqual(weeks["crop"], crop)

		gen = self._ok(self._call(api.productionGeneratePlan, {"crop": crop, "year": y, "week": w}))
		self.assertTrue(gen["plan"])
		self.assertGreaterEqual(gen["created"], 1, gen)  # the interval step of the cycle's protocol
		self.assertEqual(frappe.db.get_value("Production Work Plan", gen["plan"], "farm"), farm)  # the crop's one farm

		units = self._call(api.productionListUnits, {"crop": crop})
		self.assertIn(self.unit.name, {u["name"] for u in units})
		ops = self._call(api.productionListOperations, {"crop": crop})
		self.assertIn(self.op.name, {o["name"] for o in ops})

		added = self._ok(self._call(api.productionAddTask, {"crop": crop, "unit": self.unit.name, "operation": self.op.name,
			"planned_qty": 3, "year": y, "week": w, "due_date": today()}))
		self.assertEqual(added["plan"], gen["plan"])
		self.assertEqual(added["task"]["cycle"], self.cycle.name)

		detail = self._ok(self._call(api.productionGetPlanDetail, {"crop": crop, "year": y, "week": w}))
		self.assertEqual(detail["plan"], gen["plan"])
		tasks = [t for b in detail["blocks"] for t in b["tasks"]]
		self.assertGreaterEqual(len(tasks), 2)
		self.assertTrue(any(t["from_protocol"] for t in tasks))

		weeks = self._ok(self._call(api.productionListWeekPlans, {"crop": crop}))
		self.assertEqual(weeks["current_plan"], gen["plan"])
		self.assertGreaterEqual(weeks["plans"][0]["tasks_total"], 2)

		check = self._ok(self._call(api.productionProtocolCheck, {"crop": crop, "year": y, "week": w}))
		self.assertIsNone(check["reason"])
		self.assertGreaterEqual(check["totals"]["steps"], 1)

		task = added["task"]["name"]
		log = self._call(mobile_progress.productionLogProgress, {"plan": gen["plan"], "task": task, "notes": "Half done",
			"qty": 1})
		self.assertEqual(self._ok(log)["status"], "success")
		logs = self._ok(self._call(mobile_progress.productionListProgress, {"plan": gen["plan"], "task": task}))
		self.assertEqual(len(logs["logs"]), 1)

		done = self._ok(self._call(api.productionUpdateTask, {"plan": gen["plan"], "task": task, "status": "Done",
			"entries": [{"employee": self.emp.name, "qty": 3}]}))
		work = done["work"]
		self.assertEqual(len(work), 1)

		unplanned = self._ok(self._call(api.productionRecordUnplannedWork, {"unit": self.unit.name,
			"operation": self.op.name, "entries": [{"employee": self.emp.name, "qty": 2}], "work_date": add_days(today(), -1)}))
		self.assertEqual(len(unplanned["work"]), 1)

		queue = self._ok(self._call(mobile_approvals.productionListApprovals, {"crop": crop, "queue": "approve"}))
		listed = {e["name"] for g in queue["groups"] for e in g["entries"]}
		self.assertLessEqual(set(work) | set(unplanned["work"]), listed)

		approvals.send_back(unplanned["work"], "Wrong bed")
		frappe.db.commit()
		back = self._ok(self._call(api.productionListSentBack, {"crop": crop}))
		self.assertEqual(back["count"], 1)

		approved = self._ok(self._call(mobile_approvals.productionApproveWork, {"names": work, "unchecked_ok": 1}))
		self.assertEqual(approved["approved"], work)
