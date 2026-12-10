"""Desk API: add a crop cycle (new or already in production) and import many from a sheet."""

import frappe
from frappe import _

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import clear_block as clearing, cycle_requests, cycle_setup, field_crops, unit_changes, unit_groups
from upande_production.production.logic.settings import crop_allowed, is_manager


def _gate(crop=None):
	frappe.has_permission("Production Crop Cycle", "create", throw=True)
	if crop and not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
@run
def add_cycle(data):
	"""Create one cycle. data: unit, variety, protocol, start_date, area_ha, plant_count, and for a
	cycle already in production existing=1, planting_date, current_stage, last_flowering_date,
	last_harvest_date, last_season_yield_kg. Returns {name, warnings}; a block over capacity warns, never fails."""
	data = as_dict(data) or {}
	# the crop group the cycle will be in: its crop's (by the variety), else the block's
	field_crop = data.get("field_crop") or field_crops.from_variety(data.get("variety"))
	crop = unit_groups.cycle_group(field_crop, frappe.db.get_value("Production Unit", data.get("unit"), "crop"))
	_gate(crop)
	return cycle_setup.create_cycle(data)


@frappe.whitelist(methods=["POST"])
@run
def import_template(crop=None):
	"""The CSV template for a crop (avocado keeps its tree columns; other crops get item, protocol and start date)."""
	_gate(crop)
	return {"filename": "crop-cycles-template.csv", "columns": cycle_setup.template_columns(crop), "content": cycle_setup.template_csv(crop)}


@frappe.whitelist(methods=["POST"])
@run
def preview_import(crop, filename, content):
	"""Parse an uploaded CSV / XLSX (content = base64) and check every row; nothing is created."""
	_gate(crop)
	rows = cycle_setup.check_rows(crop, cycle_setup.parse_file(filename, content))
	return {"rows": rows, "ok": sum(1 for r in rows if not r["errors"]), "bad": sum(1 for r in rows if r["errors"])}


@frappe.whitelist(methods=["POST"])
@run
def import_cycles(crop, rows):
	"""Create the cycles of the (raw) rows a preview returned; rows that fail are reported, the rest are made."""
	_gate(crop)
	results = cycle_setup.import_rows(crop, as_dict(rows) or [])
	return {"results": results, "created": sum(1 for r in results if r["ok"])}


@frappe.whitelist(methods=["POST"])
@run
def update_cycle(name, data):
	"""Edit a cycle: block (until it has tasks), variety, protocol, start / planting date, area, plant count,
	expected harvest dates, status and notes. A manager's edit applies at once and returns {name, warnings, notes}
	(a changed protocol or start date on a running cycle re-plans from today and says so in `notes`). Anyone else
	who changes a protected field (setup, or closing) sends a request instead, with `reason` in data, and gets
	{request, pending: True}; the cycle stays as it was."""
	frappe.has_permission("Production Crop Cycle", "write", doc=name, throw=True)
	_gate_cycle(name)
	data = as_dict(data) or {}
	if not is_manager():
		changes = cycle_requests.diff(frappe.get_doc("Production Crop Cycle", name), data)
		if cycle_requests.touches_protected(changes, data):
			return cycle_requests.request_edit(name, data, data.get("reason"))
	return cycle_setup.update_cycle(name, {k: v for k, v in data.items() if k != "reason"})


def _gate_cycle(name):
	crop = frappe.db.get_value("Production Crop Cycle", name, "crop")
	if crop and not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)


def _gate_request(name):
	cycle, unit = frappe.db.get_value(cycle_requests.DT, name, ["cycle", "unit"]) or (None, None)
	if cycle and frappe.db.exists("Production Crop Cycle", cycle):  # a request about a deleted cycle has no crop to gate on
		_gate_cycle(cycle)
	elif unit:  # a split or merge: its unit's section
		crop = frappe.db.get_value("Production Unit", unit, "crop")
		if crop and not crop_allowed(crop):
			frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
@run
def delete_cycle(name, reason=None):
	"""Delete a cycle: a manager deletes it at once ({deleted}); anyone else sends a delete request with a reason
	({request, pending}). Refused when records exist against the cycle."""
	frappe.has_permission("Production Crop Cycle", "write", doc=name, throw=True)
	_gate_cycle(name)
	return cycle_requests.delete_cycle(name, reason)


@frappe.whitelist(methods=["POST"])
@run
def list_cycle_changes(status=None, crop=None):
	"""Change requests: all for managers, the caller's own for everyone else. {rows}."""
	frappe.has_permission(cycle_requests.DT, "read", throw=True)
	return {"rows": cycle_requests.list_requests(status, crop)}


@frappe.whitelist(methods=["POST"])
@run
def approve_cycle_change(name, apply_anyway=0):
	_gate_request(name)
	return cycle_requests.approve(name, apply_anyway)


