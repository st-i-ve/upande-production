"""Onboarding: the first-run setup wizard and the review screen of an existing site.

The wizard walks a manager through sections (and their unit types, one of them ticked as the primary production
unit the dashboards count and name), the crops of each section, each crop's
properties and the settings those unlock, varieties and plug-ins. A site that already has blocks or varieties
sees a review screen instead, showing what the setup derived from its data. Nothing here knows a crop or a
section by name: every decision comes from the records and the properties.
"""

import frappe
from frappe import _
from frappe.utils import cint

from upande_production.production.logic import crop_groups, field_crops, unit_words
from upande_production.production.logic.settings import is_manager

SETTINGS = "Upande Production Settings"
SECTION = "Production Section"
UNIT_TYPE = "Production Unit Type"
FIELD_CROP = "Production Field Crop"

BEDS_LAUNCHER = "Crop Production desk"
FIELDS_LAUNCHER = "Production App"
LAYOUTS = ("fields", "beds")
UNIT_LABEL_FIELDS = ("parent_unit_label", "unit_label", "sub_unit_label")
SECTION_FIELDS = ("name", "crop_name", "crop_key", "desk_launcher", "unit_label", "parent_unit_label", "sub_unit_label",
	"accent_color", "enabled", "sort_order")


# -- pure helpers (no database) ------------------------------------------------------------------------------


def launcher_for(layout) -> str:
	"""The section's desk_launcher for a layout: "beds" -> the Crop Production desk, "fields" -> the Production app."""
	if layout == "beds":
		return BEDS_LAUNCHER
	if layout == "fields":
		return FIELDS_LAUNCHER
	raise ValueError(f"unknown layout {layout!r}")


def layout_of(desk_launcher) -> str:
	""""beds" iff the section opens on the Crop Production desk, else "fields" (the crop_properties rule)."""
	return "beds" if desk_launcher == BEDS_LAUNCHER else "fields"


def mode_for(has_data: bool) -> str:
	"""A site with blocks or varieties reviews what the setup derived; a blank one runs the wizard."""
	return "review" if has_data else "wizard"


def plugin_entries(hooks) -> list:
	"""The installed plug-ins' production_nav entries, as {group, label, url} only, first occurrence kept."""
	out, seen = [], set()
	for item in hooks or []:
		if not isinstance(item, dict) or not item.get("label") or not item.get("url"):
			continue
		row = {"group": item.get("group") or "More", "label": item["label"], "url": item["url"]}
		key = (row["group"], row["label"], row["url"])
		if key not in seen:
			seen.add(key)
			out.append(row)
	return out


def unit_labels(data: dict) -> list:
	"""The distinct non-blank unit labels a section form names, in field order."""
	out = []
	for f in UNIT_LABEL_FIELDS:
		v = (data.get(f) or "").strip() if isinstance(data.get(f), str) else data.get(f)
		if v and v not in out:
			out.append(v)
	return out


# -- reads ---------------------------------------------------------------------------------------------------


def completed() -> bool:
	"""Upande Production Settings > Onboarding completed; False while the field does not exist yet."""
	if not frappe.get_meta(SETTINGS).has_field("onboarding_completed"):
		return False
	return bool(cint(frappe.db.get_single_value(SETTINGS, "onboarding_completed")))


def has_data() -> bool:
	"""True when any section has blocks (Production Unit) or varieties."""
	return bool(frappe.db.exists("Production Unit", {"crop": ("is", "set")})
		or frappe.db.exists("Production Variety", {"crop": ("is", "set")}))


def _crop_props():
	from upande_production.production.logic import crop_properties

	return crop_properties


def sections() -> list:
	cp = _crop_props()
	rows = frappe.get_all(SECTION, fields=list(SECTION_FIELDS), order_by="sort_order asc, name asc", limit_page_length=0)
	out = []
	for r in rows:
		out.append({
			"name": r.name,
			"crop_name": r.crop_name,
			"crop_key": r.crop_key,
			"layout": layout_of(r.desk_launcher),
			"unit_label": r.unit_label,
			"parent_unit_label": r.parent_unit_label,
			"sub_unit_label": r.sub_unit_label,
			"accent_color": r.accent_color,
			"enabled": cint(r.enabled),
			"crops": list(cp.crops_in_section(r.name)),
			"properties": dict(cp.section_properties(r.name)),
		})
	return out


def crops() -> list:
	"""Every enabled crop with its effective properties, and its enabled sub-crops with theirs."""
	cp = _crop_props()
	out = []
	for c in field_crops.list_for(None, enabled_only=True):
		out.append({
			"name": c["name"],
			"crop_name": c["crop_name"],
			"crop_group": c["crop_group"],
			"harvest_uom": c["harvest_uom"],
			"properties": dict(cp.properties_of(c["name"])),
			"sub_crops": [
				{"name": s["name"], "sub_crop_name": s["sub_crop_name"], "properties": dict(cp.properties_of(c["name"], s["name"]))}
				for s in c.get("sub_crops") or []
			],
		})
	return out


