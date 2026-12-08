"""Production connected to Work Management: send and tag, read back, step aside.

TestConnectedFakeWM runs everywhere: Work Management (WM) is faked as installed with an inbound module whose
receive_tasks / task_status are recorded fakes, so the mapping, the row bookkeeping, the read-back and the labour
pages stepping aside are tested without WM. TestConnectedRealWM runs only where WM is installed with
work_management.inbound: a plan's save lands as a Draft planner tagged as Production, a resend is unchanged, a
change edits the Draft, a planner WM moved on refuses changes, task_status reads it back and a task removed while
Draft takes its planner with it.

Plans are committed (on_update runs the send), so fixtures are committed and removed in tearDownClass.
"""

import ast
import inspect
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import labourpay
from upande_production.mobile import api as mobile
from upande_production.production.logic import analytics, labour, wm_bridge, wm_pay, work
from upande_production.production.logic.weeks import iso_of, iso_week_bounds
from upande_production.production.tests.labour_mode import current_labour_mode, restore_labour_mode, set_labour_mode

WM = "work_management" in frappe.get_installed_apps()


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc


class _Fixtures:
	"""A farm, a crop with one operation, a unit with a warehouse and one without, an employee."""

	@classmethod
	def make_fixtures(cls, prefix):
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		for dt, name, extra in (("UOM", "Kg", {"uom_name": "Kg"}), ("Farm Type", "Has Blocks", {"name": "Has Blocks"})):
			if not frappe.db.exists(dt, name):
				_make(dt, **extra)
		tag = cls.tag = frappe.generate_hash(length=4).upper()
		cls.farm = _make("Farm", farm_name=f"{prefix} Farm {tag}", company=cls.company, abbreviation=f"{prefix[0]}{tag}",
			farm_type=[{"farm_type": "Has Blocks"}])
		wh = {"warehouse_name": f"{prefix} Block {tag}", "company": cls.company}
		if frappe.get_meta("Warehouse").has_field("custom_farm"):  # a site where the farm is mandatory on a warehouse
			wh["custom_farm"] = cls.farm.name
		cls.wh = _make("Warehouse", **wh)
		cls.crop = _make("Production Section", crop_name=f"{prefix} Crop {tag}", crop_key=f"{prefix.lower()}-{tag.lower()}",
			unit_label="Block", yield_uom="Kg")
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name=f"{prefix} Weeding {tag}", category="Other",
			work_uom="Kg", daily_target=10)
		cls.unit = _make("Production Unit", unit_name=f"{prefix}-{tag}", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company, warehouse=cls.wh.name)
		cls.bare_unit = _make("Production Unit", unit_name=f"{prefix}-NOWH-{tag}", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company)
		cls.emp = _make("Employee", first_name=f"{prefix}{tag}", gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company)
		cls.week = iso_of(today())

	@classmethod
	def drop_fixtures(cls, extra=()):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for p in frappe.get_all("Production Work Plan", filters={"crop": cls.crop.name}, pluck="name"):
			frappe.delete_doc("Production Work Plan", p, force=True, ignore_permissions=True)
		frappe.db.delete("Casual Labour Work", {"employee": cls.emp.name})
		for doc in (cls.unit, cls.bare_unit, cls.op, cls.crop, cls.emp, *extra, cls.wh, cls.farm):
			frappe.delete_doc(doc.doctype, doc.name, force=True, ignore_permissions=True)
		for cc in frappe.get_all("Cost Center", filters={"cost_center_name": ("like", f"%{cls.tag}%")},
				pluck="name", order_by="lft desc"):
			frappe.delete_doc("Cost Center", cc, force=True, ignore_permissions=True)
		frappe.db.commit()

	def _plan(self, *rows):
		year, wk = self.week
		plan = frappe.get_doc({"doctype": "Production Work Plan", "crop": self.crop.name, "farm": self.farm.name,
			"plan_year": year, "plan_week": wk, "tasks": [{"unit": (unit or self.unit).name, "operation": self.op.name,
				"planned_qty": qty, "uom": "Kg", "due_date": today(), "status": "Open"} for qty, unit in rows]})
		plan.insert(ignore_permissions=True)
		frappe.db.commit()
		return plan

	def _row(self, plan, i=0):
		return frappe.get_doc("Work Plan Task", plan.tasks[i].name)


