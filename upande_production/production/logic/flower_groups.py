"""Which crop group, crop and sub-crop an old flower record goes to (greenhouse convergence, phase 1).

Decided 2026-12-09 (docs/superpowers/specs/2026-12-08-greenhouse-convergence-plan.md, Decisions):

* A cycle's crop is the Item Group of its variety item. An item group that sits under an Item Group named like a crop
  group (Production Section) is a crop of that group: every child of Item Group "Summer Flowers" (Eryngium,
  Solidago ...) is a Summer Flowers crop. No crop list is kept in code: the item groups are the list.
* An item group that IS a crop group's name (items filed straight under "Summer Flowers") names no crop: those
  cycles are reported and not copied.
* Exceptions are the data table CROP_MAP below; old crop groups that fold into another are SECTION_FOLDS.
  Roses: one "Roses" group whose crop is Roses, with sub-crops Standard and Spray (the Production Sub Crop
  mechanism varieties are tagged with). The old "Standard Roses" / "Spray Roses" groups fold into it: their
  varieties take crop Roses and the matching sub-crop, their cycles and units follow. The old groups are not deleted
  or renamed; nothing targets them any more.

Everything here is idempotent and only adds or aligns; it never deletes a record.
"""

import frappe

from upande_production.production.logic import crop_properties

SECTION = "Production Section"
SECTION_CROP = "Production Section Crop"
FIELD_CROP = "Production Field Crop"
SUB_CROP = "Production Sub Crop"
VARIETY = "Production Variety"
PROTOCOL = "Production Protocol"
CYCLE = "Production Crop Cycle"
UNIT = "Production Unit"

SUMMER_FLOWERS = "Summer Flowers"
ROSES = "Roses"

# ------------------------------------------------------------------------------------------------------------------
# DATA (decided 2026-12-09). Change the mapping here, not the code below.
#
# Item group of an old cycle's variety item -> (crop group, crop, sub-crop or None). Item groups not listed follow
# the rule above (a child of an item group named like a crop group is that group's crop, named like the item group).
CROP_MAP = {
	"Rosa large flowered": (ROSES, "Roses", "Standard"),
	"Rosa small flowered": (ROSES, "Roses", "Spray"),
}
# Old crop groups folded into another: (crop group, crop, sub-crop). Their varieties, protocols, cycles and units move.
SECTION_FOLDS = {
	"Standard Roses": (ROSES, "Roses", "Standard"),
	"Spray Roses": (ROSES, "Roses", "Spray"),
}
# A block with no running cycle: flagged as a summer flower block, else not.
FLAGGED_BLOCK_GROUP = SUMMER_FLOWERS
UNFLAGGED_BLOCK_GROUP = ROSES
# ------------------------------------------------------------------------------------------------------------------


def resolve(item_group: str | None, parent_item_group: str | None, groups) -> tuple | None:
	"""Pure: (crop group, crop, sub-crop) for an item group, or None when it names no crop. `groups` is the set of
	crop group names the rule may use (the Production Sections, plus every CROP_MAP / SECTION_FOLDS target)."""
	if not item_group:
		return None
	if item_group in CROP_MAP:
		return CROP_MAP[item_group]
	if item_group in groups:
		return None  # filed straight under a crop group: no crop
	if parent_item_group and parent_item_group in groups:
		return (parent_item_group, item_group, None)
	return None


def target_groups() -> set:
	"""Crop group names the rule may use: the existing sections and the data tables' targets."""
	names = set(frappe.get_all(SECTION, pluck="name")) if frappe.db.table_exists(SECTION) else set()
	names.update(t[0] for t in CROP_MAP.values())
	names.update(t[0] for t in SECTION_FOLDS.values())
	return names - set(SECTION_FOLDS)


def for_item(item, groups=None) -> tuple | None:
	"""(crop group, crop, sub-crop) for a variety item, from its Item Group, or None."""
	if not item:
		return None
	ig = frappe.db.get_value("Item", item, "item_group")
	parent = frappe.db.get_value("Item Group", ig, "parent_item_group") if ig else None
	return resolve(ig, parent, groups if groups is not None else target_groups())


# -- making the targets -----------------------------------------------------------------------------------------


