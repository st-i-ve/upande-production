from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.mobile import api
from upande_production.production.logic import field_crops, plans
from upande_production.production.logic.weeks import iso_of
from upande_production.production.tests.labour_mode import use_builtin_labour


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestMobileApi(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		# these tests re-key the same person on the same block and day; the duplicate guard has its own tests
		cls.addClassCleanup(frappe.db.set_single_value, "Upande Production Settings", "duplicate_rule", "Block")
		frappe.db.set_single_value("Upande Production Settings", "duplicate_rule", "Off")
		frappe.clear_document_cache("Upande Production Settings", "Upande Production Settings")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make(
			"Farm", farm_name="TM Farm", company=cls.company, abbreviation="TMF",
			farm_type=[{"farm_type": "Has Blocks"}],
		)
		cls.crop = _make(
			"Production Section", crop_name="TM Crop", crop_key="tm-crop", unit_label="Block", yield_uom="Kg"
		)
		cls.op = _make(
			"Field Operation", crop=cls.crop.name, operation_name="TM Weeding",
			category="Other", work_uom="Kg", default_rate=40,
		)
		cls.emp = _make(
			"Employee", first_name="TMEmp", gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company,
		)
		cls.unit = _make(
			"Production Unit", unit_name="TM Unit", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company,
		)

	@classmethod
	def tearDownClass(cls):
		# these tests commit (the endpoints commit), so remove every fixture explicitly
		frappe.set_user("Administrator")
		frappe.db.rollback()
		crop = cls.crop.name
		unit = cls.unit.name
		ccs = [c for c in [frappe.db.get_value("Production Unit", unit, "cost_center")] if c]
		ccs += frappe.get_all("Cost Center", filters={"cost_center_name": ("like", f"{crop}%")}, pluck="name")
		for dt in ("Casual Labour Work", "Production Harvest", "Yield Sample"):
			for n in frappe.get_all(dt, filters={"unit": unit}, pluck="name"):
				d = frappe.get_doc(dt, n)
				if d.docstatus == 1:
					d.flags.ignore_permissions = True
					d.cancel()
				frappe.delete_doc(dt, n, force=True, ignore_permissions=True)
		for n in frappe.get_all("Production Work Plan", filters={"crop": crop}, pluck="name"):
			frappe.delete_doc("Production Work Plan", n, force=True, ignore_permissions=True)
		for dt, filt in (
			("Production Crop Cycle", {"unit": unit}),
			("Production Protocol", {"crop": crop}),
			("Production Unit", {"name": unit}),
			("Field Operation", {"crop": crop}),
			("Production Section", {"name": crop}),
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

	def test_update_task_via_mobile(self):
		y, w = iso_of(today())
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		plan.append("tasks", {
			"unit": self.unit.name, "operation": self.op.name, "planned_qty": 10,
			"uom": "Kg", "rate": 40, "due_date": today(), "status": "Open",
		})
		plan.save()
		task = plan.tasks[-1].name
		res = self._call(api.productionUpdateTask, {
			"plan": plan.name, "task": task, "status": "Done",
			"entries": [{"employee": self.emp.name, "qty": 10}],
		})
		self.assertEqual(res["task"]["status"], "Done")
		self.assertEqual(len(res["work"]), 1)
		self.assertEqual(frappe.db.count("Casual Labour Work", {"plan": plan.name, "plan_task": task, "docstatus": 0, "approval_status": "Pending"}), 1)
		self.assertEqual(res["approval_status"], "Pending")
		self.assertEqual(res["task"]["pending_qty"], 10)
		self.assertEqual(res["task"]["done_qty"], 0)
		wk = self._call(api.productionGetWeekPlan, {"crop": self.crop.name, "farm": self.farm.name})
		self.assertEqual(wk["plan"], plan.name)
		t = next(t for t in wk["tasks"] if t["name"] == task)
		self.assertEqual(t["done_qty"], 0)
		self.assertEqual(t["pending_qty"], 10)

	def test_bad_status_returns_error(self):
		res = self._call(api.productionUpdateTask, {"plan": "x", "task": "y", "status": "Bogus"})
		self.assertIn("error", res)
		res = self._call(api.productionUpdateTask, {})
		self.assertIn("error", res)

	def _plan_with_task(self, **task):
		y, w = iso_of(today())
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		plan.append("tasks", {
			"unit": self.unit.name, "operation": self.op.name, "planned_qty": 10, "uom": "Kg",
			"rate": 40, "due_date": today(), "status": "Open", **task,
		})
		plan.save()
		return plan, plan.tasks[-1].name

	def test_update_task_with_crew_returns_entries(self):
		emp2 = _make(
			"Employee", first_name="TMEmpTwo", gender="Male", date_of_birth="1991-01-01",
			date_of_joining="2020-01-01", company=self.company,
		)
		self.addCleanup(lambda: frappe.delete_doc("Employee", emp2.name, force=True, ignore_permissions=True))
		plan, task = self._plan_with_task()
		res = self._call(api.productionUpdateTask, {
			"plan": plan.name, "task": task, "status": "Partly Done", "note": "rain",
			"entries": [{"employee": self.emp.name, "qty": 4, "hours": 3}, {"employee": emp2.name, "qty": 3}],
		})
		self.assertEqual(len(res["work"]), 2)
		self.assertEqual(res["task"]["pending_qty"], 7)
		self.assertEqual(len(res["entries"]), 2)
		self.assertEqual({e["approval_status"] for e in res["entries"]}, {"Pending"})
		self.assertEqual(res["task"]["note"], "rain")

	def test_plan_list_and_detail(self):
		plan, task = self._plan_with_task(due_date=add_days(today(), -3), supervisor=self.emp.name)
		y, w = iso_of(today())
		lst = self._call(api.productionListWeekPlans, {"crop": self.crop.name, "farm": self.farm.name})
		row = next(p for p in lst["plans"] if p["name"] == plan.name)
		self.assertTrue(row["is_current"])
		self.assertEqual(row["tasks_total"], len(plan.tasks))
		self.assertGreaterEqual(row["tasks_late"], 1)
		self.assertEqual(lst["current_plan"], plan.name)
		self._call(api.productionUpdateTask, {
			"plan": plan.name, "task": task, "status": "Done", "entries": [{"employee": self.emp.name, "qty": 10}],
		})
		det = self._call(api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		self.assertEqual(det["plan"], plan.name)
		self.assertEqual(det["tasks_pending_approval"], 1)
		blk = next(b for b in det["blocks"] if b["unit"] == self.unit.name)
		t = next(t for t in blk["tasks"] if t["name"] == task)
		self.assertEqual(t["pending_qty"], 10)
		self.assertEqual(t["supervisor_name"], self.emp.employee_name)
		self.assertEqual(t["entries"][0]["approval_status"], "Pending")
		other = self._call(api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w, "unit": "nope"})
		self.assertEqual(other["blocks"], [])

	def test_mine_filters_to_the_logged_in_supervisor(self):
		plan, mine_task = self._plan_with_task(supervisor=self.emp.name)
		other = _make(
			"Employee", first_name="TMOtherSup", gender="Male", date_of_birth="1992-01-01",
			date_of_joining="2020-01-01", company=self.company,
		)

		def drop_other():
			frappe.db.delete("Work Plan Task", {"supervisor": other.name})
			frappe.delete_doc("Employee", other.name, force=True, ignore_permissions=True)

		self.addCleanup(drop_other)
		plan.reload()
		plan.append("tasks", {
			"unit": self.unit.name, "operation": self.op.name, "planned_qty": 3, "uom": "Kg",
			"rate": 40, "due_date": today(), "status": "Open", "supervisor": other.name,
		})
		plan.save()
		y, w = iso_of(today())
		args = {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w}
		all_det = self._call(api.productionGetPlanDetail, args)
		self.assertFalse(all_det["mine"])
		# the user has no Employee yet: "mine" shows nothing
		none = self._call(api.productionGetPlanDetail, {**args, "mine": True})
		self.assertEqual((none["tasks_total"], none["blocks"], none["employee"]), (0, [], None))
		frappe.db.set_value("Employee", self.emp.name, "user_id", frappe.session.user)
		self.addCleanup(lambda: frappe.db.set_value("Employee", self.emp.name, "user_id", None))
		det = self._call(api.productionGetPlanDetail, {**args, "mine": True})
		self.assertEqual(det["employee"], self.emp.name)
		names = [t["name"] for b in det["blocks"] for t in b["tasks"]]
		self.assertIn(mine_task, names)
		self.assertTrue(all(t["supervisor"] == self.emp.name for b in det["blocks"] for t in b["tasks"]))
		self.assertEqual(det["tasks_total"], len(names))
		self.assertLess(det["tasks_total"], all_det["tasks_total"])
		lst = self._call(api.productionListWeekPlans, {"crop": self.crop.name, "farm": self.farm.name, "mine": True})
		row = next(p for p in lst["plans"] if p["name"] == plan.name)
		self.assertEqual(row["tasks_total"], det["tasks_total"])

	def test_add_task_validates_and_creates(self):
		y, w = iso_of(add_days(today(), 21))
		due = add_days(today(), 21)
		res = self._call(api.productionAddTask, {
			"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w, "unit": self.unit.name,
			"operation": self.op.name, "planned_qty": 5, "due_date": str(due), "supervisor": self.emp.name,
		})
		self.assertEqual(res["status"], "success")
		self.assertEqual(res["task"]["uom"], "Kg")
		self.assertEqual(res["task"]["status"], "Open")
		bad = self._call(api.productionAddTask, {
			"crop": self.crop.name, "year": y, "week": w, "unit": self.unit.name,
			"operation": self.op.name, "planned_qty": 5, "due_date": str(add_days(due, 30)),
		})
		self.assertIn("Due date", bad["error"])
		self.assertIn("error", self._call(api.productionAddTask, {
			"crop": self.crop.name, "unit": self.unit.name, "operation": self.op.name, "planned_qty": 0,
		}))

	def test_add_task_lands_on_the_cycle_picked(self):
		"""A block running two cycles (Hass and Fuerte): the task goes on the one the phone names."""
		made = []
		for d in (-60, -30):
			c = frappe.get_doc({"doctype": "Production Crop Cycle", "unit": self.unit.name, "crop": self.crop.name,
				"cycle_type": "Season", "start_date": add_days(today(), d), "status": "Active"})
			c.flags.ignore_validate = True
			c.insert(ignore_permissions=True)
			made.append(c.name)
		def drop():
			# the endpoint commits: remove the tasks on these cycles before the cycles themselves
			for t in frappe.get_all("Work Plan Task", filters={"cycle": ("in", made)}, pluck="name"):
				frappe.db.delete("Work Plan Task", t)
			for n in made:
				frappe.delete_doc("Production Crop Cycle", n, force=True, ignore_permissions=True)
			frappe.db.commit()
		self.addCleanup(drop)
		due = add_days(today(), 35)
		y, w = iso_of(due)
		body = {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w, "unit": self.unit.name,
			"operation": self.op.name, "planned_qty": 5, "due_date": str(due)}
		older = self._call(api.productionAddTask, {**body, "cycle": made[0]})
		self.assertEqual(older["status"], "success")
		self.assertEqual(frappe.db.get_value("Work Plan Task", older["task"]["name"], "cycle"), made[0])
		units = self._call(api.productionListUnits, {"crop": self.crop.name})
		listed = next(u for u in units if u["name"] == self.unit.name)
		self.assertEqual(sorted(c["name"] for c in listed["cycles"]), sorted(made))
		newest = self._call(api.productionAddTask, body)
		self.assertEqual(frappe.db.get_value("Work Plan Task", newest["task"]["name"], "cycle"), made[1])
		with patch.object(frappe.db, "rollback"):
			bad = self._call(api.productionAddTask, {**body, "cycle": "CYC-NOT-HERE"})
		self.assertIn("not running on this block", bad["error"])

	def test_add_task_refuses_an_inactive_supervisor(self):
		y, w = iso_of(add_days(today(), 21))
		due = add_days(today(), 21)
		frappe.get_doc({"doctype": "Production Supervisor", "employee": self.emp.name, "active": 0}).insert(ignore_permissions=True)
		with patch.object(frappe.db, "rollback"):  # the endpoint rolls back on an error; keep the class fixtures
			res = self._call(api.productionAddTask, {
				"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w, "unit": self.unit.name,
				"operation": self.op.name, "planned_qty": 5, "due_date": str(due), "supervisor": self.emp.name,
			})
		self.assertIn("active", res["error"])
		frappe.delete_doc("Production Supervisor", self.emp.name, force=True, ignore_permissions=True)

	def test_units_and_detail_carry_variety_and_stage_keys(self):
		units = self._call(api.productionListUnits, {"crop": self.crop.name})
		u = next(u for u in units if u["name"] == self.unit.name)
		for k in ("variety", "current_stage", "stage_day", "days_to_harvest", "pre_harvest_days", "in_pre_harvest"):
			self.assertIn(k, u)
		plan, task = self._plan_with_task(due_date=today(), supervisor=self.emp.name)
		y, w = iso_of(today())
		det = self._call(api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		blk = next(b for b in det["blocks"] if b["unit"] == self.unit.name)
		t = next(t for t in blk["tasks"] if t["name"] == task)
		for k in ("variety", "current_stage", "stage_day", "days_to_harvest", "pre_harvest_days", "in_pre_harvest"):
			self.assertIn(k, blk)
			self.assertIn(k, t)

	def test_plan_detail_and_blocks_carry_sub_crop_and_its_unit(self):
		from upande_production.mobile import harvest as mobile_harvest
		if not frappe.db.exists("UOM", "Pieces"):
			_make("UOM", uom_name="Pieces")
		fc = _make("Production Field Crop", crop_name="TM Rose", crop_group="Fruit Crops", harvest_uom="Kg")
		sub = _make("Production Sub Crop", sub_crop_name="TM Spray rose", field_crop=fc.name, harvest_uom="Pieces")
		self.addCleanup(lambda: frappe.db.delete("Work Plan Task", {"cycle": cyc.name}))
		self.addCleanup(lambda: [frappe.delete_doc(dt, n, force=True, ignore_permissions=True)
			for dt, n in (("Production Crop Cycle", cyc.name), ("Production Sub Crop", sub.name), ("Production Field Crop", fc.name))])
		cyc = frappe.get_doc({"doctype": "Production Crop Cycle", "unit": self.unit.name, "crop": self.crop.name,
			"cycle_type": "Season", "start_date": today(), "status": "Active"})
		cyc.flags.ignore_validate = True
		cyc.insert(ignore_permissions=True)
		frappe.db.set_value("Production Crop Cycle", cyc.name, {"field_crop": fc.name, "sub_crop": sub.name})
		plan, task = self._plan_with_task(due_date=today(), supervisor=self.emp.name, cycle=cyc.name)
		y, w = iso_of(today())
		with patch.object(field_crops, "has_field_crops", return_value=True):  # a section with several crops names them
			det = self._call(api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		blk = next(b for b in det["blocks"] if b["unit"] == self.unit.name)
		t = next(t for t in blk["tasks"] if t["name"] == task)
		self.assertEqual((t["field_crop"], t["sub_crop"], t["crop_label"]), ("TM Rose", "TM Spray rose", "TM Rose \u00b7 TM Spray rose"))
		det = self._call(api.productionGetPlanDetail, {"crop": self.crop.name, "farm": self.farm.name, "year": y, "week": w})
		t = next(t for t in next(b for b in det["blocks"] if b["unit"] == self.unit.name)["tasks"] if t["name"] == task)
		self.assertIsNone(t["crop_label"])  # this section has no varieties of its own: single-crop, no crop shown
		with patch.object(mobile_harvest, "_crate_units", return_value=[self.unit]):
			b = mobile_harvest.get_blocks(farm=self.farm.name)[0]
		self.assertEqual((b["field_crop"], b["sub_crop"], b["harvest_uom"]), ("TM Rose", "TM Spray rose", "Pieces"))
		self.assertIsNone(b["crop_label"])  # a single-crop section names no crop (no variety on this cycle)
		with patch.object(mobile_harvest, "_crate_units", return_value=[self.unit]), patch.object(field_crops, "has_field_crops", return_value=True):
			self.assertEqual(mobile_harvest.get_blocks(farm=self.farm.name)[0]["crop_label"], "TM Rose \u00b7 TM Spray rose")
		frappe.db.set_value("Production Sub Crop", sub.name, "harvest_uom", None)
		with patch.object(mobile_harvest, "_crate_units", return_value=[self.unit]):
			self.assertEqual(mobile_harvest.get_blocks(farm=self.farm.name)[0]["harvest_uom"], "Kg")

	def test_list_crops_only_lists_a_sections_own_crops(self):
		if not frappe.db.exists("Production Field Crop", "TM Other"):
			_make("Production Field Crop", crop_name="TM Other", crop_group="Fruit Crops", harvest_uom="Kg")
		self.addCleanup(lambda: frappe.delete_doc("Production Field Crop", "TM Other", force=True, ignore_permissions=True))
		rows = self._call(api.productionListCrops, {})
		mine = next(r for r in rows if r["name"] == self.crop.name)
		self.assertEqual(mine["field_crops"], [])  # a section with no crops is not given every crop

	def test_generate_plan_without_cycles_explains(self):
		res = self._call(api.productionGeneratePlan, {"crop": self.crop.name, "farm": self.farm.name})
		self.assertEqual(res["status"], "success")
		self.assertIsNotNone(res["plan"])

	def test_protocol_check_statuses(self):
		from upande_production.production.logic import analytics

		proto = _make(
			"Production Protocol", protocol_name="TM Proto", crop=self.crop.name, version_status="Active",
			key_activities=[{"operation": self.op.name, "week": 1, "planned_qty": 10}],
			cultural_activities=[{"operation": self.op.name, "schedule": "Interval", "interval_weeks": 1,
				"planned_qty": 5}],
		)
		start = frappe.utils.getdate(today())
		y, w = iso_of(start)
		cycle = _make(
			"Production Crop Cycle", unit=self.unit.name, crop=self.crop.name, start_date=add_days(start, -start.weekday()),
			protocol=proto.name, status="Active",
		)
		def cleanup():
			for dt in ("Casual Labour Work",):
				for n in frappe.get_all(dt, filters={"cycle": cycle.name}, pluck="name"):
					d = frappe.get_doc(dt, n)
					if d.docstatus == 1:
						d.cancel()
					frappe.delete_doc(dt, n, force=True, ignore_permissions=True)
			frappe.db.sql("delete from `tabWork Plan Task` where cycle = %s", cycle.name)
			frappe.delete_doc("Production Crop Cycle", cycle.name, force=True, ignore_permissions=True)
			frappe.delete_doc("Production Protocol", proto.name, force=True, ignore_permissions=True)
			frappe.db.commit()

		self.addCleanup(cleanup)
		res = analytics.protocol_check(self.crop.name, y, w)
		steps = res["blocks"][0]["steps"]
		self.assertEqual(len(steps), 2)
		self.assertEqual({s["status"] for s in steps}, {"not_planned"})
		self.assertEqual(res["totals"]["not_planned"], 2)
		plans.generate_week(plans.get_or_create_plan(self.crop.name, self.farm.name, y, w).name)
		res = self._call(api.productionProtocolCheck, {"crop": self.crop.name, "unit": self.unit.name})
		self.assertEqual(res["totals"]["steps"], 2)
		self.assertNotIn("not_planned", {s["status"] for s in res["blocks"][0]["steps"]})
		plan = frappe.get_doc("Production Work Plan", res["blocks"][0]["steps"][0]["plan"])
		t0 = next(t for t in plan.tasks if t.protocol_ref == res["blocks"][0]["steps"][0]["protocol_ref"])
		self._call(api.productionUpdateTask, {
			"plan": plan.name, "task": t0.name, "status": "Done", "entries": [{"employee": self.emp.name, "qty": 10}],
		})
		res = self._call(api.productionProtocolCheck, {"crop": self.crop.name, "unit": self.unit.name})
		self.assertEqual(res["totals"]["pending_approval"], 1)

	def test_protocol_check_cycleless_crop(self):
		frappe.db.set_value("Production Section", self.crop.name, "uses_crop_cycles", 0)
		try:
			res = self._call(api.productionProtocolCheck, {"crop": self.crop.name})
		finally:
			frappe.db.set_value("Production Section", self.crop.name, "uses_crop_cycles", 1)
			frappe.db.commit()
		self.assertEqual(res["blocks"], [])
		self.assertTrue(res["reason"])

	def test_casual_labourer_search(self):
		res = self._call(api.productionListCasualLabourers, {"search": "zzzz-none", "limit": 5})
		self.assertEqual(res, [])
