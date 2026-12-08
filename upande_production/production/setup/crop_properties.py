"""Idempotent setup for crop properties: what today's sections say, copied onto their crops.

Runs from install.after_sync and install.after_migrate (never a patch). It only fills what is unset, so a
second run changes nothing and a choice a user made is never overwritten:

a. A section not yet set up (crops_set = 0) whose "Crops in this section" table is empty gets the crops of
   its enabled varieties and of its crop cycles, in crop name order. A section with crops in its table (filled
   here or placed by the user) is then marked crops_set = 1, so a table the user empties later stays empty.
b. A crop not yet set up (properties_set = 0) that sits in at least one section takes each property that
   any of its sections implies today (crop_properties.section_defaults), and the settings those properties
   own are copied from the first such section that holds a value. Then properties_set = 1.
c. For crops of "beds" sections that b just set up, the site's own data from other apps (Kaitet-style)
   adds what section flags cannot say: Stem Length records give stem length grading, Cut Stage records cut
   stages, Bucket QR Code records harvesting in containers (a Bucket), head-size rules head size. Every doctype and
   field is guarded, so a site without those apps runs the same code.

Writes go straight to the database (db set_value and child db_insert) so validations on unrelated fields
never block a migrate. The decisions are small pure functions at the top, tested without a site.
"""

import re

import frappe
from frappe.utils import cint, flt

FIELD_CROP = "Production Field Crop"
SECTION = "Production Section"
SECTION_CROP = "Production Section Crop"
OPTION = "Production Crop Option"
QUALITY_SETTINGS = "Production Settings"  # upande_quality's single doctype

# property -> section fields copied onto the crop when it has the property (same fieldnames on both; the
# container fields are read off the section's crate flag and kg per crate, see _section_values)
COPY_FROM_SECTION = {
	"harvested_in_containers": ("harvest_container", "content_per_container"),
	"dry_matter_testing": ("dry_matter_on", "dry_matter_target_pct", "dry_matter_max_pct", "dm_gain_per_week"),
	"has_irrigation": ("irrigation_mm_week",),
	"tree_yield_model": ("price_per_kg", "harvest_days_per_week", "min_trees_to_override_curve",
		"default_kg_per_picker_day", "plausible_kg_per_picker_day_min", "plausible_kg_per_picker_day_max",
		"stale_sample_weeks", "default_pick_weeks"),
}
# property -> section child table copied onto the crop when the crop has none
COPY_TABLES = {"has_count_sizes": "count_sizes", "harvest_grading": "grades"}
TABLE_COLUMNS = {"count_sizes": ("count", "min_g", "max_g"), "grades": ("grade", "rank", "is_top_grade")}


# ---------------------------------------------------------------- pure decisions

def is_unset(v) -> bool:
	"""None, blank text, a zero number or an empty table."""
	if v is None:
		return True
	if isinstance(v, str):
		return not v.strip()
	if isinstance(v, (list, tuple)):
		return not v
	if isinstance(v, bool):
		return not v
	if isinstance(v, (int, float)):
		return v == 0
	return False


def merge_defaults(dicts, keys=None) -> dict:
	"""{key: 1 if any dict has it on else 0} over `keys` (default: every key seen)."""
	dicts = [d or {} for d in dicts]
	keys = list(keys) if keys is not None else list(dict.fromkeys(k for d in dicts for k in d))
	return {k: 1 if any(cint(d.get(k)) for d in dicts) else 0 for k in keys}


def pick_settings(props, sources, crop_values, copy_map=COPY_FROM_SECTION, tables=COPY_TABLES) -> dict:
	"""{fieldname: value} to copy onto a crop. `sources` is [(section_defaults, section_values)] in section
	order; a field is taken from the first section that gives the crop the owning property and holds a
	value, and only when the crop's own value is unset. Table fields map to a list of rows."""
	out = {}
	owned = [(k, f) for k, fields in copy_map.items() for f in fields] + [(k, f) for k, f in tables.items()]
	for key, field in owned:
		if not cint((props or {}).get(key)) or not is_unset((crop_values or {}).get(field)):
			continue
		for defaults, values in sources:
			if cint((defaults or {}).get(key)) and not is_unset((values or {}).get(field)):
				v = values[field]
				out[field] = [dict(r) for r in v] if isinstance(v, (list, tuple)) else v
				break
	return out


