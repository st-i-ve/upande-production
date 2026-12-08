"""Crop groups and units: which crop group (Production Section) a unit, a cycle and a record show under.

Dashboards are decided by the crop group, not by the land. A cycle's group is the group of its crop
(crop_properties.group_of), the block's only when the crop is in none. A unit's `crop` is its current group: it
follows the cycle it grows (follow_cycle) and keeps its last group while it grows nothing. A unit grows one group at
a time. A parent unit (a pivot, a phase) is in its own group and in every group one of its live units is in, so a
pivot whose slices grow avocado and passion fruit shows under both, each listing only its own slices.
"""

import frappe
from frappe import _

from upande_production.production.logic import crop_properties

UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"
SECTION = "Production Section"
LIVE = ("Active", "Harvesting")
OPEN = ("Planned", "Active", "Harvesting")


# -- cycles ------------------------------------------------------------------------------------------


def cycle_group(field_crop, unit_group=None):
	"""The group of a cycle: its crop's group, else the unit's group."""
	return crop_properties.group_of(field_crop) or unit_group


def _group_name(section) -> str:
	return (frappe.db.get_value(SECTION, section, "crop_name") or section) if section else _("no crop group")


def check_one_group(cycle) -> None:
	"""A unit grows one crop group at a time: an Active or Harvesting cycle is refused while another Active or
	Harvesting cycle of a different group runs on the same unit."""
	if not cycle.get("unit") or not cycle.get("crop") or cycle.get("status") not in LIVE:
		return
	for other in frappe.get_all(CYCLE, filters={"unit": cycle.unit, "status": ("in", LIVE), "name": ("!=", cycle.name or ""),
			"crop": ("is", "set")}, fields=["name", "crop"]):
		if other.crop != cycle.crop:
			frappe.throw(_("{0} already grows {1} (cycle {2}); a block is in one crop group at a time. Close that cycle "
				"before running a {3} cycle on it.").format(cycle.unit, _group_name(other.crop), other.name,
				_group_name(cycle.crop)), frappe.ValidationError)


def follow_cycle(cycle) -> None:
	"""The unit moves to its cycle's group: when the cycle is Active or Harvesting, or Planned on a unit that runs no
	Active or Harvesting cycle (a fallow or new block). A Planned cycle behind a running one waits. db_set only."""
	unit, group = cycle.get("unit"), cycle.get("crop")
	if not unit or not group or cycle.get("status") not in OPEN:
		return
	if cycle.status == "Planned" and frappe.db.exists(CYCLE, {"unit": unit, "status": ("in", LIVE), "name": ("!=", cycle.name)}):
		return
	if frappe.db.get_value(UNIT, unit, "crop") != group:
		frappe.db.set_value(UNIT, unit, "crop", group, update_modified=False)


def check_unit_group(unit_doc) -> None:
	"""A unit's group follows its cycle: while it runs an Active or Harvesting cycle it cannot be put in another group."""
	if unit_doc.is_new() or not unit_doc.has_value_changed("crop") or not unit_doc.crop:
		return
	running = frappe.get_all(CYCLE, filters={"unit": unit_doc.name, "status": ("in", LIVE), "crop": ("is", "set")},
		fields=["name", "crop"], limit=1)
	if running and running[0].crop != unit_doc.crop:
		frappe.throw(_("{0} grows {1} (cycle {2}), so it shows under that crop group. Close the cycle before moving the "
			"block to {3}.").format(unit_doc.name, _group_name(running[0].crop), running[0].name, _group_name(unit_doc.crop)),
			frappe.ValidationError)


# -- records -----------------------------------------------------------------------------------------


def record_group(cycle=None, unit=None, given=None):
	"""The group a new record (harvest, sample, labour, grading, forecast ...) goes under: its cycle's, else the one
	given, else its unit's."""
	if cycle:
		group = frappe.db.get_value(CYCLE, cycle, "crop")
		if group:
			return group
	if given:
		return given
	return frappe.db.get_value(UNIT, unit, "crop") if unit else None


def stamp_record(doc, cycle_field="cycle", unit_field="unit", crop_field="crop") -> None:
	"""Set a record's group with record_group: a known cycle wins over the group already on the record."""
	doc.set(crop_field, record_group(doc.get(cycle_field), doc.get(unit_field), doc.get(crop_field)))


