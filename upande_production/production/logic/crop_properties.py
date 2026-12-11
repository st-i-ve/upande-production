"""Crop properties: what a crop does (cycles, flowering, stem lengths, harvest containers, dry matter ...).

A crop (Production Field Crop) carries one checkbox per property; a sub-crop may override any of them with
Yes / No (blank inherits). A farm section (Production Section) is a grouping of crops through its "Crops in this
section" table; when that table is empty the section's crops are the crops of its enabled varieties. A section
has a property when one of its candidates has it: a crop with enabled sub-crops counts as its sub-crops, a crop
without sub-crops counts as itself. A section with no crops at all falls back to its own flags (section_defaults).

Nothing here branches on crop or section names: behaviour follows from properties, layout and data.
"""

import frappe
from frappe.utils import cint, flt

FIELD_CROP = "Production Field Crop"
SUB_CROP = "Production Sub Crop"
SECTION = "Production Section"
SECTION_CROP = "Production Section Crop"
VARIETY = "Production Variety"
BEDS_LAUNCHER = "Crop Production desk"

PROPERTIES = [
	{"key": "uses_crop_cycles", "label": "Uses crop cycles", "settings": []},
	{"key": "has_flowering", "label": "Has flowering / buds", "settings": ["bud_stages", "weeks_to_first_flowering"]},
	{"key": "has_stem_lengths", "label": "Stem length grading", "settings": ["stem_lengths"]},
	{"key": "has_cut_stages", "label": "Has cut stages", "settings": ["cut_stages"]},
	{"key": "has_head_size", "label": "Head size", "settings": ["default_head_size", "head_size_mandatory"]},
	{"key": "harvested_in_containers", "label": "Harvested in containers", "settings": [
		"harvest_container", "content_per_container"]},
	{"key": "has_count_sizes", "label": "Count sizes", "settings": ["count_sizes"]},
	{"key": "has_flushes", "label": "Flushes (perennial cuts)", "settings": ["weeks_between_cuts", "flushes_per_planting"]},
	{"key": "dry_matter_testing", "label": "Dry matter testing", "settings": [
		"dry_matter_method", "dry_matter_on", "dry_matter_target_pct", "dry_matter_max_pct", "dm_gain_per_week",
		"dry_matter_from_stage"]},
	{"key": "grown_for_food", "label": "Food crop (for consumption)", "settings": []},
	{"key": "grown_for_silage", "label": "Grown for silage", "settings": []},
	{"key": "has_irrigation", "label": "Irrigation", "settings": ["irrigation_mm_week"]},
	{"key": "harvest_grading", "label": "Graded at harvest", "settings": ["grades"]},
	{"key": "tree_yield_model", "label": "Tree yield model (yield by tree age, fruit counts, picking plan)", "settings": [
		"price_per_kg", "harvest_days_per_week", "min_trees_to_override_curve", "default_kg_per_picker_day",
		"plausible_kg_per_picker_day_min", "plausible_kg_per_picker_day_max", "stale_sample_weeks", "default_pick_weeks"]},
]

PROPERTY_KEYS: tuple[str, ...] = tuple(p["key"] for p in PROPERTIES)
SETTINGS_OF: dict[str, list[str]] = {p["key"]: list(p["settings"]) for p in PROPERTIES}

SAMPLES = "Samples"
TAGGED_FRUIT = "Tagged fruit"


# -- pure ------------------------------------------------------------------------------------------


def _flag(v) -> int:
	if isinstance(v, str):
		v = v.strip()
		if v.lower() in ("", "0", "no", "false", "none"):
			return 0
		try:
			return 1 if float(v) else 0
		except ValueError:
			return 1
	return 1 if v else 0


def effective(crop_values: dict, overrides: dict | None = None) -> dict[str, int]:
	"""{key: 0|1} for every property key: the crop's tick, unless the sub-crop override says Yes (1) or No (0).
	A blank or missing override inherits; keys that are not property keys are ignored. Pure."""
	crop_values = crop_values or {}
	overrides = overrides or {}
	out = {}
	for key in PROPERTY_KEYS:
		ov = overrides.get(key)
		if ov == "Yes":
			out[key] = 1
		elif ov == "No":
			out[key] = 0
		else:
			out[key] = _flag(crop_values.get(key))
	return out


