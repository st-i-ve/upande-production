"""Throwaway end-to-end smoke of production connected to Work Management: send and tag, resend, refusal, read
back, drop of a Draft, labour stepping aside. Everything it makes is removed at the end (also on failure) and the
labour mode is put back as it was.

Needs a site with upande_production and a Work Management that has work_management.inbound. Run as
Administrator from the bench folder:

    bench --site mutara.local console
    >>> exec(open("apps/upande_production/scripts/wm_connection_smoke.py").read())

UNIT is a leaf Production Unit with a warehouse and a farm; WEEKS_AHEAD picks a future week with no plan for the
unit's crop and farm, so real plans are never touched.
"""

import frappe
from frappe.utils import add_days, today

from upande_production.mobile import api as mobile
from upande_production.production.logic import labour, wm_bridge, work
from upande_production.production.logic.weeks import iso_of, iso_week_bounds

UNIT = "P1-B1"
WEEKS_AHEAD = 8


def _say(*a):
	print("smoke:", *a)


def _check(cond, what):
	print(("  ok   " if cond else "  FAIL ") + what)
	if not cond:
		raise AssertionError(what)


def smoke():
	frappe.set_user("Administrator")
	_check(labour.wm_installed() and labour.inbound_available(), "Work Management with inbound is installed")
	prev = frappe.db.get_value("Singles", {"doctype": "Upande Production Settings", "field": "labour_mode"}, "value")
	unit = frappe.get_doc("Production Unit", UNIT)
	_check(bool(unit.warehouse and unit.farm), f"{UNIT} has a warehouse and a farm")
	op = frappe.get_all("Field Operation", filters={"crop": unit.crop}, fields=["name", "operation_name", "wm_task"],
		limit=1)[0]
	made, plan_name = [], None
	tag = frappe.generate_hash(length=4).upper()
	try:
		# WM's side of the setup, the way WM's users would make it (removed again below)
		project = wm_bridge.farm_projects().get(unit.farm)
		if not project:
			p = frappe.get_doc({"doctype": "Project", "project_name": f"WM smoke {tag}", "company": unit.company})
			p.insert(ignore_permissions=True)
			project = p.name
			made.append(("Project", project))
			row = frappe.get_doc({"doctype": "WM Farm", "parent": "Work Management Settings",
				"parenttype": "Work Management Settings", "parentfield": "farms", "farm": unit.farm,
				"project": project, "idx": 999})
			row.insert(ignore_permissions=True)
			made.append(("WM Farm", row.name))
			frappe.clear_document_cache("Work Management Settings", "Work Management Settings")
		task = frappe.db.get_value("Task", {"project": project, "subject": op.operation_name})
		if not task:
			t = frappe.get_doc({"doctype": "Task", "subject": op.operation_name, "project": project})
			t.insert(ignore_permissions=True)
			task = t.name
			made.append(("Task", task))
		year, week = iso_of(add_days(today(), 7 * WEEKS_AHEAD))
		while frappe.db.exists("Production Work Plan", {"crop": unit.crop, "farm": unit.farm, "plan_year": year,
				"plan_week": week}):
			year, week = iso_of(add_days(iso_week_bounds(year, week)[1], 1))
		start, end = iso_week_bounds(year, week)
		mp = frappe.get_doc({"doctype": "Work Management Master Plan", "farm": unit.farm, "company": unit.company,
			"period_from": add_days(start, -1), "period_to": add_days(end, 1),
			"activities": [{"task": task, "work_qty": 100, "rate": 1, "cost": 100, "consultant_state": "OK"}]})
		mp.insert(ignore_permissions=True)
		frappe.db.set_value(mp.doctype, mp.name, "workflow_state", "Approved")
		made.append((mp.doctype, mp.name))
		frappe.db.commit()

		_say("connect")
		st = labour.connect()
		_check(st["connected"] and st["labour_in_work_management"], "connected")
		frappe.db.commit()

		_say(f"plan {year}-W{week} on {UNIT}, operation {op.operation_name}")
		plan = frappe.get_doc({"doctype": "Production Work Plan", "crop": unit.crop, "farm": unit.farm,
			"plan_year": year, "plan_week": week, "tasks": [
				{"unit": unit.name, "operation": op.name, "planned_qty": q, "due_date": start, "status": "Open"}
				for q in (2, 1)]})
		plan.insert(ignore_permissions=True)
		plan_name = plan.name
		frappe.db.commit()
		rows = frappe.get_all("Work Plan Task", filters={"parent": plan.name}, order_by="idx",
			fields=["name", "wm_planner", "wm_delivery_status", "wm_delivery_message", "wm_state"])
		for r in rows:
			_say(r)
		_check(all(r.wm_delivery_status == "created" for r in rows), "both tasks created in WM")
		p = frappe.db.get_value(wm_bridge.PLANNER, rows[0].wm_planner, ["source_app", "source_doctype", "source_name",
			"source_row", "workflow_state", "quantity", "block_section", "task"], as_dict=True)
		_say(p)
		_check((p.source_app, p.source_doctype, p.source_name, p.source_row, p.workflow_state)
			== ("Production", "Work Plan", plan.name, rows[0].name, "Draft"), "planner is a Draft tagged as Production")

		plan.reload()
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		_check(frappe.db.count(wm_bridge.PLANNER, {"source_name": plan.name}) == 2, "a resave raised nothing new")

		plan.reload()
		plan.tasks[0].planned_qty = 3
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		_check(frappe.db.get_value("Work Plan Task", rows[0].name, "wm_delivery_status") == "updated"
			and frappe.db.get_value(wm_bridge.PLANNER, rows[0].wm_planner, "quantity") == 3, "a change edits the Draft")

		# a WM user submits it (stands in for WM's own screen)
		frappe.db.set_value(wm_bridge.PLANNER, rows[0].wm_planner, "workflow_state", "Pending Approval")
		plan.reload()
		plan.tasks[0].planned_qty = 4
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		r0 = frappe.db.get_value("Work Plan Task", rows[0].name, ["wm_delivery_status", "wm_delivery_message"], as_dict=True)
		_say(r0)
		_check(r0.wm_delivery_status == "refused", "once WM moved it on, production's change is refused")

		st = wm_bridge.plan_status([plan.name], show_pay=True)
		_say(st)
		_check(st[rows[0].name]["state"] == "Pending Approval", "task_status read back")
		frappe.db.commit()

		plan.reload()
		plan.remove(plan.tasks[1])
		plan.save(ignore_permissions=True)
		frappe.db.commit()
		_check(not frappe.db.exists(wm_bridge.PLANNER, rows[1].wm_planner), "a Draft leaves WM with its task")

		emp = frappe.db.get_value("Employee", {"status": "Active"})
		try:
			work.record_task_work(plan.name, rows[0].name, "In Progress", [{"employee": emp, "qty": 1}])
			_check(False, "crew entry refused")
		except labour.LabourInWorkManagement as e:
			frappe.db.rollback()
			_check(True, f"crew entry refused: {e}")
		mobile._run("smoke", lambda: {"ok": 1})
		_check(frappe.response["data"].get("labour_in_work_management") is True, "phone answers carry the flag")
		_say("all good")
	finally:
		frappe.db.rollback()
		if plan_name:
			for n in frappe.get_all(wm_bridge.PLANNER, filters={"source_name": plan_name}, pluck="name"):
				frappe.db.set_value(wm_bridge.PLANNER, n, "docstatus", 0, update_modified=False)
				frappe.delete_doc(wm_bridge.PLANNER, n, force=True, ignore_permissions=True)
			frappe.db.set_value("Production Work Plan", plan_name, "docstatus", 0, update_modified=False)
			labour._write({"labour_mode": labour.BUILTIN})  # deleting the plan must not touch WM again
			frappe.delete_doc("Production Work Plan", plan_name, force=True, ignore_permissions=True)
		for dt, name in reversed(made):
			if dt == "WM Farm":
				frappe.db.delete("WM Farm", {"name": name})
				frappe.clear_document_cache("Work Management Settings", "Work Management Settings")
				continue
			if frappe.db.exists(dt, name):
				frappe.db.set_value(dt, name, "docstatus", 0, update_modified=False)
				frappe.delete_doc(dt, name, force=True, ignore_permissions=True)
		frappe.db.set_value("Field Operation", op.name, "wm_task", op.wm_task, update_modified=False)
		labour._write({"labour_mode": prev or labour.BUILTIN, "wm_connected_on": None, "wm_connected_by": None})
		frappe.db.commit()
		_say("cleaned up; labour mode back to", prev or labour.BUILTIN)


smoke()