def dry_matter_method_to_set(props, current, default_fn):
	"""The method to write when dry matter testing is on and none is set, else None."""
	if cint((props or {}).get("dry_matter_testing")) and is_unset(current):
		return default_fn(props)
	return None


def stem_length_value(name) -> str:
	"""A stem length as the crop table stores it: the length in cm as text ("60 cm" -> "60")."""
	s = str(name or "").strip()
	m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:cm)?", s, flags=re.IGNORECASE)
	return m.group(1) if m else s


def order_stem_lengths(names) -> list:
	"""Distinct stem length values, shortest first; non-numeric names follow in name order."""
	vals = list(dict.fromkeys(v for v in (stem_length_value(n) for n in names or []) if v))

	def key(v):
		try:
			return (0, float(v), "")
		except ValueError:
			return (1, 0.0, v.lower())

	return sorted(vals, key=key)


def derived_flags(props, signals) -> dict:
	"""{key: 1} for the Kaitet-style properties the site's data implies and the crop does not have yet."""
	out = {}
	for key in ("has_stem_lengths", "has_cut_stages", "harvested_in_containers", "has_head_size"):
		if signals.get(key) and not cint((props or {}).get(key)):
			out[key] = 1
	return out


# ---------------------------------------------------------------- site reads

def _ready() -> bool:
	"""The crop property fields exist (Workstream 1's doctypes are synced)."""
	if not (frappe.db.exists("DocType", FIELD_CROP) and frappe.db.exists("DocType", SECTION)):
		return False
	return (frappe.get_meta(FIELD_CROP).has_field("properties_set")
		and frappe.get_meta(SECTION).has_field("section_crops")
		and frappe.get_meta(SECTION).has_field("crops_set")
		and bool(frappe.db.exists("DocType", SECTION_CROP)))


def _has_field(doctype, fieldname) -> bool:
	return bool(frappe.db.exists("DocType", doctype)) and frappe.get_meta(doctype).has_field(fieldname)


def _child_rows(parent_dt, parent, fieldname, columns):
	df = frappe.get_meta(parent_dt).get_field(fieldname)
	if not df or df.fieldtype != "Table":
		return []
	return frappe.get_all(df.options, filters={"parent": parent, "parenttype": parent_dt, "parentfield": fieldname},
		fields=list(columns), order_by="idx asc", limit_page_length=0)


def _insert_rows(parent_dt, parent, fieldname, rows):
	df = frappe.get_meta(parent_dt).get_field(fieldname)
	if not df or df.fieldtype != "Table" or not rows:
		return 0
	child_meta = frappe.get_meta(df.options)
	for i, row in enumerate(rows, start=1):
		clean = {k: v for k, v in row.items() if child_meta.has_field(k)}
		frappe.get_doc({"doctype": df.options, "parent": parent, "parenttype": parent_dt, "parentfield": fieldname,
			"idx": i, **clean}).db_insert()
	return len(rows)


def section_candidates(section) -> list:
	"""Field crops of the section's enabled varieties and of its crop cycles, in crop name order."""
	names = set()
	if _has_field("Production Variety", "field_crop"):
		names.update(frappe.get_all("Production Variety", filters={"crop": section, "enabled": 1,
			"field_crop": ("is", "set")}, pluck="field_crop", distinct=True))
	if _has_field("Production Crop Cycle", "field_crop"):
		names.update(frappe.get_all("Production Crop Cycle", filters={"crop": section, "field_crop": ("is", "set")},
			pluck="field_crop", distinct=True))
	names.discard(None)
	if not names:
		return []
	return frappe.get_all(FIELD_CROP, filters={"name": ("in", list(names))}, pluck="name", order_by="crop_name asc, name asc")