@frappe.whitelist(methods=["POST"])
@run
def send_back_cycle_change(name, note):
	_gate_request(name)
	return cycle_requests.send_back(name, note)


@frappe.whitelist(methods=["POST"])
@run
def reject_cycle_change(name, note):
	_gate_request(name)
	return cycle_requests.reject(name, note)


@frappe.whitelist(methods=["POST"])
@run
def resubmit_cycle_change(name, data, reason=None):
	_gate_request(name)
	return cycle_requests.resubmit(name, as_dict(data) or {}, reason)


@frappe.whitelist(methods=["POST"])
@run
def withdraw_cycle_change(name):
	_gate_request(name)
	return cycle_requests.withdraw(name)


@frappe.whitelist(methods=["POST"])
@run
def get_cycle_for_edit(name):
	"""The editable fields of one cycle and `has_tasks` (the block cannot change once it has tasks)."""
	frappe.has_permission("Production Crop Cycle", "read", doc=name, throw=True)
	return cycle_setup.edit_info(name)


def _gate_unit(unit, perm):
	frappe.has_permission("Production Crop Cycle", perm, throw=True)
	crop = frappe.db.get_value("Production Unit", unit, "crop")
	if crop and not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
@run
def clear_block_preview(unit, on_date=None):
	"""What clearing the block would do: {running, planned_deleted, planned_closed, tasks_skipped, cycles, planned}."""
	_gate_unit(unit, "read")
	return clearing.preview(unit, on_date)


@frappe.whitelist(methods=["POST"])
@run
def clear_block(unit, on_date, reason, note=None):
	"""Clear a block (reason: Uprooted / Crop failed / Replanting / Other; a note is required for Other). A manager
	clears it at once and gets {cleared: {running_closed, planned_deleted, planned_closed, tasks_skipped,
	requests_rejected}}; anyone else sends a request and gets {request, pending: True}."""
	_gate_unit(unit, "write")
	if is_manager():
		return {"cleared": clearing.clear_block(unit, on_date, reason, note)}
	return cycle_requests.request_clear(unit, on_date, reason, note)


@frappe.whitelist(methods=["POST"])
@run
def cut_back(cycle, on_date):
	"""Cut back now (managers): close a running Interval cycle on `on_date` and start its next cycle that day, as
	marking its protocol's cutback task done does (production/logic/cutback.py). For blocks whose protocol has no
	cutback row. Returns {cycle, next, created, activated, due_for_uprooting, on_date}."""
	from upande_production.production.logic import cutback

	unit = frappe.db.get_value("Production Crop Cycle", cycle, "unit")
	if not unit:
		frappe.throw(_("Cycle {0} not found").format(cycle), frappe.DoesNotExistError)
	_gate_unit(unit, "write")
	if not is_manager():
		frappe.throw(_("Only a manager can cut a cycle back by hand; marking its cutback task done does it for anyone."),
			frappe.PermissionError)
	if not on_date:
		frappe.throw(_("Give the date the block was cut back."), frappe.ValidationError)
	return cutback.cut_back(cycle, on_date, source=_("Cut back now by {0}").format(frappe.session.user), manual=True)


def _gate_unit_change(units, perm="create"):
	"""Splits and merges are change requests: whoever may send one (supervisors, assistant managers, managers) may ask;
	the units' sections must be theirs."""
	frappe.has_permission(cycle_requests.DT, perm, throw=True)
	for unit in units:
		crop = frappe.db.get_value("Production Unit", unit, "crop")
		if crop and not crop_allowed(crop):
			frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)


@frappe.whitelist(methods=["POST"])
@run
def unit_change_info(unit):
	"""What the Split and Merge dialogs need: the unit's area, plants, child units and open cycles, the units it could
	merge with (same section, farm, type and parent), the tolerance and any split or merge already waiting on it."""
	frappe.has_permission("Production Unit", "read", throw=True)
	_gate_unit_change([unit], "read")
	return unit_changes.info(unit)


@frappe.whitelist(methods=["POST"])
@run
def split_unit(unit, data):
	"""Split a unit into new ones. data: results [{unit_name, area_ha, plant_count}] (two or more, adding up to the
	unit's area and plants within the tolerance), effective_date, reason, cycles (reopen | proportional | move),
	move_to (a new unit's name, for move) and children {child unit: new unit's name}. A manager's split applies at once
	({request, units, retired, ...}); anyone else's waits for a manager ({request, pending: True})."""
	_gate_unit_change([unit])
	return unit_changes.split(unit, as_dict(data) or {})


@frappe.whitelist(methods=["POST"])
@run
def merge_units(units, data):
	"""Merge units (two or more, of one section, farm, type and parent) into one. data: unit_name, effective_date,
	reason, cycles (reopen | move). A manager's merge applies at once; anyone else's waits for a manager."""
	units = as_dict(units) or []
	_gate_unit_change(units)
	return unit_changes.merge(units, as_dict(data) or {})
