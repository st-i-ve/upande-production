"""Idempotent setup for sampling types and methods (runs from install.after_sync / after_migrate, never a patch).

a. Once per site, the generic starting types and their methods are made: Dry matter (Oven drying, Direct reading),
   Fruit sampling, Bed sampling and Yield sampling. A type whose name already exists is left alone. Then
   Upande Production Settings > sampling_seeded is set, so a type or method the user edits or deletes is never
   made again. These are generic starting points, not client data.
b. A crop not yet set up for sampling (sampling_set = 0) that tests dry matter (its own tick, or a sub-crop's "Yes")
   and has no row of a type recorded in Dry Matter Test gets one: the first such type, with the method its
   dry_matter_method maps to (sampling.mapped_method: Samples -> the type's direct method, Tagged fruit -> its weights
   method). Then sampling_set = 1. A crop the user saved in the sampling editor is sampling_set = 1 already.

Writes go straight to the database (db_insert / set_value), so unrelated validations never block a migrate.
"""

import frappe
from frappe.utils import cint

from upande_production.production.logic import sampling

SETTINGS = "Upande Production Settings"
SEEDED = "sampling_seeded"

STARTING_TYPES = (
	{"sampling_type_name": "Dry matter", "sampled_item": "Fruit", "measures": "Dry matter %", "records_in": sampling.DRY_MATTER_TEST,
		"default": "Direct reading", "methods": (
			{"method_name": "Oven drying", "calculation": sampling.WEIGHTS, "result_uom": "%",
				"description": "Weigh the sample wet, dry it in the oven and weigh it again: the dry matter % is computed."},
			{"method_name": "Direct reading", "calculation": sampling.DIRECT, "result_uom": "%",
				"description": "A dry matter meter gives the %: enter it as read."},
		)},
	{"sampling_type_name": "Fruit sampling", "sampled_item": "Fruit", "measures": "Fruit count and size",
		"records_in": sampling.SAMPLING_RECORD, "default": "Fruit count", "methods": (
			{"method_name": "Fruit count", "calculation": sampling.COUNT, "result_uom": "fruit"},
			{"method_name": "Fruit size", "calculation": sampling.MEASUREMENT, "result_uom": "mm"},
		)},
	{"sampling_type_name": "Bed sampling", "sampled_item": "Bed", "measures": "Plants per bed",
		"records_in": sampling.SAMPLING_RECORD, "default": "Plant count", "methods": (
			{"method_name": "Plant count", "calculation": sampling.COUNT, "result_uom": "plants"},
		)},
	{"sampling_type_name": "Yield sampling", "sampled_item": "Plant", "measures": "Yield",
		"records_in": sampling.YIELD_SAMPLE, "default": "Weighing", "methods": (
			{"method_name": "Weighing", "calculation": sampling.MEASUREMENT, "result_uom": "kg"},
		)},
)


# ---------------------------------------------------------------- pure decisions

def crop_needs_dry_matter_row(crop_tick, sub_overrides, sampling_set, row_types, dm_types) -> bool:
	"""True when the setup should give a crop a dry matter sampling row."""
	if cint(sampling_set) or not dm_types:
		return False
	tests = cint(crop_tick) or any(v == "Yes" for v in sub_overrides or [])
	return bool(tests) and not (set(row_types or []) & set(dm_types))


# ---------------------------------------------------------------- site

def _ready() -> bool:
	return (sampling.installed() and frappe.db.table_exists(sampling.CROP_ROW)
		and frappe.get_meta(sampling.FIELD_CROP).has_field("sampling_set")
		and frappe.get_meta(SETTINGS).has_field(SEEDED))


def seed_starting_types() -> int:
	"""Make the starting types once per site. Returns the number of types made."""
	if cint(frappe.db.get_single_value(SETTINGS, SEEDED)):
		return 0
	made = 0
	for spec in STARTING_TYPES:
		name = spec["sampling_type_name"]
		if frappe.db.exists(sampling.TYPE, name):
			continue
		t = frappe.get_doc({"doctype": sampling.TYPE, "enabled": 1,
			**{k: v for k, v in spec.items() if k not in ("methods", "default")}})
		t.flags.ignore_permissions = True
		t.insert()
		default = None
		for m in spec["methods"]:
			doc = frappe.get_doc({"doctype": sampling.METHOD, "sampling_type": t.name, "enabled": 1, **m})
			doc.flags.ignore_permissions = True
			doc.insert()
			if m["method_name"] == spec.get("default"):
				default = doc.name
		if default:
			frappe.db.set_value(sampling.TYPE, t.name, "default_method", default, update_modified=False)
		made += 1
	frappe.db.set_single_value(SETTINGS, SEEDED, 1)
	return made


def map_dry_matter_crops() -> int:
	"""Give each dry matter testing crop not yet set up for sampling its dry matter row. Returns crops changed."""
	from upande_production.production.logic import crop_properties as cp

	types, methods = sampling.catalog()
	dm_types = sampling.types_recorded_in(types, sampling.DRY_MATTER_TEST)
	if not dm_types:
		return 0
	has_dm_field = frappe.get_meta(sampling.FIELD_CROP).has_field("dry_matter_method")
	sub_has_tick = frappe.get_meta(sampling.SUB_CROP).has_field("dry_matter_testing")
	done = 0
	for c in frappe.get_all(sampling.FIELD_CROP, filters={"sampling_set": 0}, fields=["name", "dry_matter_testing"]
			+ (["dry_matter_method"] if has_dm_field else []), limit_page_length=0):
		subs = frappe.get_all(sampling.SUB_CROP, filters={"field_crop": c.name}, pluck="dry_matter_testing") if sub_has_tick else []
		rows = sampling.rows_of(sampling.FIELD_CROP, c.name)
		if not crop_needs_dry_matter_row(c.dry_matter_testing, subs, 0, [r.sampling_type for r in rows], dm_types):
			continue
		dm_method = c.get("dry_matter_method") or cp.dry_matter_method_default(cp.properties_of(c.name))
		method = sampling.mapped_method(dm_method, dm_types[0], types, methods)
		frappe.get_doc({"doctype": sampling.CROP_ROW, "parent": c.name, "parenttype": sampling.FIELD_CROP,
			"parentfield": sampling.TABLE_FIELD, "idx": len(rows) + 1, "sampling_type": dm_types[0],
			"default_method": method}).db_insert()
		frappe.db.set_value(sampling.FIELD_CROP, c.name, "sampling_set", 1, update_modified=False)
		done += 1
	return done


def run(commit=False) -> dict:
	if not _ready():
		return {"skipped": True}
	summary = {"types_made": seed_starting_types(), "crops_mapped": map_dry_matter_crops()}
	if commit:
		frappe.db.commit()
	frappe.logger("upande_production").info(f"sampling setup: {summary}")
	return summary
