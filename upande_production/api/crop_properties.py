"""Desk API for crop properties: the catalog, a crop's ticks and the settings they unlock, sub-crop overrides,
the crops placed in a section, and a read-only snapshot for checking the setup.

Settings are described from the Production Field Crop meta (like api/cropmodel.py does for a section), so a
setting added to the doctype shows up without a code change. Writes need a Production Manager (or
Administrator). Every endpoint returns data or {"error": msg} (see envelope.run).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import containers, crop_properties as cp
from upande_production.production.logic.settings import is_manager

FIELD_CROP = "Production Field Crop"
SUB_CROP = "Production Sub Crop"
SECTION = "Production Section"
SECTION_CROP_FIELD = "section_crops"
EDITABLE_TYPES = {"Data", "Int", "Float", "Currency", "Check", "Select", "Percent", "Small Text", "Link"}
NUMERIC = {"Int", "Check"}
DECIMAL = {"Float", "Currency", "Percent"}
OVERRIDES = ("", "Yes", "No")


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can change crop properties."), frappe.PermissionError)


def _need_read(doctype):
	if not frappe.has_permission(doctype, "read"):
		frappe.throw(_("You are not permitted to see {0}.").format(doctype), frappe.PermissionError)


def _cast(df, v):
	if df.fieldtype in NUMERIC:
		return cint(v)
	if df.fieldtype in DECIMAL:
		return flt(v) if v not in (None, "") else None
	return v if v not in ("",) else None


def _columns(child_doctype):
	return [{"fieldname": c.fieldname, "label": c.label or c.fieldname, "fieldtype": c.fieldtype,
		"options": c.options if c.fieldtype in ("Select", "Link") else None}
		for c in frappe.get_meta(child_doctype).fields if c.fieldtype in EDITABLE_TYPES]


# settings offered as a fixed list (a Link would otherwise be typed): {fieldname: (choices(current), clear label)}
CHOICES = {"harvest_container": (containers.choices, "None (weighed)")}


def _setting(df, doc):
	v = doc.get(df.fieldname)
	out = {"fieldname": df.fieldname, "label": df.label or df.fieldname, "fieldtype": df.fieldtype,
		"options": df.options if df.fieldtype in ("Select", "Link") else None, "description": df.description or None,
		"value": cint(v) if df.fieldtype == "Check" else (flt(v) if df.fieldtype in DECIMAL | {"Int"} and v is not None else v)}
	if df.fieldname in CHOICES:
		fn, clear = CHOICES[df.fieldname]
		out.update({"choices": fn(v), "clear_label": clear})
	if df.fieldname == "content_per_container" and doc.get("harvest_uom"):
		out["unit"] = doc.harvest_uom
	return out


def _table(df, doc):
	cols = _columns(df.options)
	return {"fieldname": df.fieldname, "label": df.label or df.fieldname, "columns": cols,
		"rows": [{c["fieldname"]: r.get(c["fieldname"]) for c in cols} for r in doc.get(df.fieldname) or []]}


def _settings_fields():
	"""(scalar settings {fieldname: df}, table settings {fieldname: df}) present on Production Field Crop."""
	meta = frappe.get_meta(FIELD_CROP)
	scalars, tables = {}, {}
	for fields in cp.SETTINGS_OF.values():
		for f in fields:
			df = meta.get_field(f)
			if not df:
				continue
			(tables if df.fieldtype == "Table" else scalars)[f] = df
	return scalars, tables


# ---------------------------------------------------------------- reads

@frappe.whitelist(methods=["POST"])
@run
def get_property_catalog():
	"""{"properties": [{key, label, settings: [fieldname]}]} in the canonical order."""
	return {"properties": [{"key": p["key"], "label": p["label"], "settings": list(p["settings"])} for p in cp.PROPERTIES]}


@frappe.whitelist(methods=["POST"])
@run
def get_properties(field_crop, sub_crop=None):
	"""{"properties": {key: 0|1}}: the crop's effective properties (the sub-crop's overrides applied)."""
	_need_read(FIELD_CROP)
	if not frappe.db.exists(FIELD_CROP, field_crop):
		frappe.throw(_("Crop {0} not found").format(field_crop), frappe.DoesNotExistError)
	if sub_crop and frappe.db.get_value(SUB_CROP, sub_crop, "field_crop") != field_crop:
		sub_crop = None
	return {"properties": {k: cint(v) for k, v in cp.properties_of(field_crop, sub_crop or None).items()}}


def describe_properties(doc) -> list:
	"""[{key, label, value, settings, tables}] for every property of a crop document (a new, unsaved one gives the
	blank form with the doctype's defaults: the crop setup wizard)."""
	meta = frappe.get_meta(FIELD_CROP)
	props = []
	for p in cp.PROPERTIES:
		settings, tables = [], []
		for f in p["settings"]:
			df = meta.get_field(f)
			if not df:
				continue
			if df.fieldtype == "Table":
				tables.append(_table(df, doc))
			else:
				settings.append(_setting(df, doc))
		props.append({"key": p["key"], "label": p["label"], "value": cint(doc.get(p["key"])),
			"settings": settings, "tables": tables})
	return props


@frappe.whitelist(methods=["POST"])
@run
def get_crop_properties(field_crop):
	"""The crop's ticks, each with the settings and tables it unlocks, and its sub-crops' overrides."""
	_need_read(FIELD_CROP)
	doc = frappe.get_doc(FIELD_CROP, field_crop)
	props = describe_properties(doc)
	sub_meta = frappe.get_meta(SUB_CROP)
	keys = [k for k in cp.PROPERTY_KEYS if sub_meta.has_field(k)]
	subs = frappe.get_all(SUB_CROP, filters={"field_crop": doc.name, "enabled": 1}, fields=["name", "sub_crop_name"] + keys,
		order_by="sub_crop_name asc")
	return {
		"crop": doc.name, "crop_name": doc.crop_name, "can_edit": is_manager(), "properties": props,
		"sub_crops": [{"name": s.name, "sub_crop_name": s.sub_crop_name,
			"overrides": {k: s.get(k) or "" for k in cp.PROPERTY_KEYS}} for s in subs],
	}


@frappe.whitelist(methods=["POST"])
@run
def setup_snapshot():
	"""What the setup left on each section: layout, properties, dry matter method and its crops' properties.
	Read-only, a parity aid."""
	_need_read(SECTION)
	out = []
	for s in frappe.get_all(SECTION, fields=["name"], order_by="sort_order asc, crop_name asc"):
		payload = cp.section_payload(s.name)
		out.append({"name": s.name, "layout": payload.get("layout"), "properties": payload.get("properties"),
			"dry_matter_method": payload.get("dry_matter_method"),
			"crops": [{"name": c, "properties": cp.properties_of(c)} for c in cp.crops_in_section(s.name)]})
	return {"sections": out}


# ---------------------------------------------------------------- writes

def _clean_rows(child_doctype, rows):
	cols = {c["fieldname"] for c in _columns(child_doctype)}
	out = []
	for r in rows or []:
		r = as_dict(r) if isinstance(r, str) else (r or {})
		row = {k: v for k, v in r.items() if k in cols}
		if any(v not in (None, "") for v in row.values()):
			out.append(row)
	return out


@frappe.whitelist(methods=["POST"])
@run
def save_crop_properties(field_crop, data):
	"""Save ticks, settings and settings tables of a crop. data = {properties?: {key: 0|1}, values?: {fieldname:
	value}, tables?: {fieldname: [row]}}. Only property keys and the settings they own are accepted."""
	_need_manager()
	data = as_dict(data) or {}
	doc = frappe.get_doc(FIELD_CROP, field_crop)
	scalars, tables = _settings_fields()
	unknown = [k for k in data if k not in ("properties", "values", "tables")]
	props = as_dict(data.get("properties")) or {}
	values = as_dict(data.get("values")) or {}
	rows = as_dict(data.get("tables")) or {}
	unknown += [k for k in props if k not in cp.PROPERTY_KEYS]
	unknown += [k for k in values if k not in scalars]
	unknown += [k for k in rows if k not in tables]
	if unknown:
		frappe.throw(_("{0} is not a crop property or setting.").format(", ".join(map(str, unknown))),
			frappe.ValidationError)
	for k, v in props.items():
		doc.set(k, 1 if cint(v) else 0)
	for k, v in values.items():
		doc.set(k, _cast(scalars[k], v))
	if values.get("harvest_container"):
		containers.ensure_uom(values["harvest_container"])
	for k, v in rows.items():
		doc.set(k, [])
		for r in _clean_rows(tables[k].options, v if isinstance(v, list) else []):
			doc.append(k, r)
	doc.properties_set = 1
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
@run
def save_sub_crop_overrides(sub_crop, overrides):
	"""Set a sub-crop's overrides: {key: "" (as the crop) | "Yes" | "No"}."""
	_need_manager()
	overrides = as_dict(overrides) or {}
	bad = [k for k, v in overrides.items() if k not in cp.PROPERTY_KEYS or (v or "") not in OVERRIDES]
	if bad:
		frappe.throw(_("{0}: not a property override.").format(", ".join(map(str, bad))), frappe.ValidationError)
	doc = frappe.get_doc(SUB_CROP, sub_crop)
	for k, v in overrides.items():
		doc.set(k, v or "")
	doc.flags.ignore_permissions = True
	doc.save()
	return {"name": doc.name}


@frappe.whitelist(methods=["POST"])
@run
def set_section_crops(section, crops):
	"""Replace the section's "Crops in this section" with `crops` (field crop names, in order, duplicates dropped)."""
	_need_manager()
	if not frappe.db.exists(SECTION, section):
		frappe.throw(_("Crop group {0} not found").format(section), frappe.DoesNotExistError)
	crops = as_dict(crops) if isinstance(crops, str) else (crops or [])
	if not isinstance(crops, list):
		frappe.throw(_("Send the crops as a list."), frappe.ValidationError)
	names = list(dict.fromkeys(c for c in crops if c))
	missing = [c for c in names if not frappe.db.exists(FIELD_CROP, c)]
	if missing:
		frappe.throw(_("Crop {0} not found").format(", ".join(missing)), frappe.ValidationError)
	doc = frappe.get_doc(SECTION, section)
	doc.set(SECTION_CROP_FIELD, [])
	for c in names:
		doc.append(SECTION_CROP_FIELD, {"field_crop": c})
	doc.crops_set = 1  # placed by the user, an empty table included: the setup never refills it
	doc.flags.ignore_permissions = True
	doc.save()
	return {"section": doc.name, "crops": names}
