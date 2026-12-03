"""Desk API for sampling: the user's sampling types and their methods, and which types (and default method) each crop
and sub-crop uses. Used by the setup wizard's Sampling step and Settings > Sampling. Writes need a Production Manager
(or Administrator). Every endpoint returns data or {"error": msg} (see envelope.run).
"""

import frappe
from frappe import _
from frappe.utils import cint

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import sampling
from upande_production.production.logic.settings import is_manager

TYPE_FIELDS = ("sampling_type_name", "enabled", "sampled_item", "measures", "records_in", "default_method", "description")
METHOD_FIELDS = ("method_name", "sampling_type", "enabled", "calculation", "result_uom", "instrument", "sample_size",
	"frequency_days", "description")
ROW_FIELDS = ("sampling_type", "default_method", "sample_size", "frequency_days")
INTS = {"enabled", "sample_size", "frequency_days"}


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can change sampling."), frappe.PermissionError)


def _need_read():
	if not frappe.has_permission(sampling.TYPE, "read"):
		frappe.throw(_("You are not permitted to see sampling types."), frappe.PermissionError)


def _clean(data, fields):
	out = {}
	for k in fields:
		if k not in data:
			continue
		v = data[k]
		if k in INTS:
			out[k] = cint(v) if v not in (None, "") else (1 if k == "enabled" else None)
		else:
			out[k] = (v.strip() if isinstance(v, str) else v) or None
	return out


# ---------------------------------------------------------------- reads

@frappe.whitelist(methods=["POST"])
@run
def get_sampling_catalog():
	"""{can_edit, calculations, sampled_items, records_in, types: [{name, ..., methods: [...]}]}"""
	_need_read()
	types, methods = sampling.catalog()
	out = []
	for t in types.values():
		row = {k: t.get(k) for k in ("name", *TYPE_FIELDS)}
		row["enabled"] = cint(row["enabled"])
		row["methods"] = [{**{k: m.get(k) for k in ("name", *METHOD_FIELDS)}, "enabled": cint(m.enabled)}
			for m in methods.values() if m.sampling_type == t.name]
		out.append(row)
	return {"can_edit": bool(is_manager()), "calculations": list(sampling.CALCULATIONS),
		"sampled_items": list(sampling.SAMPLED_ITEMS), "records_in": list(sampling.RECORDS_IN), "types": out}


def _rows(parenttype, parent):
	return [{k: r.get(k) for k in ROW_FIELDS} for r in sampling.rows_of(parenttype, parent)]


@frappe.whitelist(methods=["POST"])
@run
def get_crop_sampling(field_crop):
	"""A crop's sampling rows, its sub-crops' rows, and what each resolves to."""
	_need_read()
	if not frappe.db.exists(sampling.FIELD_CROP, field_crop):
		frappe.throw(_("Crop {0} not found").format(field_crop), frappe.DoesNotExistError)
	cat = sampling.catalog()
	subs = frappe.get_all(sampling.SUB_CROP, filters={"field_crop": field_crop, "enabled": 1}, fields=["name", "sub_crop_name"],
		order_by="sub_crop_name asc")
	return {
		"field_crop": field_crop,
		"crop_name": frappe.db.get_value(sampling.FIELD_CROP, field_crop, "crop_name") or field_crop,
		"can_edit": bool(is_manager()),
		"rows": _rows(sampling.FIELD_CROP, field_crop),
		"effective": sampling.sampling_of(field_crop, None, cat),
		"sub_crops": [{"name": s.name, "sub_crop_name": s.sub_crop_name, "rows": _rows(sampling.SUB_CROP, s.name),
			"effective": sampling.sampling_of(field_crop, s.name, cat)} for s in subs],
	}


# ---------------------------------------------------------------- writes

