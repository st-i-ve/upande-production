"""Generating a past week: tasks flagged past_planned (also before a cycle's schedule_from) and read only."""

from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.api import production as desk_api
from upande_production.mobile import api as mobile_api
from upande_production.production.logic import (analytics, past_tasks, plans, progress, schedule, supervisors,
	task_schedule, wm_bridge, work)
from upande_production.production.logic.weeks import iso_of
from upande_production.production.tests.labour_mode import use_builtin_labour

MSG = "This task is past its planned date and is read only."


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def _monday(d):
	d = getdate(d)
	return getdate(add_days(d, -d.weekday()))


class TestPastWeekPure(IntegrationTestCase):
	def test_flag_and_past_week(self):
		self.assertTrue(past_tasks.is_past_week(add_days(today(), -1)))
		self.assertFalse(past_tasks.is_past_week(today()))
		self.assertEqual(past_tasks.flag(today(), None, past_week=True), 1)
		self.assertEqual(past_tasks.flag(today(), add_days(today(), 1)), 1)  # before schedule_from
		self.assertEqual(past_tasks.flag(today(), today()), 0)
		self.assertEqual(past_tasks.flag(today()), 0)

	def test_key_ref(self):
		self.assertTrue(schedule.is_key_ref("CYC-1:row1:k"))
		self.assertFalse(schedule.is_key_ref("CYC-1:row1:0"))
		self.assertFalse(schedule.is_key_ref(None))

	def test_backfill_ignores_schedule_from(self):
		start = _monday(add_days(today(), -35))
		proto = frappe._dict(key_activities=[frappe._dict(name="k1", operation="Op", week=1, repeats="Every cycle")],
			cultural_activities=[])
		cyc = frappe._dict(name="X", start_date=start, cycle_no=1, schedule_from=today())
		self.assertEqual(schedule.due_items(cyc, proto, start, add_days(start, 6)), [])
		self.assertEqual([i["row"] for i in schedule.due_items(cyc, proto, start, add_days(start, 6), backfill=True)], ["k1"])

	def test_wm_never_sends_a_past_task(self):
		row = {"planned_qty": 5, "unit": "U", "operation": "O", "past_planned": 1}
		self.assertFalse(wm_bridge.needs_delivery(None, row))
		self.assertTrue(wm_bridge.needs_delivery(None, {**row, "past_planned": 0}))

	def test_step_status(self):
		t = frappe._dict(status="Open", deviation="", past_planned=1, pending_qty=0)
		self.assertEqual(analytics._step_status(t, getdate(add_days(today(), -20)), getdate(today())), "past_planned")