def fill_section_crops() -> int:
	"""Step a. Fills each section once; returns the number of sections filled. A crop is in one crop group: a crop
	another section already lists is not placed again."""
	filled = 0
	listed = set(frappe.get_all(SECTION_CROP, filters={"parenttype": SECTION, "parentfield": "section_crops"},
		pluck="field_crop"))
	for section in frappe.get_all(SECTION, filters={"crops_set": 0}, pluck="name", order_by="name asc"):
		if not frappe.db.exists(SECTION_CROP, {"parent": section, "parenttype": SECTION, "parentfield": "section_crops"}):
			crops = [c for c in section_candidates(section) if c not in listed]
			if not crops:
				continue  # nothing to place yet: a later run fills it once the section has varieties or cycles
			_insert_rows(SECTION, section, "section_crops", [{"field_crop": c} for c in crops])
			listed.update(crops)
			filled += 1
		frappe.db.set_value(SECTION, section, "crops_set", 1, update_modified=False)
	if filled:
		from upande_production.production.logic import crop_properties

		crop_properties.clear_group_cache()
	return filled


def crop_sections() -> dict:
	"""{field_crop: [section, ...]} from every section's table, sections in name order."""
	out = {}
	for r in frappe.get_all(SECTION_CROP, filters={"parenttype": SECTION, "parentfield": "section_crops"},
			fields=["parent", "field_crop"], order_by="parent asc, idx asc", limit_page_length=0):
		if r.field_crop and r.parent not in out.setdefault(r.field_crop, []):
			out[r.field_crop].append(r.parent)
	return out


def section_container(values) -> dict:
	"""{harvest_container, content_per_container} a section's legacy crate flag and kg per crate stand for. Pure."""
	if not cint((values or {}).get("harvests_in_crates")):
		return {}
	return {"harvest_container": "Crate", "content_per_container": flt((values or {}).get("avg_kg_per_crate")) or None}


def _section_values(section) -> dict:
	meta = frappe.get_meta(SECTION)
	fields = [f for fs in COPY_FROM_SECTION.values() for f in fs if meta.has_field(f)]
	fields += [f for f in ("harvests_in_crates", "avg_kg_per_crate") if meta.has_field(f)]
	vals = dict(frappe.db.get_value(SECTION, section, fields, as_dict=True) or {}) if fields else {}
	vals.update(section_container(vals))
	for t in COPY_TABLES.values():
		vals[t] = [dict(r) for r in _child_rows(SECTION, section, t, TABLE_COLUMNS[t])]
	return vals


def _crop_values(crop) -> dict:
	meta = frappe.get_meta(FIELD_CROP)
	from upande_production.production.logic import crop_properties as cp

	scalars = [f for f in list(cp.PROPERTY_KEYS) + [f for fs in COPY_FROM_SECTION.values() for f in fs]
		+ ["dry_matter_method", "default_head_size", "head_size_mandatory"]
		if meta.has_field(f) and meta.get_field(f).fieldtype != "Table"]
	vals = dict(frappe.db.get_value(FIELD_CROP, crop, list(dict.fromkeys(scalars)), as_dict=True) or {}) if scalars else {}
	for t in list(COPY_TABLES.values()) + ["stem_lengths", "cut_stages"]:
		df = meta.get_field(t)
		if df and df.fieldtype == "Table":
			vals[t] = frappe.get_all(df.options, filters={"parent": crop, "parenttype": FIELD_CROP, "parentfield": t},
				pluck="name", limit_page_length=0)
	return vals


# ---------------------------------------------------------------- Kaitet-style signals

