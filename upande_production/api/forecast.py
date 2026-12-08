"""Desk API for forecast methods (Settings, Forecast) and for reviewing generated forecasts (the Forecast page).

* forecast_matrix: crops grouped by section, each with its method, the five methods and what each one lacks,
  its unit, container, losses % and "samples correct it", and its varieties with their overrides.
* save_crop_forecast / save_variety_forecast: a manager's choices (a method missing its inputs is refused).
* regenerate: run the generator for a section (and farm / block).
* forecast_review / save_forecast_weeks / set_forecast_lock: a forecast's weeks, overrides and lock.

Every endpoint returns data or {"error": msg} (envelope.run). Edits need a Production Manager.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import containers, crop_properties as cp, forecast as F
from upande_production.production.logic.settings import is_manager

FIELD_CROP = "Production Field Crop"
VARIETY = "Production Variety"
FORECAST = "Crop Forecast"


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can change forecasts."), frappe.PermissionError)


def _need_read(doctype):
	if not frappe.has_permission(doctype, "read"):
		frappe.throw(_("You are not permitted to see {0}.").format(doctype), frappe.PermissionError)


def _methods(crop_cfg, varieties):
	return [{"method": m, "missing": F.missing_inputs(m, crop_cfg, varieties)} for m in F.METHODS]


def _crop_row(name, section):
	cfg = F.crop_config(name)
	vs = F.crop_varieties(name)
	box = containers.of(section, name)
	default = F.default_method(cfg, vs)
	return {
		"name": name, "crop_name": cfg.get("crop_name") or name, "section": section,
		"method": cfg.get("forecast_method") or None, "default_method": default,
		"effective_method": cfg.get("forecast_method") or default,
		"methods": _methods(cfg, vs), "unit": cfg.get("harvest_uom") or None,
		"container": box["container"] if box["harvested"] else None, "weighed": bool(box["harvested"] and not box["container"]),
		"content_per_container": box["content"], "losses_pct": flt(cfg.get("forecast_losses_pct")),
		"samples_correct": cint(cfg.get("forecast_samples_correct")),
		"varieties": [{"name": v["name"], "variety_name": v.get("variety_name") or v["name"],
			"method": v.get("forecast_method") or None, "methods": _methods(cfg, [v])} for v in vs],
	}


@frappe.whitelist(methods=["POST"])
@run
def forecast_matrix():
	"""{sections: [{name, crops: [crop row]}], methods, can_edit}: every enabled section with its crops."""
	_need_read(FIELD_CROP)
	from upande_production.production.logic.settings import crop_allowed

	out, seen = [], set()
	for s in frappe.get_all("Production Section", filters={"enabled": 1}, pluck="name", order_by="sort_order asc, crop_name asc"):
		if not crop_allowed(s):
			continue
		crops = cp.crops_in_section(s)
		if crops:
			out.append({"name": s, "crops": [_crop_row(c, s) for c in crops]})
			seen.update(crops)
	rest = [c for c in frappe.get_all(FIELD_CROP, filters={"enabled": 1}, pluck="name", order_by="crop_name asc") if c not in seen]
	if rest:
		out.append({"name": None, "crops": [_crop_row(c, None) for c in rest]})
	return {"sections": out, "methods": list(F.METHODS), "can_edit": is_manager()}


def _check_method(method, cfg, varieties):
	if method and method not in F.METHODS:
		frappe.throw(_("{0} is not a forecast method.").format(method), frappe.ValidationError)
	missing = F.missing_inputs(method, cfg, varieties) if method else None
	if missing:
		frappe.throw(_("{0} cannot be used: {1}").format(method, missing), frappe.ValidationError)


@frappe.whitelist(methods=["POST"])
@run
def save_crop_forecast(field_crop, data):
	"""data = {method?, losses_pct?, samples_correct?}. A blank method goes back to the one the crop's data picks."""
	_need_manager()
	data = as_dict(data) or {}
	if not frappe.db.exists(FIELD_CROP, field_crop):
		frappe.throw(_("Crop {0} not found").format(field_crop), frappe.DoesNotExistError)
	upd = {}
	if "method" in data:
		_check_method(data["method"] or None, F.crop_config(field_crop), F.crop_varieties(field_crop))
		upd["forecast_method"] = data["method"] or None
	if "losses_pct" in data:
		v = flt(data["losses_pct"])
		if v < 0 or v > 100:
			frappe.throw(_("Losses must be between 0 and 100 %."), frappe.ValidationError)
		upd["forecast_losses_pct"] = v
	if "samples_correct" in data:
		upd["forecast_samples_correct"] = 1 if cint(data["samples_correct"]) else 0
	if upd:
		doc = frappe.get_doc(FIELD_CROP, field_crop)
		doc.update(upd)
		doc.flags.ignore_permissions = True
		doc.save()
	return _crop_row(field_crop, None)


