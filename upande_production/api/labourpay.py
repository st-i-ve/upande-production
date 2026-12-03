"""Desk API for labour: Labour settings, the Work Management link and attendance. Pay and rates are not kept in
production: Work Management holds them. Same envelope as api.production: data or {"error": msg}; changes need a
manager."""

import frappe
from frappe import _

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import attendance, labour, wm_bridge
from upande_production.production.logic.settings import is_manager, is_supervisor


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can do this."), frappe.PermissionError)


# -- settings ----------------------------------------------------------------


def _mode() -> dict:
	return {"mode": labour.setting("labour_mode"), "wm_installed": labour.wm_installed(), "wm_active": labour.wm_active()}


def _settings() -> dict:
	return {**labour.labour_settings(), "options": {k: list(v) for k, v in labour.OPTIONS.items()}, **_mode()}


@frappe.whitelist(methods=["POST"])
@run
def labour_mode_status():
	return _mode()


@frappe.whitelist(methods=["POST"])
@run
def wm_bridge_status():
	"""What still needs mapping for production to drive Work Management: farms with a WM project, units with
	no warehouse (WM's block), operations with no WM activity (Task) yet."""
	return wm_bridge.status()


@frappe.whitelist(methods=["POST"])
@run
def wm_sync():
	"""Bring production's work rows in line with Work Management now (it also happens on its own)."""
	_need_manager()
	return {"synced": wm_bridge.reconcile()}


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
	unknown = set(values) - set(labour.DEFAULTS)
	if unknown:
		frappe.throw(_("Unknown setting: {0}").format(", ".join(sorted(unknown))), frappe.ValidationError)
	for key, val in values.items():
		if key in labour.OPTIONS and val not in labour.OPTIONS[key]:
			frappe.throw(_("{0} is not a valid {1}.").format(val, key), frappe.ValidationError)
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