class FakeInbound:
	"""receive_tasks / task_status as WM answers them, in memory."""

	def __init__(self):
		self.received, self.status_calls, self.n = [], [], 0
		self.planners = {}  # source_row -> {planner, workflow_state, quantity}
		self.answer = None  # force one answer (status, message) for every task

	def receive_tasks(self, source_app, tasks):
		self.received.append((source_app, [dict(t) for t in tasks]))
		out = []
		for t in tasks:
			ref = {k: t[k] for k in ("source_doctype", "source_name", "source_row")}
			if self.answer:
				out.append({**ref, **self.answer})
				continue
			cur = self.planners.get(t["source_row"])
			if not cur:
				self.n += 1
				cur = self.planners[t["source_row"]] = {"planner": f"WMP-{self.n}", "workflow_state": "Draft",
					"quantity": t["quantity"]}
				status = "created"
			elif cur["quantity"] == t["quantity"]:
				status = "unchanged"
			elif cur["workflow_state"] == "Draft":
				cur["quantity"], status = t["quantity"], "updated"
			else:
				out.append({**ref, "status": "refused", "planner": cur["planner"], "workflow_state": cur["workflow_state"],
					"message": f"Planner {cur['planner']} is {cur['workflow_state']} in Work Management"})
				continue
			out.append({**ref, "status": status, "planner": cur["planner"], "workflow_state": cur["workflow_state"]})
		return {"source_app": source_app, "results": out}

	def task_status(self, source_app, refs):
		self.status_calls.append((source_app, refs))
		names = {r["source_name"] for r in refs}
		tasks = []
		for plan in frappe.get_all("Production Work Plan", filters={"name": ("in", list(names))}, pluck="name"):
			for row in frappe.get_all("Work Plan Task", filters={"parent": plan}, pluck="name"):
				cur = self.planners.get(row)
				if cur:
					tasks.append({"source_doctype": "Work Plan", "source_name": plan, "source_row": row,
						"planner": cur["planner"], "workflow_state": cur["workflow_state"], "close_state": None,
						"quantity": cur["quantity"], "fulfilled_qty": cur.get("fulfilled", 0),
						"confirmed": cur.get("confirmed", {"quantity": 0, "amount": 0, "person_days": 0}),
						"paid": cur.get("paid", {"amount": 0, "person_days": 0}), "team_leader": None})
		return {"source_app": source_app, "tasks": tasks, "not_found": []}


