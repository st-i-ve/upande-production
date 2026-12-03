"""Test helper: limit a role to some sections ("Sections a role may see" on Upande Production Settings)."""

import frappe

SETTINGS = "Upande Production Settings"
CHILD = "Production Role Section"


def limit_role(role, *sections):
	"""Add a row per section for `role`; returns the row names (pass them to unlimit)."""
	names = []
	for section in sections:
		row = frappe.get_doc({"doctype": CHILD, "parent": SETTINGS, "parenttype": SETTINGS,
			"parentfield": "role_sections", "role": role, "section": section})
		row.db_insert()
		names.append(row.name)
	return names


def unlimit(names):
	for n in names or []:
		frappe.db.delete(CHILD, {"name": n})
