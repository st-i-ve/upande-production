"""Desk API for labour: Labour settings, the Work Management connection and attendance. Pay and rates are not
kept in production: Work Management holds them. Same envelope as api.production: data or {"error": msg}; changes
need a manager."""

import frappe
from frappe import _

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import attendance, labour, wm_bridge
from upande_production.production.logic.settings import is_manager, is_supervisor


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can do this."), frappe.PermissionError)


# -- settings and the connection -----------------------------------------------


def _mode() -> dict:
	"""The connection: mode (Built-in | Work Management), wm_installed, wm_inbound, can_connect, connected, advice,
	labour_in_work_management, message, advice_message, connected_on/by when connected, can_manage."""
	return {**labour.state(), "can_manage": is_manager()}


def _settings() -> dict:
	return {**labour.labour_settings(), "options": {k: list(v) for k, v in labour.OPTIONS.items()}, **_mode(),
		"term": labour.term()}


@frappe.whitelist(methods=["POST"])
@run
def labour_mode_status():
	return _mode()


@frappe.whitelist(methods=["POST"])
@run
def wm_bridge_status():
	"""The connection and, where WM is installed, what production cannot yet say for it: farms with no WM
	project, units with no warehouse (WM's block), operations with no WM activity. Read only."""
	return {**wm_bridge.status(), "can_manage": is_manager()}


@frappe.whitelist(methods=["POST"])
@run
def connect_work_management():
	"""Connect labour to Work Management (only when WM is installed and can receive tasks). Records who and when,
	and answers with the dry check of setup gaps."""
	_need_manager()
	labour.connect()
	return {**wm_bridge.status(), "can_manage": True}


@frappe.whitelist(methods=["POST"])
@run
def disconnect_work_management():
	"""Back to built-in labour. What was already sent stays in Work Management."""
	_need_manager()
	labour.disconnect()
	return _mode()


@frappe.whitelist(methods=["POST"])
@run
def wm_send_plan(plan):
	"""Send a plan's tasks that never reached Work Management (or failed) again."""
	_need_manager()
	frappe.has_permission("Production Work Plan", "write", doc=plan, throw=True)
	return wm_bridge.send_plan(plan)


@frappe.whitelist(methods=["POST"])
@run
def wm_plan_status(plans):
	"""What Work Management did with plans' tasks: {connected, tasks: {task row: {planner, state, quantity,
	fulfilled_qty, confirmed, paid, team_leader}}}. Read only on WM's side; refreshes the task rows' WM figures.
	Money only for viewers who may see pay."""
	plans = as_dict(plans) if isinstance(plans, str) and plans.startswith("[") else plans
	plans = [plans] if isinstance(plans, str) else list(plans or [])
	for p in plans:
		frappe.has_permission("Production Work Plan", "read", doc=p, throw=True)
	if not labour.connected():
		return {"connected": False, "tasks": {}}
	return {"connected": True, "tasks": wm_bridge.plan_status(plans)}


@frappe.whitelist(methods=["POST"])
@run
def get_labour_settings():
	return _settings()


@frappe.whitelist(methods=["POST"])
@run
def save_labour_settings(values):
	"""Only the Labour fields change; keys not sent stay as they are."""
	_need_manager()
	values = as_dict(values) or {}
	values.pop("labour_mode", None)  # changed only by connect / disconnect
	values.pop("term", None)  # read only: the resolved labour term
	unknown = set(values) - set(labour.DEFAULTS)
	if unknown:
		frappe.throw(_("Unknown setting: {0}").format(", ".join(sorted(unknown))), frappe.ValidationError)
	for key, val in values.items():
		if key in labour.OPTIONS and val not in labour.OPTIONS[key]:
			frappe.throw(_("{0} is not a valid {1}.").format(val, key), frappe.ValidationError)
	values = labour.clean_term_values(values)
	doc = frappe.get_doc("Upande Production Settings")
	doc.update(values)
	doc.save()
	return _settings()


# -- attendance --------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def attendance_day(date, farm=None):
	"""Every mark on the day (optionally one farm's): [{employee, employee_name, status, farm, note}]."""
	frappe.has_permission("Casual Labour Attendance", "read", throw=True)
	filters = {"date": date, **({"farm": farm} if farm else {})}
	rows = frappe.get_all("Casual Labour Attendance", filters=filters,
		fields=["name", "employee", "employee_name", "status", "farm", "note"], order_by="employee_name")
	return {"date": date, "rows": rows}


@frappe.whitelist(methods=["POST"])
@run
def mark_attendance(employees, date, status="Present", farm=None, note=None):
	if not is_supervisor():
		frappe.throw(_("You do not have permission to mark attendance."), frappe.PermissionError)
	names = attendance.mark(as_dict(employees) or [], date, status, farm, note)
	return {"marked": len(names), "names": names}
