"""Idempotent setup for "Sections a role may see" (Upande Production Settings, role_sections).

The Avocado Production Manager role used to be tied to one crop key in code. That limit is now data: a row per
(role, section) on Upande Production Settings. On a site that has the role, the first run lists for it every
section whose crops have the tree yield model (the crop properties setup runs first), then marks the table as set
up so a row a manager removes later is not put back. Nothing happens while no section has the property yet.

Runs from install.after_sync and install.after_migrate (never a patch).
"""

import frappe

SETTINGS = "Upande Production Settings"
CHILD = "Production Role Section"
LIMITED_ROLE = "Avocado Production Manager"
PROPERTY = "tree_yield_model"


def _ready() -> bool:
	return bool(frappe.db.exists("DocType", CHILD)) and frappe.get_meta(SETTINGS).has_field("role_sections_set")


def run(commit=False) -> dict:
	"""Seed the role table once. Returns {"rows": n} or {"skipped": reason}."""
	if not _ready():
		return {"skipped": "not migrated"}
	if frappe.db.get_single_value(SETTINGS, "role_sections_set"):
		return {"skipped": "already set up"}
	if not frappe.db.exists("Role", LIMITED_ROLE):
		return {"skipped": "no role"}
	from upande_production.api.avocado_model import model_sections

	sections = model_sections()
	if not sections:
		return {"skipped": "no section with the property"}
	have = set(frappe.get_all(CHILD, filters={"parenttype": SETTINGS, "parent": SETTINGS, "parentfield": "role_sections",
		"role": LIMITED_ROLE}, pluck="section"))
	idx = frappe.db.count(CHILD, {"parenttype": SETTINGS, "parent": SETTINGS, "parentfield": "role_sections"})
	rows = 0
	for section in sections:
		if section in have:
			continue
		idx += 1
		frappe.get_doc({"doctype": CHILD, "parent": SETTINGS, "parenttype": SETTINGS, "parentfield": "role_sections",
			"idx": idx, "role": LIMITED_ROLE, "section": section}).db_insert()
		rows += 1
	frappe.db.set_single_value(SETTINGS, "role_sections_set", 1)
	if commit:
		frappe.db.commit()
	return {"rows": rows}
