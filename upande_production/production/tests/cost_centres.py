"""Tests only: what accounts do (production never does) — make a cost centre and link it to a unit."""

import frappe

from upande_production.production.logic.settings import get_company


def assign_cost_centre(unit: str, company: str | None = None, parent: str | None = None) -> str:
	"""A cost centre named after the unit under the company's root (or `parent`), linked to the unit. Returns it."""
	u = frappe.db.get_value("Production Unit", unit, ["unit_name", "company", "is_group"], as_dict=True)
	company = company or u.company or get_company()
	existing = frappe.db.get_value("Cost Center", {"cost_center_name": u.unit_name, "company": company})
	if not existing:
		parent = parent or frappe.db.get_value("Cost Center", {"company": company, "is_group": 1,
			"parent_cost_center": ("is", "not set")})
		existing = frappe.get_doc({"doctype": "Cost Center", "cost_center_name": u.unit_name, "company": company,
			"parent_cost_center": parent, "is_group": u.is_group or 0}).insert(ignore_permissions=True).name
	frappe.db.set_value("Production Unit", unit, "cost_center", existing, update_modified=False)
	return existing