def _items_to_crops(items) -> dict:
	"""{item: {field_crop}} through varieties, crop products and sub-crop products."""
	out = {}
	items = [i for i in items if i]
	if not items:
		return out
	if _has_field("Production Variety", "field_crop"):
		for r in frappe.get_all("Production Variety", filters={"item": ("in", items), "field_crop": ("is", "set")},
				fields=["item", "field_crop"], limit_page_length=0):
			out.setdefault(r.item, set()).add(r.field_crop)
	if _has_field(FIELD_CROP, "product"):
		for r in frappe.get_all(FIELD_CROP, filters={"product": ("in", items)}, fields=["product", "name"]):
			out.setdefault(r.product, set()).add(r.name)
	if _has_field("Production Sub Crop", "product"):
		for r in frappe.get_all("Production Sub Crop", filters={"product": ("in", items)}, fields=["product", "field_crop"]):
			if r.field_crop:
				out.setdefault(r.product, set()).add(r.field_crop)
	return out


def stem_lengths_by_crop():
	"""(lengths for every beds crop, {field_crop: lengths}) from Stem Length records, or (None, {}) without any.
	A Link on Stem Length to Production Field Crop, Production Variety or Item attributes a record to crops;
	a record with no such link (or a doctype with none) applies to every crop."""
	if not frappe.db.exists("DocType", "Stem Length") or not frappe.db.count("Stem Length"):
		return None, {}
	links = [df for df in frappe.get_meta("Stem Length").fields
		if df.fieldtype == "Link" and df.options in (FIELD_CROP, "Production Variety", "Item")]
	recs = frappe.get_all("Stem Length", fields=["name"] + [df.fieldname for df in links], limit_page_length=0)
	variety_crop = {}
	vnames = [r.get(df.fieldname) for r in recs for df in links if df.options == "Production Variety" and r.get(df.fieldname)]
	if vnames and _has_field("Production Variety", "field_crop"):
		variety_crop = dict(frappe.get_all("Production Variety", filters={"name": ("in", vnames)},
			fields=["name", "field_crop"], as_list=True))
	item_crops = _items_to_crops([r.get(df.fieldname) for r in recs for df in links if df.options == "Item"])
	every, by_crop = [], {}
	for r in recs:
		crops = set()
		for df in links:
			v = r.get(df.fieldname)
			if not v:
				continue
			if df.options == FIELD_CROP:
				crops.add(v)
			elif df.options == "Production Variety" and variety_crop.get(v):
				crops.add(variety_crop[v])
			elif df.options == "Item":
				crops.update(item_crops.get(v, ()))
		if crops:
			for c in crops:
				by_crop.setdefault(c, []).append(r.name)
		else:
			every.append(r.name)
	return order_stem_lengths(every), {c: order_stem_lengths(every + n) for c, n in by_crop.items()}


def _quality(fieldname):
	if not _has_field(QUALITY_SETTINGS, fieldname):
		return None
	return frappe.db.get_single_value(QUALITY_SETTINGS, fieldname)


def site_signals() -> dict:
	"""What other apps' data on this site says about bed crops. Every doctype and field is guarded."""
	every, by_crop = stem_lengths_by_crop()
	cut = []
	if frappe.db.exists("DocType", "Cut Stage"):
		cut = frappe.get_all("Cut Stage", pluck="name", order_by="creation asc, name asc", limit_page_length=0)
	buckets = bool(frappe.db.exists("DocType", "Bucket QR Code") and frappe.db.count("Bucket QR Code"))
	head_rows = bool(frappe.db.exists("DocType", "Head Size Mandatory Item") and frappe.db.count(
		"Head Size Mandatory Item", {"parenttype": QUALITY_SETTINGS}))
	head_on = cint(_quality("enable_head_size_mandatory"))
	return {
		"stem_every": every, "stem_by_crop": by_crop,
		"cut_stages": cut, "harvested_in_buckets": buckets,  # bucket QR codes: a Bucket container
		"has_head_size": bool(head_rows or head_on),
		"default_head_size": _quality("default_head_size") or None,
		"head_size_mandatory": head_on,
	}