def dry_matter_method_default(props: dict) -> str:
	"""How dry matter is followed when nothing says otherwise: tagged fruit for a tree yield model, else samples. Pure."""
	return TAGGED_FRUIT if _flag((props or {}).get("tree_yield_model")) else SAMPLES


def _or(dicts) -> dict[str, int]:
	out = {k: 0 for k in PROPERTY_KEYS}
	for d in dicts:
		for k in PROPERTY_KEYS:
			if _flag(d.get(k)):
				out[k] = 1
	return out


# -- reading ---------------------------------------------------------------------------------------


def _fields_present(doctype, fieldnames) -> list:
	"""The fieldnames the doctype has now (a site may not have migrated the new columns yet)."""
	if not frappe.db.exists("DocType", doctype):
		return []
	meta = frappe.get_meta(doctype)
	return [f for f in fieldnames if meta.has_field(f)]


def _crop_values(field_crop) -> dict:
	fields = _fields_present(FIELD_CROP, PROPERTY_KEYS)
	if not field_crop or not fields:
		return {}
	return frappe.db.get_value(FIELD_CROP, field_crop, fields, as_dict=True) or {}


def _overrides(sub_crop) -> dict:
	fields = _fields_present(SUB_CROP, PROPERTY_KEYS)
	if not sub_crop or not fields:
		return {}
	return frappe.db.get_value(SUB_CROP, sub_crop, fields, as_dict=True) or {}


def properties_of(field_crop: str, sub_crop: str | None = None) -> dict[str, int]:
	"""The crop's effective properties, with the sub-crop's overrides when one is given."""
	return effective(_crop_values(field_crop), _overrides(sub_crop))


def _section_crop_table(section) -> list:
	if not section or not frappe.db.table_exists(SECTION_CROP):
		return []
	return frappe.get_all(SECTION_CROP, filters={"parent": section, "parenttype": SECTION, "parentfield": "section_crops"},
		pluck="field_crop", order_by="idx asc")


def crops_in_section(section: str) -> list[str]:
	"""The section's crops: its "Crops in this section" table in order (enabled crops only, no duplicates); when the
	table is empty, the distinct crops of the section's enabled varieties (by crop name)."""
	if not section:
		return []
	listed = [c for c in _section_crop_table(section) if c]
	if listed:
		enabled = set(frappe.get_all(FIELD_CROP, filters={"name": ("in", listed), "enabled": 1}, pluck="name"))
		out = []
		for c in listed:
			if c in enabled and c not in out:
				out.append(c)
		return out
	names = frappe.get_all(VARIETY, filters={"crop": section, "field_crop": ("is", "set"), "enabled": 1}, pluck="field_crop",
		distinct=True)
	if not names:
		return []
	return frappe.get_all(FIELD_CROP, filters={"name": ("in", names), "enabled": 1}, pluck="name", order_by="crop_name asc")


def _group_cache() -> dict:
	if frappe.flags.in_test:
		return {}  # tests roll back between cases inside one "request": nothing is kept
	cache = getattr(frappe.local, "crop_group_of", None)
	if cache is None:
		cache = frappe.local.crop_group_of = {}
	return cache


def clear_group_cache() -> None:
	"""Forget group_of's answers (a section's crops or a variety changed)."""
	frappe.local.crop_group_of = {}


def groups_listing(field_crop: str, exclude: str | None = None) -> list[str]:
	"""The sections whose "Crops in this section" table lists `field_crop` (oldest first), other than `exclude`."""
	if not field_crop or not frappe.db.table_exists(SECTION_CROP):
		return []
	filters = {"field_crop": field_crop, "parenttype": SECTION, "parentfield": "section_crops"}
	if exclude:
		filters["parent"] = ("!=", exclude)
	out = []
	for p in frappe.get_all(SECTION_CROP, filters=filters, pluck="parent", order_by="creation asc, idx asc"):
		if p not in out:
			out.append(p)
	return out


