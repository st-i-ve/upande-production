"""Generic dry matter tests (crops with dry_matter_testing on). Avocado keeps its own Maturity Test."""

import frappe

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import drymatter as logic
from upande_production.production.logic import sampling
from upande_production.production.logic.units import unit_filter


def _shape(r, samples=None):
	out = {k: r.get(k) for k in (
		"name", "unit", "cycle", "crop", "variety", "test_date", "tested_on", "tested_by",
		"avg_pct", "target_pct", "ready", "stage", "sampling_method", "calculation", "instrument",
	)}
	out["ready"] = bool(out["ready"])
	if samples is not None:
		out["samples"] = samples.get(r.name, [])
	return out


@frappe.whitelist(methods=["POST"])
@run
def list_tests(crop, unit=None):
	frappe.has_permission("Dry Matter Test", "read", throw=True)
	filters = {"crop": crop}
	if unit:
		filters["unit"] = unit
	else:
		filters = unit_filter(filters)
	rows = frappe.get_all(
		"Dry Matter Test", filters=filters, fields=["*"], order_by="test_date desc, creation desc", limit=500
	)
	samples = {}
	for s in frappe.get_all(
		"Dry Matter Sample", filters={"parenttype": "Dry Matter Test", "parent": ("in", [r.name for r in rows] or [""])},
		fields=["parent", "sample_no", "dry_matter_pct", "fresh_g", "dry_g", "dish_g"], order_by="idx asc",
	):
		samples.setdefault(s.parent, []).append({"sample_no": s.sample_no, "dry_matter_pct": s.dry_matter_pct,
			"fresh_g": s.fresh_g or None, "dry_g": s.dry_g or None, "dish_g": s.dish_g or None})
	return {"rows": [_shape(r, samples) for r in rows]}


@frappe.whitelist(methods=["POST"])
@run
def list_due(crop):
	"""Blocks whose variety is tested for dry matter and where each stands against its sampling stage."""
	frappe.has_permission("Dry Matter Test", "read", throw=True)
	out = logic.due_rows(crop)
	# each block's default method: that of its variety's crop (see logic/sampling.py)
	by_variety = {}
	for r in out["rows"]:
		v = r.get("variety")
		if v not in by_variety:
			by_variety[v] = sampling.default_method(sampling.DRY_MATTER_TEST, variety=v) if v else \
				sampling.default_method(sampling.DRY_MATTER_TEST)
		r["sampling_method"] = by_variety[v]
	return out


@frappe.whitelist(methods=["POST"])
@run
def list_methods(crop=None):
	"""The methods a dry matter test can use ({name, method_name, sampling_type, calculation, result_uom, instrument}) and
	the default when nothing narrower is known."""
	frappe.has_permission("Dry Matter Test", "read", throw=True)
	return {"methods": sampling.methods_recorded_in(sampling.DRY_MATTER_TEST),
		"default": sampling.default_method(sampling.DRY_MATTER_TEST)}


@frappe.whitelist(methods=["POST"])
@run
def save_test(data):
	"""Insert a test (the doctype computes each sample's % from its method, the average, target and ready). A sample is
	{sample_no, dry_matter_pct} for a direct method, {sample_no, fresh_g, dry_g, dish_g?} for a weights method."""
	data = dict(as_dict(data) or {})
	for k in ("doctype", "docstatus", "name", "avg_pct", "target_pct", "ready"):
		data.pop(k, None)
	doc = frappe.get_doc({"doctype": "Dry Matter Test", **data})
	doc.insert()
	return {"name": doc.name, "avg_pct": doc.avg_pct, "ready": doc.ready, "sampling_method": doc.sampling_method}


def latest_by_unit(crop):
	"""{unit: {pct, target, ready, date}} from each unit's most recent test."""
	out = {}
	for r in frappe.get_all(
		"Dry Matter Test", filters=unit_filter({"crop": crop}), fields=["unit", "test_date", "avg_pct", "target_pct", "ready"],
		order_by="test_date desc, creation desc", limit_page_length=0,
	):
		out.setdefault(r.unit, {
			"pct": r.avg_pct, "target": r.target_pct, "ready": bool(r.ready), "date": str(r.test_date),
		})
	return out
