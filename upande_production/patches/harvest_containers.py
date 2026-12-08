"""The two harvest properties become one: "Harvested in containers" (Production Field Crop, Production Sub Crop).

* harvested_in_crates  -> harvested_in_containers, container Crate,  content = avg_kg_per_crate, harvest unit Kg
* harvested_in_buckets -> harvested_in_containers, container Bucket, content = stems_per_bucket, harvest unit Stems
* a sub-crop's Yes / No override on either -> the same override on harvested_in_containers (Yes wins)
* the section flag (Production Section harvests_in_crates, avg_kg_per_crate) is mapped the same way: a crop of a
  crate section harvested in Crates with no content takes the section's kg per crate. Crops not set up yet are left
  to the crop property setup, which reads the section flag as container Crate.

The old columns are read straight from the tables (the fields left the doctypes; Frappe keeps their columns).
Only values that are unset are written, so a second run changes nothing and a crop already set up by hand is never
overwritten; a crop's own harvest unit is kept. Only Production doctypes are touched: the bed sections' own Crop
Cycle and agriculture doctypes are left alone.
"""

import frappe
from frappe.utils import cint, flt

FIELD_CROP = "Production Field Crop"
SUB_CROP = "Production Sub Crop"
SECTION = "Production Section"
SECTION_CROP = "Production Section Crop"

# old property column -> (container, old content column, harvest unit)
OLD = (
	("harvested_in_crates", "Crate", "avg_kg_per_crate", "Kg"),
	("harvested_in_buckets", "Bucket", "stems_per_bucket", "Stems"),
)


def _ready() -> bool:
	return (frappe.db.table_exists(FIELD_CROP) and frappe.db.has_column(FIELD_CROP, "harvested_in_containers")
		and frappe.db.has_column(FIELD_CROP, "harvest_container") and frappe.db.has_column(FIELD_CROP, "content_per_container"))


def _cols(doctype, names) -> list:
	return [c for c in names if c and frappe.db.has_column(doctype, c)]


def crop_update(row: dict) -> dict:
	"""{field: value} to write on one crop from its old columns; only what is unset. Pure."""
	for flag, container, content_col, uom in OLD:
		if not cint(row.get(flag)):
			continue
		out = {}
		if not cint(row.get("harvested_in_containers")):
			out["harvested_in_containers"] = 1
		if not row.get("harvest_container"):
			out["harvest_container"] = container
		if not flt(row.get("content_per_container")) and flt(row.get(content_col)) > 0:
			out["content_per_container"] = flt(row.get(content_col))
		if not row.get("harvest_uom"):
			out["harvest_uom"] = uom
		return out
	return {}


def sub_crop_override(row: dict) -> str | None:
	"""The harvested_in_containers override from the old ones (Yes wins over No), None when nothing to write. Pure."""
	if row.get("harvested_in_containers"):
		return None
	old = [row.get(flag) for flag, *_ in OLD]
	if "Yes" in old:
		return "Yes"
	if "No" in old:
		return "No"
	return None


def _ensure_uom(name):
	from upande_production.production.logic import containers

	containers.ensure_uom(name)


def migrate_crops() -> int:
	old_cols = _cols(FIELD_CROP, [c for flag, _c, content, _u in OLD for c in (flag, content)])
	if not any(flag in old_cols for flag, *_ in OLD):
		return 0
	fields = ["name", "harvested_in_containers", "harvest_container", "content_per_container", "harvest_uom", *old_cols]
	done = 0
	for row in frappe.db.sql(f"select {', '.join(f'`{f}`' for f in fields)} from `tab{FIELD_CROP}`", as_dict=True):
		upd = crop_update(row)
		if not upd:
			continue
		for f in ("harvest_container", "harvest_uom"):
			if upd.get(f):
				_ensure_uom(upd[f])
		frappe.db.set_value(FIELD_CROP, row.name, upd, update_modified=False)
		done += 1
	return done


def migrate_sub_crops() -> int:
	if not (frappe.db.table_exists(SUB_CROP) and frappe.db.has_column(SUB_CROP, "harvested_in_containers")):
		return 0
	old_cols = _cols(SUB_CROP, [flag for flag, *_ in OLD])
	if not old_cols:
		return 0
	done = 0
	for row in frappe.db.sql(f"select name, harvested_in_containers, {', '.join(f'`{c}`' for c in old_cols)} from `tab{SUB_CROP}`",
			as_dict=True):
		v = sub_crop_override(row)
		if v:
			frappe.db.set_value(SUB_CROP, row.name, "harvested_in_containers", v, update_modified=False)
			done += 1
	return done


def migrate_section_flag() -> int:
	"""Crops of a crate section that are harvested in Crates with no content take the section's kg per crate."""
	if not (frappe.db.table_exists(SECTION) and frappe.db.has_column(SECTION, "harvests_in_crates")
			and frappe.db.table_exists(SECTION_CROP)):
		return 0
	done = 0
	for s in frappe.db.sql(f"select name, avg_kg_per_crate from `tab{SECTION}` where harvests_in_crates = 1", as_dict=True):
		if flt(s.avg_kg_per_crate) <= 0:
			continue
		crops = frappe.get_all(SECTION_CROP, filters={"parent": s.name, "parenttype": SECTION}, pluck="field_crop")
		for c in frappe.db.sql(f"""select name from `tab{FIELD_CROP}` where name in %s and harvested_in_containers = 1
				and harvest_container = 'Crate' and ifnull(content_per_container, 0) = 0""", (tuple(crops) or ("",),),
				as_dict=True):
			frappe.db.set_value(FIELD_CROP, c.name, "content_per_container", flt(s.avg_kg_per_crate), update_modified=False)
			done += 1
	return done


def execute():
	if not _ready():
		return
	summary = {"crops": migrate_crops(), "sub_crops": migrate_sub_crops(), "section_flag": migrate_section_flag()}
	frappe.logger("upande_production").info(f"harvest containers patch: {summary}")