def _template_section(group):
	"""A section to copy a new group's settings from: one folded into it, else Summer Flowers, else none."""
	for old, target in SECTION_FOLDS.items():
		if target[0] == group and frappe.db.exists(SECTION, old):
			return old
	return SUMMER_FLOWERS if frappe.db.exists(SECTION, SUMMER_FLOWERS) else None


def ensure_group(group, report) -> bool:
	"""The crop group exists, made from its template section's settings when missing. Returns True when it exists."""
	if frappe.db.exists(SECTION, group):
		return True
	tpl = _template_section(group)
	if not tpl:
		report.setdefault("groups_missing", []).append(group)
		return False
	src = frappe.get_doc(SECTION, tpl)
	keep = ("accent_color", "icon_key", "parent_unit_label", "unit_label", "sub_unit_label", "yield_uom",
		"uses_crop_cycles", "default_cycle_type", "desk_launcher", "enabled")
	doc = frappe.get_doc({"doctype": SECTION, "crop_name": group, "crop_key": group, "crops_set": 1,
		**{k: src.get(k) for k in keep if src.meta.has_field(k)}})
	doc.insert(ignore_permissions=True)
	report.setdefault("groups_made", []).append(group)
	return True


def ensure_crop(group, crop, uom, report, like=None) -> bool:
	"""The crop exists and is listed in the group's crops. `like`: a crop to copy the Production Crop Group from."""
	if not frappe.db.exists(FIELD_CROP, crop):
		crop_group = frappe.db.get_value(FIELD_CROP, like, "crop_group") if like else None
		doc = frappe.get_doc({"doctype": FIELD_CROP, "crop_name": crop, "crop_group": crop_group, "harvest_uom": uom,
			"enabled": 1, "uses_crop_cycles": 1})
		doc.flags.ignore_mandatory = True  # crop_group: the flower crops on MP carry none
		doc.insert(ignore_permissions=True)
		report.setdefault("crops_made", []).append(crop)
	listed = crop_properties.groups_listing(crop)
	if group not in listed:
		if listed:  # a crop is in one group: listed elsewhere already, leave it and say so
			report.setdefault("crops_in_other_group", []).append((crop, listed[0], group))
			return listed[0] == group
		idx = (frappe.db.sql(f"select max(idx) from `tab{SECTION_CROP}` where parent=%s and parenttype=%s",
			(group, SECTION))[0][0] or 0) + 1
		frappe.get_doc({"doctype": SECTION_CROP, "parent": group, "parenttype": SECTION, "parentfield": "section_crops",
			"idx": idx, "field_crop": crop}).db_insert()
		frappe.db.set_value(SECTION, group, "crops_set", 1, update_modified=False)
		crop_properties.clear_group_cache()
		report.setdefault("crops_listed", []).append((crop, group))
	return True


def ensure_sub_crop(crop, sub, report) -> str | None:
	"""The sub-crop of `crop` named `sub` (Production Sub Crop names are unique: one of another crop is reported)."""
	if not sub:
		return None
	owner = frappe.db.get_value(SUB_CROP, sub, "field_crop")
	if owner and owner != crop:
		report.setdefault("sub_crop_clash", []).append((sub, owner, crop))
		return None
	if not owner:
		frappe.get_doc({"doctype": SUB_CROP, "sub_crop_name": sub, "field_crop": crop, "enabled": 1}).insert(
			ignore_permissions=True)
		report.setdefault("sub_crops_made", []).append((crop, sub))
	return sub


def ensure_target(target, uom, report, like=None) -> bool:
	group, crop, sub = target
	if not ensure_group(group, report):
		return False
	if not ensure_crop(group, crop, uom, report, like=like):
		return False
	if sub:
		ensure_sub_crop(crop, sub, report)
	return True


# -- aligning varieties and what hangs off them ------------------------------------------------------------------


def _set_if_changed(doctype, name, values, current) -> bool:
	diff = {k: v for k, v in values.items() if (current.get(k) or None) != (v or None)}
	if diff:
		frappe.db.set_value(doctype, name, diff, update_modified=False)
	return bool(diff)