@frappe.whitelist(methods=["POST"])
@run
def save_variety_forecast(variety, method=None):
	"""A variety's method override; blank = as the crop."""
	_need_manager()
	v = F.variety_data(variety)
	if not v:
		frappe.throw(_("Variety {0} not found").format(variety), frappe.DoesNotExistError)
	if method:
		cfg = F.crop_config(v["field_crop"]) if v.get("field_crop") else {}
		_check_method(method, cfg, [v])
	frappe.db.set_value(VARIETY, variety, "forecast_method", method or None)
	return {"name": variety, "method": method or None}


def _scope(crop, farm=None, block=None):
	from upande_production.production.logic.analytics import _scope_units

	return _scope_units(crop, farm or None, block or None)


@frappe.whitelist(methods=["POST"])
@run
def regenerate(crop, farm=None, block=None):
	"""Regenerate the section's unlocked forecasts (a farm or block narrows it). Returns the generator's summary."""
	_need_manager()
	units = _scope(crop, farm, block)
	if units is None:
		s = F.generate(crop=crop)
	else:
		s = {"written": [], "locked": [], "skipped": [], "by_method": {}, "by_crop": {}, "tree_fallback": []}
		for u in units:
			if not u:
				continue
			part = F.generate(crop=crop, unit=u)
			for k in ("written", "locked", "skipped", "tree_fallback"):
				s[k] += part[k]
			for k in ("by_method", "by_crop"):
				for m, q in part[k].items():
					s[k][m] = round(s[k].get(m, 0) + q, 2)
	return {"written": len(s["written"]), "locked": len(s["locked"]), "skipped": s["skipped"], "by_method": s["by_method"],
		"tree_fallback": s["tree_fallback"]}


def _week(r):
	return {"week_start": str(r.week_start), "iso_week": r.iso_week, "generated_qty": flt(r.generated_qty),
		"overridden": cint(r.overridden), "override_qty": flt(r.override_qty), "note": r.note or "",
		"expected_qty": flt(r.expected_qty)}


@frappe.whitelist(methods=["POST"])
@run
def forecast_review(crop, farm=None, block=None):
	"""{forecasts: [...], can_edit}: the section's forecasts on units that are not retired, narrowed by farm and block."""
	_need_read(FORECAST)
	from upande_production.production.logic.units import retired_units

	filters = {"crop": crop}
	units = _scope(crop, farm, block)
	if units is not None:
		filters["unit"] = ("in", list(units))
	gone = retired_units()
	out = []
	for name in frappe.get_all(FORECAST, filters=filters, pluck="name", order_by="unit asc, season desc"):
		d = frappe.get_doc(FORECAST, name)
		if d.unit in gone:
			continue
		out.append({"name": d.name, "unit": d.unit, "farm": d.farm, "field_crop": d.field_crop, "cycle": d.cycle,
			"season": d.season, "source": d.source, "method": d.get("method"), "uom": d.uom, "locked": cint(d.get("locked")),
			"basis": d.get("basis") or "", "generated_on": str(d.generated_on) if d.get("generated_on") else None,
			"total_expected": flt(d.total_expected), "weeks": [_week(r) for r in d.weeks]})
	return {"forecasts": out, "can_edit": is_manager()}


@frappe.whitelist(methods=["POST"])
@run
def save_forecast_weeks(name, weeks):
	"""weeks = [{week_start, overridden, override_qty, note}]: set the overrides and notes of those weeks."""
	_need_manager()
	weeks = as_dict(weeks) if isinstance(weeks, str) else (weeks or [])
	doc = frappe.get_doc(FORECAST, name)
	by_week = {getdate(r.week_start): r for r in doc.weeks}
	for w in weeks:
		w = as_dict(w) if isinstance(w, str) else w
		row = by_week.get(getdate(w.get("week_start")))
		if not row:
			frappe.throw(_("{0} has no week {1}").format(name, w.get("week_start")), frappe.ValidationError)
		row.overridden = 1 if cint(w.get("overridden")) else 0
		row.override_qty = flt(w.get("override_qty")) if row.overridden else 0
		row.note = (w.get("note") or "").strip() or None
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name, "total_expected": flt(doc.total_expected), "weeks": [_week(r) for r in doc.weeks]}


@frappe.whitelist(methods=["POST"])
@run
def set_forecast_lock(name, locked):
	"""Lock (the generator leaves it alone) or unlock a forecast."""
	_need_manager()
	frappe.db.set_value(FORECAST, name, "locked", 1 if cint(locked) else 0)
	return {"name": name, "locked": 1 if cint(locked) else 0}
