"""Desk API for the casual labour roster and its KPIs. Every endpoint returns data or {"error": msg}."""

import frappe
from frappe import _

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import earned, labourers, people
from upande_production.production.logic.settings import can_see_pay


def _need(doctype, ptype="read"):
	frappe.has_permission(doctype, ptype, throw=True)


@frappe.whitelist(methods=["POST"])
@run
def list_labourers(crop, from_date=None, to_date=None, search="", department="", designation="", active=""):
	_need("Casual Labourer")
	return labourers.labourer_list(crop, from_date, to_date, search, department, designation, active)


@frappe.whitelist(methods=["POST"])
@run
def labourer_detail(crop, employee, from_date=None, to_date=None):
	_need("Casual Labourer")
	return labourers.labourer_detail(crop, employee, from_date, to_date)


@frappe.whitelist(methods=["POST"])
@run
def get_supervisor_options(crop=None, current=None):
	"""Same as the production API's supervisor options."""
	from upande_production.api import production

	return production.get_supervisor_options.__wrapped__(crop, current)


@frappe.whitelist(methods=["POST"])
@run
def candidate_employees(search="", department="", designation="", limit=200):
	"""Active employees not on the roster yet, for the picker; also the filter options."""
	_need("Casual Labourer", "create")
	return {"people": labourers.candidate_employees(search, department, designation, limit),
		**labourers.employee_filter_options()}


@frappe.whitelist(methods=["POST"])
@run
def add_labourers(employees, supervisor=None, crew=None):
	_need("Casual Labourer", "create")
	return labourers.add_labourers(as_dict(employees) or [], supervisor, crew)


@frappe.whitelist(methods=["POST"])
@run
def save_labourer(employee, active=None, supervisor=None, crew=None, targets=None):
	"""Update active / supervisor / crew / targets ([{operation, daily_target, uom}]); only keys sent change."""
	_need("Casual Labourer", "write")
	given = {"active": active, "supervisor": supervisor, "crew": crew, "targets": targets}
	sent = tuple(k for k, v in given.items() if v is not None or k in frappe.form_dict)
	rows = as_dict(targets) if targets is not None else []
	return labourers.save_labourer(employee, active, supervisor, crew, rows if isinstance(rows, list) else [], sent)


@frappe.whitelist(methods=["POST"])
@run
def remove_labourer(employee):
	_need("Casual Labourer", "delete")
	return labourers.remove_labourer(employee)


@frappe.whitelist(methods=["POST"])
@run
def people_labourers(crop=None, from_date=None, to_date=None):
	"""The Casual Labourers page: the roster with each person's figures, flags, block/activity shares and weekly strip."""
	_need("Casual Labourer")
	return people.labourer_people(crop or None, from_date or None, to_date or None)


@frappe.whitelist(methods=["POST"])
@run
def pay_vs_work(crop, from_date=None, to_date=None, farm=None, unit=None):
	"""Per person over the range: work done, earned by the work (qty x the operation's rate per unit), what Work
	Management paid and the difference. A view only: production never pays. Pay roles only."""
	_need("Casual Labour Work")
	if not can_see_pay():
		frappe.throw(_("You may not see pay figures."), frappe.PermissionError)
	return earned.pay_vs_work(crop, from_date or None, to_date or None, farm or None, unit or None)