def get_onboarding(labour_term: dict) -> dict:
	return {
		"mode": mode_for(has_data()),
		"completed": completed(),
		"can_edit": bool(is_manager()),
		"sections": sections(),
		"unit_types": frappe.get_all(UNIT_TYPE, pluck="name", order_by="name asc", limit_page_length=0),
		"primary_unit_types": sorted(unit_words.primary_types()),
		"crop_groups": crop_groups.tree(),
		"crops": crops(),
		"plugins": plugin_entries(frappe.get_hooks("production_nav")),
		"labour_term": labour_term,
	}


# -- writes (managers only) ----------------------------------------------------------------------------------


def require_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can change the farm setup."), frappe.PermissionError)


def ensure_unit_types(labels) -> list:
	"""Create the Production Unit Type records that do not exist yet. Returns the names created."""
	made = []
	for label in labels:
		if not frappe.db.exists(UNIT_TYPE, label):
			frappe.get_doc({"doctype": UNIT_TYPE, "unit_type_name": label}).insert()
			made.append(label)
	return made


def set_primary(unit_type, on) -> bool:
	"""Tick or untick Production Unit Type > Primary production unit (a site-wide flag: the dashboards count and name
	units of a primary type). Returns True when it changed."""
	if not unit_type or not frappe.db.exists(UNIT_TYPE, unit_type) or not frappe.get_meta(UNIT_TYPE).has_field("is_primary"):
		return False
	doc = frappe.get_doc(UNIT_TYPE, unit_type)
	if cint(doc.is_primary) == cint(on):
		return False
	doc.check_permission("write")
	doc.is_primary = cint(on)
	doc.save()
	return True


def save_section(data: dict) -> str:
	"""Insert, or update when data.name is set. crop_key is left to the controller; the name is fixed once made.
	unit_is_primary (optional): tick (or untick) the unit type as the primary production unit."""
	require_manager()
	data = dict(data or {})
	layout = data.get("layout") or "fields"
	if layout not in LAYOUTS:
		frappe.throw(_("Layout must be fields or beds."), frappe.ValidationError)
	for f in UNIT_LABEL_FIELDS:
		if isinstance(data.get(f), str):
			data[f] = data[f].strip() or None
	if not data.get("unit_label"):
		frappe.throw(_("Say what one block of this crop group is called."), frappe.ValidationError)
	ensure_unit_types(unit_labels(data))
	if data.get("unit_is_primary") is not None:
		set_primary(data["unit_label"], cint(data["unit_is_primary"]))
	row = {f: data.get(f) for f in UNIT_LABEL_FIELDS if f in data}
	row["desk_launcher"] = launcher_for(layout)
	if data.get("accent_color"):
		row["accent_color"] = data["accent_color"]
	if data.get("name"):
		doc = frappe.get_doc(SECTION, data["name"])
		doc.check_permission("write")
		doc.update(row)
		doc.save()
	else:
		name = (data.get("crop_name") or "").strip()
		if not name:
			frappe.throw(_("Give the crop group a name."), frappe.ValidationError)
		frappe.has_permission(SECTION, "create", throw=True)
		doc = frappe.get_doc({"doctype": SECTION, "crop_name": name, "enabled": 1, **row}).insert()
	return doc.name


def save_crop(data: dict) -> str:
	"""Insert, or update when data.name is set, through Production Field Crop. A crop group is required."""
	require_manager()
	data = dict(data or {})
	group = data.get("crop_group")
	if not group:
		frappe.throw(_("Choose the crop category."), frappe.ValidationError)
	row = {"crop_group": group}
	if data.get("harvest_uom"):
		row["harvest_uom"] = data["harvest_uom"]
	if data.get("name"):
		doc = frappe.get_doc(FIELD_CROP, data["name"])
		doc.check_permission("write")
		doc.update(row)
		doc.save()
	else:
		name = (data.get("crop_name") or "").strip()
		if not name:
			frappe.throw(_("Give the crop a name."), frappe.ValidationError)
		frappe.has_permission(FIELD_CROP, "create", throw=True)
		row.setdefault("harvest_uom", field_crops.DEFAULT_UOM)
		doc = frappe.get_doc({"doctype": FIELD_CROP, "crop_name": name, "enabled": 1, **row}).insert()
	return doc.name


def complete() -> bool:
	require_manager()
	if not frappe.get_meta(SETTINGS).has_field("onboarding_completed"):
		frappe.throw(_("Run a migrate first: the onboarding flag is not installed yet."), frappe.ValidationError)
	frappe.db.set_single_value(SETTINGS, "onboarding_completed", 1)
	return True