def _signals_for(crop, site) -> dict:
	stems = site["stem_by_crop"].get(crop, site["stem_every"]) if site["stem_every"] is not None else []
	return {"has_stem_lengths": bool(stems), "stems": stems or [],
		"has_cut_stages": bool(site["cut_stages"]), "harvested_in_containers": site["harvested_in_buckets"],
		"has_head_size": site["has_head_size"]}


# ---------------------------------------------------------------- step b and c

def init_crop(crop, sections, beds_sections, site, cp) -> bool:
	"""Set up one crop (properties_set = 0). Returns True when it was written."""
	meta = frappe.get_meta(FIELD_CROP)
	current = _crop_values(crop)
	defaults = [cp.section_defaults(s, crop) for s in sections]
	merged = merge_defaults(defaults, cp.PROPERTY_KEYS)
	props = {k: 1 if cint(current.get(k)) or merged.get(k) else 0 for k in cp.PROPERTY_KEYS}
	settings = pick_settings(props, list(zip(defaults, [_section_values(s) for s in sections])), current)

	tables = {}
	if any(s in beds_sections for s in sections):
		sig = _signals_for(crop, site)
		props.update(derived_flags(props, sig))
		if props.get("has_stem_lengths") and sig["stems"] and not current.get("stem_lengths"):
			tables["stem_lengths"] = [{"value": v} for v in sig["stems"]]
		if sig["harvested_in_containers"] and props.get("harvested_in_containers") \
				and is_unset(current.get("harvest_container")) and "harvest_container" not in settings:
			settings["harvest_container"] = "Bucket"
		if props.get("has_cut_stages") and site["cut_stages"] and not current.get("cut_stages"):
			tables["cut_stages"] = [{"value": v} for v in site["cut_stages"]]
		if props.get("has_head_size"):
			if site["default_head_size"] and is_unset(current.get("default_head_size")):
				settings["default_head_size"] = site["default_head_size"]
			if site["head_size_mandatory"] and not cint(current.get("head_size_mandatory")):
				settings["head_size_mandatory"] = 1

	method = dry_matter_method_to_set(props, current.get("dry_matter_method"), cp.dry_matter_method_default)
	if method and meta.has_field("dry_matter_method"):
		settings["dry_matter_method"] = method

	if settings.get("harvest_container"):
		from upande_production.production.logic import containers

		containers.ensure_uom(settings["harvest_container"])
	updates = {k: 1 for k in cp.PROPERTY_KEYS if props.get(k) and not cint(current.get(k)) and meta.has_field(k)}
	for f, v in settings.items():
		if isinstance(v, list):
			tables[f] = [{c: r.get(c) for c in TABLE_COLUMNS.get(f, r.keys())} for r in v]
		elif meta.has_field(f):
			updates[f] = v
	updates["properties_set"] = 1
	frappe.db.set_value(FIELD_CROP, crop, updates, update_modified=False)
	for f, rows in tables.items():
		_insert_rows(FIELD_CROP, crop, f, rows)
	return True


def init_crops(cp) -> int:
	in_sections = crop_sections()
	pending = frappe.get_all(FIELD_CROP, filters={"properties_set": 0, "name": ("in", list(in_sections) or [""])},
		pluck="name", order_by="name asc")
	if not pending:
		return 0
	beds = {s for s in {s for ss in in_sections.values() for s in ss} if cp.section_layout(s) == "beds"}
	site = site_signals() if any(s in beds for c in pending for s in in_sections[c]) else None
	done = 0
	for crop in pending:
		if init_crop(crop, in_sections[crop], beds, site, cp):
			done += 1
	return done


def run(commit=False) -> dict:
	"""Fill section crop tables and set up crops from today's section flags. Idempotent; fills only unset values."""
	if not _ready():
		return {"skipped": True}
	from upande_production.production.logic import crop_properties as cp

	summary = {"sections_filled": fill_section_crops()}
	summary["crops_set_up"] = init_crops(cp)
	if commit:
		frappe.db.commit()
	frappe.logger("upande_production").info(f"crop properties setup: {summary}")
	return summary