def align_variety(variety, target, report) -> None:
	"""The variety, the protocols of it and its open-or-closed new cycles take the target group, crop and sub-crop."""
	group, crop, sub = target
	sub = sub if sub and frappe.db.get_value(SUB_CROP, sub, "field_crop") == crop else None
	values = {"crop": group, "field_crop": crop, "sub_crop": sub}
	cur = frappe.db.get_value(VARIETY, variety, list(values), as_dict=True) or {}
	if _set_if_changed(VARIETY, variety, values, cur):
		report.setdefault("varieties_aligned", []).append((variety, cur.get("crop"), group))
	for dt in (PROTOCOL, CYCLE):
		for row in frappe.get_all(dt, filters={"variety": variety}, fields=["name", "crop", "field_crop", "sub_crop"],
				limit_page_length=0):
			if _set_if_changed(dt, row.name, values, row):
				report.setdefault(f"{dt}_aligned".replace(" ", "_").lower(), []).append(row.name)


def ensure_variety(item, target, report) -> str | None:
	"""The Production Variety of the item, made in the target when missing, else aligned to it."""
	name = frappe.db.get_value(VARIETY, {"item": item}, "name")
	if not name:
		group, crop, sub = target
		label = frappe.db.get_value("Item", item, "item_name") or item
		if frappe.db.exists(VARIETY, label):
			label = f"{label} ({item})"
		sub = sub if sub and frappe.db.get_value(SUB_CROP, sub, "field_crop") == crop else None
		doc = frappe.get_doc({"doctype": VARIETY, "variety_name": label, "crop": group, "field_crop": crop,
			"sub_crop": sub, "item": item, "enabled": 1})
		doc.insert(ignore_permissions=True)
		report.setdefault("varieties_made", []).append(doc.name)
		return doc.name
	align_variety(name, target, report)
	return name


def fold_sections(report) -> None:
	"""Each SECTION_FOLDS group that exists hands its varieties, protocols, cycles and units to its target."""
	for old, target in SECTION_FOLDS.items():
		if not frappe.db.exists(SECTION, old):
			continue
		like = (crop_properties.crops_in_section(old) or [None])[0]
		if not ensure_target(target, "Nos", report, like=like):
			continue
		for v in frappe.get_all(VARIETY, filters={"crop": old}, pluck="name", limit_page_length=0):
			align_variety(v, target, report)
		group, crop, sub = target
		for dt in (PROTOCOL, CYCLE):
			for name in frappe.get_all(dt, filters={"crop": old}, pluck="name", limit_page_length=0):
				frappe.db.set_value(dt, name, {"crop": group, "field_crop": crop}, update_modified=False)
				report.setdefault("folded", []).append((dt, name))
		for name in frappe.get_all(UNIT, filters={"crop": old}, pluck="name", limit_page_length=0):
			frappe.db.set_value(UNIT, name, "crop", group, update_modified=False)
			report.setdefault("folded", []).append((UNIT, name))


def cycle_items() -> dict:
	"""{variety item: number of old Crop Cycles} for the old flower cycles."""
	if not (frappe.db.table_exists("Crop Cycle") and frappe.db.has_column("Crop Cycle", "variety")):
		return {}
	return {r[0]: r[1] for r in frappe.db.sql(
		"select variety, count(*) from `tabCrop Cycle` where ifnull(variety, '') != '' group by variety")}


def run() -> dict:
	"""Fold the old rose groups, then give every old cycle's variety item its crop group, crop and sub-crop (making
	the crop where it has cycles, and the variety where missing). Returns the report."""
	report = {"no_crop": {}}
	if not (frappe.db.table_exists(SECTION) and frappe.db.table_exists(VARIETY)):
		return report
	fold_sections(report)
	items = cycle_items()
	if not items:
		return report
	groups = target_groups()
	for item, count in sorted(items.items()):
		target = for_item(item, groups)
		if not target:
			ig = frappe.db.get_value("Item", item, "item_group") or "-"
			report["no_crop"].setdefault(ig, 0)
			report["no_crop"][ig] += count
			continue
		ig = frappe.db.get_value("Item", item, "item_group")
		uom = frappe.db.get_value("Item", item, "stock_uom") or "Nos"
		if not ensure_target(target, uom, report, like=ig if frappe.db.exists(FIELD_CROP, ig) else None):
			report.setdefault("no_target", []).append((item, target[0]))
			continue
		ensure_variety(item, target, report)
	crop_properties.clear_group_cache()
	return report
