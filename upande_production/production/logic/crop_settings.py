"""Crop-first setting readers: a crop's own setting when it has the property that owns it, else the section's.

A setting (kg per crate, irrigation mm/week, count sizes, grades, ...) lives on the crop (Production Field
Crop) once the crop has the property that unlocks it; the section keeps its old field as the fallback. So
a reader passes the field crop when it knows one and gets the crop's value when that is set, else the
section's own value (None when the section has no such field). A table counts as set when it has rows.
"""

import frappe

from upande_production.production.logic import crop_properties as cp

FIELD_CROP = "Production Field Crop"
SECTION = "Production Section"
NUMERIC = {"Int", "Float", "Currency", "Percent", "Check"}
# a crop setting whose section fallback has another name (the section's legacy crate weight)
SECTION_FIELD = {"content_per_container": "avg_kg_per_crate"}


def owner_of(fieldname):
	"""The property key whose settings include `fieldname`, or None."""
	for key, fields in cp.SETTINGS_OF.items():
		if fieldname in fields:
			return key
	return None


def _is_set(v, fieldtype) -> bool:
	if v is None:
		return False
	if isinstance(v, str):
		return bool(v.strip())
	if fieldtype in NUMERIC:
		return v != 0
	return True


def _table_rows(parent_dt, parent, df) -> list:
	child = frappe.get_meta(df.options)
	cols = [f.fieldname for f in child.fields if f.fieldtype not in ("Section Break", "Column Break", "Tab Break")
		and f.fieldname and not f.fieldtype.startswith("Table")]
	return [dict(r) for r in frappe.get_all(df.options,
		filters={"parent": parent, "parenttype": parent_dt, "parentfield": df.fieldname},
		fields=["name", "idx"] + cols, order_by="idx asc", limit_page_length=0)]


def _crop_df(field_crop, fieldname, sub_crop=None):
	"""The crop's field when the crop has the owning property, else None."""
	if not field_crop:
		return None
	key = owner_of(fieldname)
	df = frappe.get_meta(FIELD_CROP).get_field(fieldname)
	if not key or not df or not frappe.db.exists(FIELD_CROP, field_crop):
		return None
	if sub_crop and not frappe.db.exists("Production Sub Crop", sub_crop):
		sub_crop = None
	return df if cp.properties_of(field_crop, sub_crop).get(key) else None


def value(section, fieldname, field_crop=None, sub_crop=None):
	"""The crop's value when it owns `fieldname` through a ticked property and holds a value, else the
	section's own field value (None when the section has no such field). Tables come back as row lists."""
	df = _crop_df(field_crop, fieldname, sub_crop)
	if df:
		if df.fieldtype == "Table":
			r = _table_rows(FIELD_CROP, field_crop, df)
			if r:
				return r
		else:
			v = frappe.db.get_value(FIELD_CROP, field_crop, fieldname)
			if _is_set(v, df.fieldtype):
				return v
	if not section:
		return None
	sdf = frappe.get_meta(SECTION).get_field(SECTION_FIELD.get(fieldname, fieldname))
	if not sdf:
		return None
	if sdf.fieldtype == "Table":
		return _table_rows(SECTION, section, sdf)
	return frappe.db.get_value(SECTION, section, sdf.fieldname)


def rows(section, table_fieldname, field_crop=None, sub_crop=None) -> list:
	"""Child rows of `table_fieldname` (count_sizes, grades, stem_lengths, cut_stages, bud_stages): the crop's
	when it has the owning property and rows, else the section's (an empty list when it has no such table)."""
	v = value(section, table_fieldname, field_crop, sub_crop)
	return v if isinstance(v, list) else []


def crop_for(section, fieldname, field_crop=None):
	"""The crop whose setting a crop-group reader uses: `field_crop` when given, else the one crop of the group that
	has the property owning `fieldname` (None when no crop or several have it)."""
	if field_crop:
		return field_crop
	key = owner_of(fieldname)
	if not section or not key:
		return None
	having = [c for c in cp.crops_in_section(section) if cp.properties_of(c).get(key)]
	return having[0] if len(having) == 1 else None


def mirror_to_crops(section, values: dict) -> list:
	"""A setting saved on the crop group (Settings > Crop model, the estate price) becomes the setting of each crop of
	the group that owns it through a ticked property, so the crop-first readers see what was saved. Fields only
	(tables stay on the group). Returns the crops written."""
	meta = frappe.get_meta(FIELD_CROP)
	written = []
	for fc in cp.crops_in_section(section) if section else []:
		for f, v in (values or {}).items():
			if isinstance(v, (list, tuple)) or not meta.has_field(f) or not _crop_df(fc, f):
				continue
			frappe.db.set_value(FIELD_CROP, fc, f, v, update_modified=False)
			if fc not in written:
				written.append(fc)
	return written
