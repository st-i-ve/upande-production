"""Idempotent setup for Production Unit Types and the primary flag.

* Makes the standard types (Farm, Block, Greenhouse, Bed ...) that do not exist yet. They used to ship as a
  fixture, but a fixture is re-imported on every migrate and would wipe a site's own descriptions and primary
  flags; here a type that exists is never touched.
* Marks a sensible primary type once, only where it is unambiguous: a "Greenhouse" or "Block" type whose units
  (not retired) all sit at the top of their tree or straight under a Farm unit. Nothing is marked while any
  type is already primary, and after the first decision a marker keeps a manager's later choice (even "none")
  from being undone. A site with no such units stays as it is: the dashboards then use the typed labels and
  count leaf units, as before.
* Copies each type's flag onto its units (Production Unit > is_primary_unit), which a fetched field would
  only pick up on the unit's next save.

Runs from install.after_sync and install.after_migrate (never a patch). No client records.
"""

import frappe

from upande_production.production.doctype.production_unit_type.production_unit_type import STANDARD

UNIT = "Production Unit"
UNIT_TYPE = "Production Unit Type"
DEFAULT_KEY = "upande_production_primary_unit_set"
CANDIDATES = ("Greenhouse", "Block")
GROUPING = "Farm"


def _ready() -> bool:
	return bool(frappe.db.exists("DocType", UNIT_TYPE)) and frappe.db.has_column(UNIT_TYPE, "is_primary")


def ensure_standard() -> list:
	made = []
	for name, description in STANDARD:
		if not frappe.db.exists(UNIT_TYPE, name):
			frappe.get_doc({"doctype": UNIT_TYPE, "unit_type_name": name, "description": description}).insert(
				ignore_permissions=True)
			made.append(name)
	return made


def unambiguous_primaries(units) -> list:
	"""Pure: the CANDIDATES whose every unit is top-level or directly under a Farm unit.
	units: [{name, unit_type, parent}] (not retired)."""
	type_of = {u["name"]: u.get("unit_type") for u in units}
	out = []
	for kind in CANDIDATES:
		mine = [u for u in units if u.get("unit_type") == kind]
		if mine and all(not u.get("parent") or type_of.get(u["parent"]) == GROUPING for u in mine):
			out.append(kind)
	return out


def mark_defaults() -> list:
	"""Mark the unambiguous primary types once. Returns the names marked."""
	if frappe.db.get_default(DEFAULT_KEY):
		return []
	if frappe.db.exists(UNIT_TYPE, {"is_primary": 1}):
		frappe.db.set_default(DEFAULT_KEY, "1")
		return []
	units = frappe.get_all(UNIT, filters={"status": ("!=", "Retired")},
		fields=["name", "unit_type", "parent_production_unit as parent"], limit_page_length=0)
	marked = [k for k in unambiguous_primaries(units) if frappe.db.exists(UNIT_TYPE, k)]
	for kind in marked:
		frappe.db.set_value(UNIT_TYPE, kind, "is_primary", 1, update_modified=False)
	if marked:
		frappe.db.set_default(DEFAULT_KEY, "1")
	return marked


def sync_units():
	"""Copy each type's primary flag onto its units."""
	if not frappe.db.has_column(UNIT, "is_primary_unit"):
		return
	frappe.db.sql(
		"""update `tabProduction Unit` u left join `tabProduction Unit Type` t on t.name = u.unit_type
		set u.is_primary_unit = ifnull(t.is_primary, 0)
		where u.is_primary_unit != ifnull(t.is_primary, 0)"""
	)


LABEL_FIELDS = ("parent_unit_label", "unit_label", "sub_unit_label")


def ensure_section_labels() -> list:
	"""A crop group's words for its units (Group / Block / Part of a Block Called) link to unit types. A word typed
	before it was a link, or one that names no type (e.g. "Phase"), would stop the crop group from saving: it becomes a
	unit type, the farm's own word kept. Returns the types made."""
	if not frappe.db.exists("DocType", "Production Section"):
		return []
	fields = [f for f in LABEL_FIELDS if frappe.db.has_column("Production Section", f)]
	made = []
	for sec in frappe.get_all("Production Section", fields=["name", *fields], limit_page_length=0):
		for f in fields:
			word = (sec.get(f) or "").strip()
			if word and word not in made and not frappe.db.exists(UNIT_TYPE, word):
				frappe.get_doc({"doctype": UNIT_TYPE, "unit_type_name": word,
					"description": f"The word the crop group {sec.name} uses for its units."}).insert(ignore_permissions=True)
				made.append(word)
	return made


def run(commit=False) -> dict:
	if not _ready():
		return {"skipped": "not migrated"}
	made = ensure_standard() + ensure_section_labels()
	marked = mark_defaults()
	sync_units()
	if commit:
		frappe.db.commit()
	return {"made": made, "marked": marked}