@frappe.whitelist(methods=["POST"])
@run
def save_sampling_type(data):
	"""Insert or update (data.name) a sampling type."""
	_need_manager()
	data = as_dict(data) or {}
	row = _clean(data, TYPE_FIELDS)
	if data.get("name"):
		doc = frappe.get_doc(sampling.TYPE, data["name"])
		row.pop("sampling_type_name", None)  # the name is fixed once made (rename from the desk)
		doc.update(row)
	else:
		if not row.get("sampling_type_name"):
			frappe.throw(_("Give the sampling type a name."), frappe.ValidationError)
		doc = frappe.get_doc({"doctype": sampling.TYPE, "enabled": 1, **row})
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
@run
def delete_sampling_type(name):
	"""Delete a type and its methods. Refused while a crop or a record uses them."""
	_need_manager()
	frappe.delete_doc(sampling.TYPE, name, ignore_permissions=True)
	return {"deleted": name}


@frappe.whitelist(methods=["POST"])
@run
def save_sampling_method(data):
	"""Insert or update (data.name) a method. data.is_default makes it its type's default."""
	_need_manager()
	data = as_dict(data) or {}
	row = _clean(data, METHOD_FIELDS)
	if data.get("name"):
		doc = frappe.get_doc(sampling.METHOD, data["name"])
		doc.update(row)
	else:
		doc = frappe.get_doc({"doctype": sampling.METHOD, "enabled": 1, **row})
	doc.flags.ignore_permissions = True
	doc.save()
	if cint(data.get("is_default")):
		frappe.db.set_value(sampling.TYPE, doc.sampling_type, "default_method", doc.name)
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
@run
def delete_sampling_method(name):
	"""Delete a method. Refused while a crop or a record uses it."""
	_need_manager()
	frappe.delete_doc(sampling.METHOD, name, ignore_permissions=True)
	return {"deleted": name}


def _check_rows(rows):
	types, methods = sampling.catalog()
	out, seen = [], set()
	for r in rows:
		r = _clean(as_dict(r) if isinstance(r, str) else (r or {}), ROW_FIELDS)
		t = r.get("sampling_type")
		if not t:
			continue
		if t not in types:
			frappe.throw(_("Sampling type {0} not found").format(t), frappe.ValidationError)
		if t in seen:
			frappe.throw(_("{0} is listed twice.").format(t), frappe.ValidationError)
		seen.add(t)
		m = r.get("default_method")
		if m and (m not in methods or methods[m].sampling_type != t):
			frappe.throw(_("{0} is not a method of {1}.").format(m, t), frappe.ValidationError)
		for f in ("sample_size", "frequency_days"):
			if r.get(f) is not None and r[f] < 0:
				frappe.throw(_("Sample size and frequency cannot be negative."), frappe.ValidationError)
		out.append(r)
	return out


@frappe.whitelist(methods=["POST"])
@run
def save_crop_sampling(field_crop, rows, sub_crop=None):
	"""Replace the sampling rows of a crop (or, with sub_crop, of that sub-crop: its rows replace the crop's row of the
	same type). rows = [{sampling_type, default_method?, sample_size?, frequency_days?}], one per type."""
	_need_manager()
	rows = as_dict(rows) if isinstance(rows, str) else (rows or [])
	if not isinstance(rows, list):
		frappe.throw(_("Send the rows as a list."), frappe.ValidationError)
	clean = _check_rows(rows)
	if sub_crop:
		if frappe.db.get_value(sampling.SUB_CROP, sub_crop, "field_crop") != field_crop:
			frappe.throw(_("{0} is not a sub-crop of {1}.").format(sub_crop, field_crop), frappe.ValidationError)
		doc = frappe.get_doc(sampling.SUB_CROP, sub_crop)
	else:
		doc = frappe.get_doc(sampling.FIELD_CROP, field_crop)
		doc.sampling_set = 1  # chosen by the user: the setup never adds a row again
	doc.set(sampling.TABLE_FIELD, [])
	for r in clean:
		doc.append(sampling.TABLE_FIELD, r)
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name, "rows": _rows(doc.doctype, doc.name)}