def group_of(field_crop: str | None) -> str | None:
	"""The crop group (Production Section) a crop is in: the section whose "Crops in this section" lists it; for a
	crop no table lists, the one section without a crop table that its enabled varieties sit in. None when the crop is
	in no group (or the varieties point at several). A crop is in one group (ProductionSection.validate). Cached for
	the request; see clear_group_cache."""
	if not field_crop:
		return None
	cache = _group_cache()
	if field_crop in cache:
		return cache[field_crop]
	listed = groups_listing(field_crop)
	group = listed[0] if listed else None
	if not group:
		sections = set(frappe.get_all(VARIETY, filters={"field_crop": field_crop, "enabled": 1, "crop": ("is", "set")},
			pluck="crop", distinct=True))
		sections = [s for s in sections if not _section_crop_table(s)]
		group = sections[0] if len(sections) == 1 else None
	cache[field_crop] = group
	return group


def section_layout(section_or_doc) -> str:
	""""beds" for a section run from the Crop Production desk (greenhouses and beds), else "fields"."""
	if not section_or_doc:
		return "fields"
	if isinstance(section_or_doc, str):
		launcher = frappe.db.get_value(SECTION, section_or_doc, "desk_launcher")
	else:
		launcher = section_or_doc.get("desk_launcher")
	return "beds" if launcher == BEDS_LAUNCHER else "fields"


def _has_child_rows(doctype, parenttype, parents, parentfield=None) -> bool:
	if not parents or not frappe.db.exists("DocType", doctype):
		return False
	filters = {"parenttype": parenttype, "parent": ("in", list(parents))}
	if parentfield:
		filters["parentfield"] = parentfield
	return bool(frappe.get_all(doctype, filters=filters, limit=1, pluck="name"))


def section_defaults(section: str, field_crop: str | None = None) -> dict[str, int]:
	"""What today's section flags and data say, as property values. Used to copy onto crops (narrowed to one crop's
	varieties with `field_crop`) and as the properties of a section that has no crops."""
	out = {k: 0 for k in PROPERTY_KEYS}
	if not section:
		return out
	wanted = ["uses_crop_cycles", "grown_for_silage", "harvests_in_crates", "irrigation_mm_week", "dry_matter_testing",
		"desk_launcher"]
	fields = _fields_present(SECTION, wanted)
	s = frappe.db.get_value(SECTION, section, fields, as_dict=True) if fields else None
	if not s:
		return out
	ucc = s.get("uses_crop_cycles")
	out["uses_crop_cycles"] = 1 if ucc is None else _flag(ucc)
	out["grown_for_silage"] = _flag(s.get("grown_for_silage"))
	out["harvested_in_containers"] = _flag(s.get("harvests_in_crates"))
	out["has_irrigation"] = 1 if flt(s.get("irrigation_mm_week")) > 0 else 0
	out["has_count_sizes"] = int(_has_child_rows("Production Crop Count Size", SECTION, [section], "count_sizes"))
	out["harvest_grading"] = int(_has_child_rows("Production Grade", SECTION, [section], "grades"))
	out["has_cut_stages"] = 1 if section_layout(s) == "beds" else 0

	vfilters = {"crop": section, "enabled": 1}
	if field_crop:
		vfilters["field_crop"] = field_crop
	vfields = _fields_present(VARIETY, ["dry_matter_testing", "is_flowering", "total_flushes", "growing_cycle_type"])
	varieties = frappe.get_all(VARIETY, filters=vfilters, fields=["name", *vfields], limit_page_length=0)
	names = [v.name for v in varieties]
	out["dry_matter_testing"] = 1 if _flag(s.get("dry_matter_testing")) or any(v.get("dry_matter_testing") == "Yes" for v in varieties) else 0
	out["tree_yield_model"] = int(_has_child_rows("Production Variety Yield Age", VARIETY, names))
	out["has_flowering"] = 1 if any(cint(v.get("is_flowering")) for v in varieties) else 0
	out["has_flushes"] = 1 if (any(cint(v.get("total_flushes")) > 0 or v.get("growing_cycle_type") for v in varieties)
		or _has_child_rows("Production Variety Flush", VARIETY, names)) else 0
	return out