class TestConnectedFakeWM(_Fixtures, IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.addClassCleanup(restore_labour_mode, current_labour_mode())
		cls.make_fixtures("WMF")
		cls.activity = _make("Task", subject=f"WMF activity {cls.tag}")
		frappe.db.set_value("Field Operation", cls.op.name, "wm_task", cls.activity.name)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		cls.drop_fixtures(extra=(cls.activity,))
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.fake = FakeInbound()
		self.patches = [patch.object(labour, "wm_installed", return_value=True),
			patch.object(labour, "inbound_available", return_value=True),
			patch.object(wm_bridge, "_inbound", side_effect=lambda fn: getattr(self.fake, fn)),
			# WM's planner table is not on this site: dropping is checked by call, not by delete
			patch.object(wm_bridge, "drop_planner")]
		for p in self.patches:
			p.start()
			self.addCleanup(p.stop)
		set_labour_mode(labour.CONNECTED)
		self.addCleanup(self._clean)

	def _clean(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for p in frappe.get_all("Production Work Plan", filters={"crop": self.crop.name}, pluck="name"):
			frappe.delete_doc("Production Work Plan", p, force=True, ignore_permissions=True)
		set_labour_mode(labour.BUILTIN)

	def test_save_sends_tagged_tasks(self):
		plan = self._plan((16, None))
		self.assertEqual(len(self.fake.received), 1)
		app, tasks = self.fake.received[0]
		start, end = iso_week_bounds(*self.week)
		self.assertEqual(app, "Production")
		self.assertEqual(tasks, [{"source_doctype": "Work Plan", "source_name": plan.name, "source_row": plan.tasks[0].name,
			"farm": self.farm.name, "block": self.wh.name, "task": self.activity.name, "quantity": 16.0,
			"from_date": str(start), "to_date": str(end), "requested_by": "Administrator"}])
		row = self._row(plan)
		self.assertEqual((row.wm_planner, row.wm_delivery_status, row.wm_state), ("WMP-1", "created", "Draft"))

	def test_resend_only_on_change_and_refusal_is_kept(self):
		plan = self._plan((16, None))
		plan.reload()
		plan.save(ignore_permissions=True)  # unchanged: no call
		self.assertEqual(len(self.fake.received), 1)
		plan.tasks[0].planned_qty = 20
		plan.save(ignore_permissions=True)
		self.assertEqual(len(self.fake.received), 2)
		self.assertEqual(self._row(plan).wm_delivery_status, "updated")
		# WM's users moved it on: a further change is refused, and the row says why
		self.fake.planners[plan.tasks[0].name]["workflow_state"] = "Pending Approval"
		plan.reload()
		plan.tasks[0].planned_qty = 30
		plan.save(ignore_permissions=True)
		row = self._row(plan)
		self.assertEqual((row.wm_delivery_status, row.wm_planner), ("refused", "WMP-1"))
		self.assertIn("Pending Approval", row.wm_delivery_message)
		plan.reload()
		plan.save(ignore_permissions=True)  # a refusal is not resent until the task changes again
		self.assertEqual(len(self.fake.received), 3)

	def test_setup_gap_is_noted_not_failed(self):
		plan = self._plan((5, self.bare_unit), (6, None))
		row = self._row(plan)
		self.assertEqual(row.wm_delivery_status, "error")
		self.assertIn("no warehouse", row.wm_delivery_message)
		self.assertEqual([t["source_row"] for t in self.fake.received[0][1]], [plan.tasks[1].name])
		self.assertEqual(self._row(plan, 1).wm_delivery_status, "created")
		# the manager's resend goes for rows that failed only; a refusal of the whole call (say, the user may not
		# raise planners in WM) lands on each row it carried, and nothing fails
		frappe.db.set_value("Work Plan Task", plan.tasks[1].name, "wm_delivery_status", "error")
		frappe.db.commit()
		with patch.object(FakeInbound, "receive_tasks", side_effect=frappe.PermissionError("Not permitted")):
			out = labourpay.wm_send_plan(plan.name)
		self.assertNotIn("error", out)
		self.assertEqual(out["sent"], 2)
		self.assertIn("no warehouse", self._row(plan).wm_delivery_message)
		self.assertEqual(self._row(plan, 1).wm_delivery_status, "error")
		self.assertIn("Not permitted", self._row(plan, 1).wm_delivery_message)
		self.assertEqual(self._row(plan, 1).wm_planner, "WMP-1")  # the planner it had is kept

	def test_removed_task_drops_its_planner(self):
		plan = self._plan((5, None), (6, None))
		gone = self._row(plan, 1).wm_planner
		plan.reload()
		plan.flags.ignore_permissions = True
		plan.remove(plan.tasks[1])
		plan.save()
		self.assertEqual([c.args[1] for c in wm_bridge.drop_planner.call_args_list], [gone])

	def test_read_back_fills_rows_and_person_days(self):
		plan = self._plan((16, None))
		row = plan.tasks[0].name
		self.fake.planners[row].update(workflow_state="Approved", fulfilled=12,
			confirmed={"quantity": 8, "amount": 640, "person_days": 2}, paid={"amount": 320, "person_days": 1})
		with patch.object(wm_bridge.settings, "can_see_pay", return_value=False):
			out = labourpay.wm_plan_status([plan.name])
		self.assertTrue(out["connected"])
		t = out["tasks"][row]
		self.assertEqual((t["state"], t["fulfilled_qty"], t["confirmed"]["person_days"]), ("Approved", 12, 2))
		self.assertNotIn("amount", t["confirmed"])
		self.assertNotIn("amount", t["paid"])
		r = self._row(plan)
		self.assertEqual((r.wm_state, r.wm_fulfilled_qty, r.wm_confirmed_qty, r.wm_person_days), ("Approved", 12, 8, 2))
		self.assertEqual((r.done_qty, r.pending_qty), (8, 4))
		# person-days of labour recorded in WM count beside production's own
		self.assertEqual(analytics._labour_by_unit([self.unit.name], today(), today()), {self.unit.name: 2})
		with patch.object(wm_bridge.settings, "can_see_pay", return_value=True):
			self.assertEqual(wm_bridge.plan_status([plan.name])[row]["paid"]["amount"], 320)
		# the schedule reads the same way, and never sends
		before = len(self.fake.received)
		wm_bridge.scheduled_refresh()
		self.assertEqual(len(self.fake.received), before)
		self.assertTrue(self.fake.status_calls)

	def test_labour_entry_steps_aside_field_work_stays(self):
		plan = self._plan((16, None))
		row = plan.tasks[0].name
		with self.assertRaises(labour.LabourInWorkManagement):
			work.record_task_work(plan.name, row, "In Progress", [{"employee": self.emp.name, "qty": 4}])
		frappe.db.rollback()
		res = work.record_task_work(plan.name, row, "Done", [])  # no crew asked for: it is in WM
		self.assertEqual(res["task"]["status"], "Done")
		self.assertTrue(res["labour_in_work_management"])
		self.assertFalse(frappe.db.exists("Casual Labour Work", {"plan": plan.name}))

	def test_phone_answers_carry_the_flag(self):
		mobile._run("t", lambda: {"x": 1})
		self.assertEqual(frappe.response["data"]["labour_in_work_management"], True)
		self.assertEqual(frappe.response["data"]["labour_message"], labour.MESSAGE)

		def refused():
			labour.refuse_if_connected("Unplanned work")

		mobile._run("t", refused)
		data = frappe.response["data"]
		self.assertTrue(data["labour_in_work_management"])
		self.assertIn("Work Management", data["error"])
		self.assertEqual(data["message"], data["error"])
		mobile.productionLabourMode()
		self.assertEqual(frappe.response["data"]["mode"], labour.CONNECTED)

	def test_status_and_connect(self):
		st = labourpay.labour_mode_status()
		self.assertEqual((st["mode"], st["connected"], st["advice"]), (labour.CONNECTED, True, False))
		set_labour_mode(labour.BUILTIN)
		st = labourpay.labour_mode_status()
		self.assertEqual((st["advice"], st["can_connect"]), (True, True))
		out = labourpay.connect_work_management()
		self.assertNotIn("error", out)
		self.assertTrue(out["connected"])
		for k in ("farms_unmapped", "units_without_warehouse", "operations_without_task"):
			self.assertIn(k, out)
		self.assertIn(self.bare_unit.name, [u["unit"] for u in out["units_without_warehouse"]])
		self.assertEqual(frappe.db.get_single_value("Upande Production Settings", "wm_connected_by"), "Administrator")
		self.assertNotIn("error", labourpay.disconnect_work_management())
		self.assertFalse(labour.connected())

	def test_built_in_sends_nothing(self):
		set_labour_mode(labour.BUILTIN)
		self._plan((16, None))
		self.assertEqual(self.fake.received, [])


class TestLegacyModes(IntegrationTestCase):
	def test_settle_legacy(self):
		self.addCleanup(set_labour_mode, current_labour_mode())
		with patch.object(labour, "wm_installed", return_value=True), \
				patch.object(labour, "inbound_available", return_value=False):
			set_labour_mode(labour.LEGACY_AUTO)
			labour.settle_legacy()
			self.assertEqual(labour.stored_mode(), labour.BUILTIN)
			self.assertTrue(labour.state()["advice"])
		with patch.object(labour, "wm_installed", return_value=True), \
				patch.object(labour, "inbound_available", return_value=True):
			set_labour_mode(labour.LEGACY_AUTO)
			labour.settle_legacy()
			self.assertEqual(labour.stored_mode(), labour.CONNECTED)
			labour.settle_legacy()  # idempotent
			self.assertEqual(labour.stored_mode(), labour.CONNECTED)
		set_labour_mode(labour.LEGACY_BUILTIN)
		labour.settle_legacy()
		self.assertEqual(labour.stored_mode(), labour.BUILTIN)

	def test_no_wm_import_at_load_and_no_wm_listeners(self):
		for mod in (wm_bridge, wm_pay, labour):
			top = [n for n in ast.parse(inspect.getsource(mod)).body if isinstance(n, (ast.Import, ast.ImportFrom))]
			self.assertFalse([n for n in top if "work_management" in ast.dump(n)], mod.__name__)
		# WM's own app may listen to its doctypes; production must not
		hooks = frappe.get_hooks("doc_events", app_name="upande_production")
		for dt in ("Work Management Actuals", "Work Management Assigner", "Work Management Planner", "Work Management Payment"):
			self.assertNotIn(dt, hooks)
		self.assertNotIn("upande_production.production.logic.wm_bridge.watch_request", frappe.get_hooks("before_request"))
		# nothing that drives WM's steps is left in the bridge
		for gone in ("submit_planner", "ensure_assignment", "push_actuals", "repush", "reconcile", "sync_actuals",
				"watch_request", "before_task_work", "before_unplanned_work", "on_wm_actuals", "terminal"):
			self.assertFalse(hasattr(wm_bridge, gone), gone)

	def test_paid_labour_is_none_without_wm(self):
		if WM:
			self.skipTest("Work Management is installed")
		self.assertFalse(wm_pay.available())
		self.assertEqual(wm_pay.paid_items(["X"], today(), today()), [])


class TestConnectedRealWM(_Fixtures, IntegrationTestCase):
	"""Against the real work_management.inbound. Skipped where WM (or its inbound module) is missing."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not WM or not labour.inbound_available():
			raise __import__("unittest").SkipTest("Work Management with work_management.inbound is not installed")
		frappe.set_user("Administrator")
		# registered first so it runs last: restoring the labour mode re-saves Work Management Settings,
		# which would write the test's WM Farm row back after tearDownClass removed it
		cls.addClassCleanup(cls._drop_wm_farm_rows)
		cls.addClassCleanup(restore_labour_mode, current_labour_mode())
		cls.make_fixtures("WMR")
		cls.project = _make("Project", project_name=f"WMR Project {cls.tag}", company=cls.company)
		cls.wm_farm_row = _make("WM Farm", parent="Work Management Settings", parenttype="Work Management Settings",
			parentfield="farms", farm=cls.farm.name, project=cls.project.name, idx=999)
		frappe.clear_document_cache("Work Management Settings", "Work Management Settings")
		if frappe.get_meta("Warehouse").has_field("custom_farm"):
			frappe.db.set_value("Warehouse", cls.wh.name, "custom_farm", cls.farm.name)
		# the activity is WM's: made here the way WM's users would, found by the operation's name
		cls.activity = _make("Task", subject=cls.op.operation_name, project=cls.project.name)
		start, end = iso_week_bounds(*cls.week)
		cls.mp = _make("Work Management Master Plan", farm=cls.farm.name, period_from=add_days(start, -7),
			period_to=add_days(end, 7), company=cls.company,
			activities=[{"task": cls.activity.name, "work_qty": 1000, "rate": 40, "cost": 100000, "consultant_state": "OK"}])
		frappe.db.set_value("Work Management Master Plan", cls.mp.name, "workflow_state", "Approved")
		labour.connect()
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		planners = frappe.get_all(wm_bridge.PLANNER, filters={"farm": cls.farm.name}, pluck="name")
		for p in planners:
			frappe.db.set_value(wm_bridge.PLANNER, p, "docstatus", 0, update_modified=False)
			frappe.delete_doc(wm_bridge.PLANNER, p, force=True, ignore_permissions=True)
		frappe.db.set_value("Work Management Master Plan", cls.mp.name, "docstatus", 0, update_modified=False)
		frappe.delete_doc("Work Management Master Plan", cls.mp.name, force=True, ignore_permissions=True)
		# by farm, not by row name: saving Work Management Settings renames its child rows, and a
		# left-behind row (farm and project deleted below) breaks WM's after_migrate on the next migrate
		frappe.db.delete("WM Farm", {"parent": "Work Management Settings", "farm": cls.farm.name})
		frappe.clear_document_cache("Work Management Settings", "Work Management Settings")
		cls.drop_fixtures(extra=(cls.activity, cls.project))
		super().tearDownClass()

	@classmethod
	def _drop_wm_farm_rows(cls):
		farm = getattr(getattr(cls, "farm", None), "name", None)
		if not farm:
			return
		frappe.db.delete("WM Farm", {"parent": "Work Management Settings", "farm": farm})
		frappe.clear_document_cache("Work Management Settings", "Work Management Settings")
		frappe.db.commit()

	def test_send_tag_resend_refuse_read_back_drop(self):
		plan = self._plan((0.5, None), (0.25, None))
		row = self._row(plan)
		if row.wm_delivery_status == "error":
			self.skipTest("this site's Work Management rules refuse the test task: " + (row.wm_delivery_message or ""))
		self.assertEqual((row.wm_delivery_status, row.wm_state), ("created", "Draft"), row.wm_delivery_message)
		p = frappe.db.get_value(wm_bridge.PLANNER, row.wm_planner, ["source_app", "source_doctype", "source_name",
			"source_row", "workflow_state", "farm", "block_section", "task", "quantity", "requested_by"], as_dict=True)
		self.assertEqual((p.source_app, p.source_doctype, p.source_name, p.source_row),
			("Production", "Work Plan", plan.name, row.name))
		self.assertEqual((p.workflow_state, p.farm, p.block_section, p.task, p.quantity),
			("Draft", self.farm.name, self.wh.name, self.activity.name, 0.5))
		self.assertEqual(frappe.db.get_value("Field Operation", self.op.name, "wm_task"), self.activity.name)

		# a change while Draft edits the same planner
		plan.reload()
		plan.tasks[0].planned_qty = 0.75
		plan.save(ignore_permissions=True)
		self.assertEqual(self._row(plan).wm_delivery_status, "updated")
		self.assertEqual(frappe.db.count(wm_bridge.PLANNER, {"source_name": plan.name, "source_row": row.name}), 1)

		# WM's users move it on; production can no longer change it
		frappe.db.set_value(wm_bridge.PLANNER, row.wm_planner, "workflow_state", "Pending Approval")
		plan.reload()
		plan.tasks[0].planned_qty = 1
		plan.save(ignore_permissions=True)
		self.assertEqual(self._row(plan).wm_delivery_status, "refused")
		self.assertEqual(frappe.db.get_value(wm_bridge.PLANNER, row.wm_planner, "quantity"), 0.75)

		# read back (production's rows only)
		out = wm_bridge.plan_status([plan.name], show_pay=False)
		self.assertEqual(out[row.name]["state"], "Pending Approval")
		self.assertEqual(self._row(plan).wm_state, "Pending Approval")

		# the second task is still a Draft: removing it from the plan removes its planner
		other = self._row(plan, 1).wm_planner
		plan.reload()
		plan.remove(plan.tasks[1])
		plan.save(ignore_permissions=True)
		self.assertFalse(frappe.db.exists(wm_bridge.PLANNER, other))

		# labour steps aside
		with self.assertRaises(labour.LabourInWorkManagement):
			work.record_task_work(plan.name, row.name, "In Progress", [{"employee": self.emp.name, "qty": 1}])
		frappe.db.rollback()