# -- units in a group --------------------------------------------------------------------------------


def _units(include_retired=False, fields=()) -> list:
	filters = {} if include_retired else {"status": ("!=", "Retired")}
	return frappe.get_all(UNIT, filters=filters, fields=["name", "crop", "parent_production_unit as parent", "status", *fields],
		limit_page_length=0)


def _members(rows, section) -> set:
	"""Pure: names of the rows in `section`: its own and every parent of one of them. Rows: name, crop, parent."""
	parent = {r["name"]: r.get("parent") for r in rows}
	out = set()
	for r in rows:
		if r.get("crop") != section:
			continue
		name = r["name"]
		while name and name in parent and name not in out:
			out.add(name)
			name = parent.get(name)
	return out


def names_in_group(section, include_retired=False) -> set:
	"""Names of the units in `section`: the units whose group it is, and every parent of one of them (a pivot is in
	each group one of its live slices is in). Retired units (and the parents they alone would bring in) are left out
	unless asked for."""
	if not section:
		return set()
	return _members(_units(include_retired), section)


def units_by_group(sections, fields=()) -> dict:
	"""{section: [unit rows (name, crop, parent, status, *fields)]} for each section, parents included (names_in_group).
	Retired units are left out."""
	rows = _units(fields=fields) if sections else []
	out = {}
	for s in sections or []:
		names = _members(rows, s)
		out[s] = [r for r in rows if r.name in names]
	return out


def in_group_filter(section, include_retired=False):
	"""A frappe.get_all filter value for `name`: ("in", names_in_group(section)), never empty."""
	return ("in", sorted(names_in_group(section, include_retired)) or [""])


def groups_of_unit(unit) -> set:
	"""The groups a unit is in: its own and those of its live units below it."""
	if not unit:
		return set()
	rows = _units()
	kids = {}
	for r in rows:
		kids.setdefault(r.parent, []).append(r)
	own = frappe.db.get_value(UNIT, unit, "crop")
	out = {own} if own else set()
	stack = [unit]
	while stack:
		for k in kids.get(stack.pop(), []):
			if k.crop:
				out.add(k.crop)
			stack.append(k.name)
	return out


def in_group(unit, section) -> bool:
	"""True when `unit` shows under `section` (its own group, or a live unit below it is in it)."""
	return bool(section) and section in groups_of_unit(unit)


# -- backfill (patch) --------------------------------------------------------------------------------


def backfill() -> dict:
	"""Cycles take their crop's group; units take the group of their running cycle. A crop listed in two groups stays
	in the first one and is taken out of the others (reported). Returns what moved."""
	crop_properties.clear_group_cache()
	duplicates = {}
	for fc in frappe.get_all(crop_properties.FIELD_CROP, pluck="name"):
		listed = crop_properties.groups_listing(fc)
		if len(listed) > 1:
			duplicates[fc] = {"kept": listed[0], "removed_from": listed[1:]}
			frappe.db.delete(crop_properties.SECTION_CROP, {"field_crop": fc, "parenttype": SECTION,
				"parentfield": "section_crops", "parent": ("in", listed[1:])})
	crop_properties.clear_group_cache()
	cycles = []
	for c in frappe.get_all(CYCLE, filters={"field_crop": ("is", "set")}, fields=["name", "field_crop", "crop"],
			limit_page_length=0):
		group = crop_properties.group_of(c.field_crop)
		if group and group != c.crop:
			frappe.db.set_value(CYCLE, c.name, "crop", group, update_modified=False)
			cycles.append((c.name, c.crop, group))
	units = []
	for c in frappe.get_all(CYCLE, filters={"status": ("in", LIVE), "crop": ("is", "set")}, fields=["unit", "crop"],
			order_by="start_date asc, creation asc", limit_page_length=0):
		current = frappe.db.get_value(UNIT, c.unit, "crop")
		if current and current != c.crop:
			frappe.db.set_value(UNIT, c.unit, "crop", c.crop, update_modified=False)
			units.append((c.unit, current, c.crop))
	return {"duplicates": duplicates, "cycles": cycles, "units": units}