def _sub_crops(field_crop) -> list:
	"""Enabled sub-crops of a crop with their overrides: [{name, sub_crop_name, overrides}]."""
	if not field_crop:
		return []
	fields = _fields_present(SUB_CROP, PROPERTY_KEYS)
	rows = frappe.get_all(SUB_CROP, filters={"field_crop": field_crop, "enabled": 1}, fields=["name", "sub_crop_name", *fields],
		order_by="sub_crop_name asc", limit_page_length=0)
	return [{"name": r.name, "sub_crop_name": r.sub_crop_name, "overrides": {k: r.get(k) for k in fields}} for r in rows]


def _crop_dry_matter_method(field_crop, props) -> str:
	value = None
	if field_crop and _fields_present(FIELD_CROP, ["dry_matter_method"]):
		value = frappe.db.get_value(FIELD_CROP, field_crop, "dry_matter_method")
	return value or dry_matter_method_default(props)


def _candidates(section) -> list[dict]:
	"""[{field_crop, sub_crop, properties}] for the section: a crop with enabled sub-crops counts as its sub-crops."""
	out = []
	for fc in crops_in_section(section):
		values = _crop_values(fc)
		subs = _sub_crops(fc)
		if subs:
			for s in subs:
				out.append({"field_crop": fc, "sub_crop": s["name"], "properties": effective(values, s["overrides"])})
		else:
			out.append({"field_crop": fc, "sub_crop": None, "properties": effective(values)})
	return out


def section_properties(section: str) -> dict[str, int]:
	"""The OR of the section's candidates' properties; the section's own flags when it has no crops."""
	cands = _candidates(section)
	if not cands:
		return section_defaults(section)
	return _or(c["properties"] for c in cands)


def has_property(section: str, key: str, field_crop: str | None = None, sub_crop: str | None = None) -> bool:
	"""With a crop: that crop's (or sub-crop's) property. Without: whether any crop of the section has it."""
	if field_crop:
		return bool(properties_of(field_crop, sub_crop).get(key))
	return bool(section_properties(section).get(key))


def section_payload(section: str) -> dict:
	"""The bootstrap fields of a section: layout, properties, dry_matter_method and its crops with their properties."""
	crops = crops_in_section(section)
	info = {}
	if crops:
		info = {r.name: r for r in frappe.get_all(FIELD_CROP, filters={"name": ("in", crops)},
			fields=["name", "crop_name", "crop_group", "color", "harvest_uom",
				*_fields_present(FIELD_CROP, ["harvest_container", "content_per_container"])], limit_page_length=0)}
	section_crops = []
	cand_props = []
	cand_methods = []
	for fc in crops:
		r = info.get(fc) or {}
		values = _crop_values(fc)
		own = effective(values)
		method = _crop_dry_matter_method(fc, own)
		subs = []
		for s in _sub_crops(fc):
			props = effective(values, s["overrides"])
			subs.append({"name": s["name"], "sub_crop_name": s["sub_crop_name"], "properties": props, "dry_matter_method": method})
			cand_props.append(props)
			cand_methods.append(method)
		if not subs:
			cand_props.append(own)
			cand_methods.append(method)
		section_crops.append({"name": fc, "crop_name": r.get("crop_name") or fc, "crop_group": r.get("crop_group"),
			"color": r.get("color"), "harvest_uom": r.get("harvest_uom"), "properties": own, "dry_matter_method": method,
			"harvest_container": r.get("harvest_container") if own.get("harvested_in_containers") else None,
			"content_per_container": r.get("content_per_container") if own.get("harvested_in_containers") else None,
			"sub_crops": subs})
	if cand_props:
		properties = _or(cand_props)
		# the section's method: that of the first candidate testing dry matter, else what its properties suggest
		method = next((m for p, m in zip(cand_props, cand_methods) if p.get("dry_matter_testing")), None) \
			or dry_matter_method_default(properties)
	else:
		properties = section_defaults(section)
		method = dry_matter_method_default(properties)
	return {"layout": section_layout(section), "properties": properties, "dry_matter_method": method,
		"section_crops": section_crops}