class TestPastWeekTasks(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make("Farm", farm_name="PW Farm", company=cls.company, abbreviation="PWF",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="PW Crop", crop_key="pw-crop", unit_label="Block", yield_uom="Kg")
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name="PW Spray", category="Other", work_uom="Kg")
		cls.emp = _make("Employee", first_name="PWEmp", gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company)
		cls.unit = _make("Production Unit", unit_name="PW Block", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company)
		cls.proto = _make("Production Protocol", protocol_name="PW Proto", crop=cls.crop.name, version_status="Active",
			key_activities=[{"operation": cls.op.name, "week": 1, "planned_qty": 10}],
			cultural_activities=[{"operation": cls.op.name, "schedule": "Interval", "interval_weeks": 1, "planned_qty": 5}])
		cls.start = _monday(add_days(today(), -35))  # week 1 of the cycle is five weeks back
		cls.cycle = _make("Production Crop Cycle", unit=cls.unit.name, crop=cls.crop.name, start_date=cls.start,
			protocol=cls.proto.name, status="Active")
		# a transferred cycle: nothing before today is planned by default
		frappe.db.set_value("Production Crop Cycle", cls.cycle.name, "schedule_from", today())

	def _past_plan(self):
		y, w = iso_of(self.start)
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		res = plans.generate_week_detail(plan.name)
		plan.reload()
		return plan, res

	def test_past_week_generates_flagged_tasks_before_schedule_from(self):
		plan, res = self._past_plan()
		self.assertTrue(res["past_week"])
		self.assertEqual(res["created"], 2)  # the key step and the weekly cultural step, both before schedule_from
		self.assertTrue(all(t.past_planned for t in plan.tasks))
		self.assertTrue(all(not t.awaiting_approval and not t.deviation for t in plan.tasks))
		self.assertEqual(sorted(schedule.is_key_ref(t.protocol_ref) for t in plan.tasks), [False, True])
		self.assertEqual(plans.generate_week_detail(plan.name)["created"], 0)  # idempotent

	def test_current_week_unchanged(self):
		y, w = iso_of(today())
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		res = plans.generate_week_detail(plan.name)
		self.assertFalse(res["past_week"])
		plan.reload()
		for t in plan.tasks:
			self.assertFalse(t.past_planned)
			self.assertGreaterEqual(getdate(t.due_date), getdate(today()))  # still no backlog before schedule_from

	def test_writes_refused(self):
		plan, _res = self._past_plan()
		row = plan.tasks[0]
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			work.record_task_work(plan.name, row.name, "Done", [{"employee": self.emp.name, "qty": 1}])
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			work.record_task_work(plan.name, row.name, "In Progress", [])
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			progress.log_progress(plan.name, row.name, notes="x")
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			task_schedule.move_task(plan.name, row.name, add_days(row.due_date, 1))
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			_make("Casual Labour Work", work_date=row.due_date, employee=self.emp.name, plan=plan.name,
				plan_task=row.name, unit=self.unit.name, cycle=self.cycle.name, operation=self.op.name, qty=1, uom="Kg")
		# however the plan is saved: a changed field, or an attempt to clear the flag
		doc = frappe.get_doc("Production Work Plan", plan.name)
		doc.tasks[0].planned_qty = 99
		with self.assertRaisesRegex(frappe.ValidationError, MSG):
			doc.save()
		doc = frappe.get_doc("Production Work Plan", plan.name)
		doc.tasks[0].past_planned = 0
		doc.save()
		self.assertEqual(frappe.db.get_value("Work Plan Task", doc.tasks[0].name, "past_planned"), 1)
		# the desk save endpoint refuses a change and lets an unchanged row through
		y, w = iso_of(self.start)
		with patch.object(frappe.db, "rollback"):
			out = desk_api.save_plan_tasks(self.crop.name, self.farm.name, y, w, [{"name": row.name, "planned_qty": 99}])
		self.assertEqual(out.get("error"), MSG)
		out = desk_api.save_plan_tasks(self.crop.name, self.farm.name, y, w, [{"name": row.name, "planned_qty": row.planned_qty}])
		self.assertNotIn("error", out)

	def test_supervisor_routing_skips_past_tasks(self):
		plan, _res = self._past_plan()
		with patch.object(supervisors, "route", return_value=self.emp.name):
			self.assertEqual(supervisors.fill_plan_tasks(plan), 0)

	def test_payloads_carry_the_flag(self):
		plan, _res = self._past_plan()
		y, w = iso_of(self.start)
		desk = desk_api.get_plan(self.crop.name, self.farm.name, y, w)
		self.assertTrue(all(t["past_planned"] == 1 for t in desk["tasks"]))
		self.assertEqual(sorted(t["is_key"] for t in desk["tasks"]), [False, True])

		def call(fn, payload):
			frappe.response.pop("data", None)
			with patch.object(frappe.local, "request", SimpleNamespace(get_json=lambda: payload), create=True), \
					patch.object(frappe.db, "rollback"), patch.object(frappe.db, "commit"):
				fn()
			return frappe.response["data"]

		wk = call(mobile_api.productionGetWeekPlan, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		self.assertTrue(wk["tasks"] and all(t["past_planned"] == 1 for t in wk["tasks"]))
		self.assertEqual(sorted(t["is_key"] for t in wk["tasks"]), [False, True])
		detail = call(mobile_api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		rows = [t for b in detail["blocks"] for t in b["tasks"]]
		self.assertTrue(rows and all(t["past_planned"] == 1 for t in rows))
		self.assertEqual((detail["tasks_past_planned"], detail["tasks_late"], detail["tasks_open"]), (2, 0, 0))
		upd = call(mobile_api.productionUpdateTask, {"plan": plan.name, "task": rows[0]["name"], "status": "Done"})
		self.assertEqual(upd.get("error"), MSG)
