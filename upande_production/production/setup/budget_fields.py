"""The production target on ERPNext's Budget: how much a crop group is budgeted to harvest, beside the money.

A season budget is set against the crop group's cost centre (logic/production_budget.py). ERPNext's Budget holds
money only (one account, an amount and its distribution over the periods), so the quantity the money stands for
sits in these fields: the crop group, the quantity and its unit and the price per unit on the Budget, the quantity
of each period on its Budget Distribution row.

Declared here and rebuilt on every after_migrate (the pattern silage_fields.py follows): Budget is ERPNext's.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

MODULE = "Production"


def field_spec() -> dict:
	return {
		"Budget": [
			{"fieldname": "production_target_section", "fieldtype": "Section Break", "label": "Production target",
			 "insert_after": "budget_amount", "collapsible": 1, "module": MODULE},
			{"fieldname": "production_crop", "fieldtype": "Link", "label": "Crop group", "options": "Production Section",
			 "insert_after": "production_target_section", "in_standard_filter": 1, "search_index": 1, "module": MODULE,
			 "description": "Set when this budget is a crop group's season production target."},
			{"fieldname": "production_qty", "fieldtype": "Float", "label": "Target quantity",
			 "insert_after": "production_crop", "module": MODULE},
			{"fieldname": "production_uom", "fieldtype": "Link", "label": "Target unit", "options": "UOM",
			 "insert_after": "production_qty", "module": MODULE},
			{"fieldname": "production_target_col", "fieldtype": "Column Break", "insert_after": "production_uom",
			 "module": MODULE},
			{"fieldname": "production_price_per_uom", "fieldtype": "Currency", "label": "Price per unit",
			 "insert_after": "production_target_col", "module": MODULE,
			 "description": "The budget amount is the target quantity at this price."},
			{"fieldname": "production_notes", "fieldtype": "Small Text", "label": "Target notes",
			 "insert_after": "production_price_per_uom", "module": MODULE},
		],
		"Budget Distribution": [
			{"fieldname": "production_qty", "fieldtype": "Float", "label": "Target quantity", "insert_after": "amount",
			 "in_list_view": 1, "columns": 1, "module": MODULE},
		],
	}


def ensure_budget_fields():
	"""Create or update the fields above. A no-op before ERPNext's Budget (or this app's Production Section) exists."""
	if not (frappe.db.table_exists("Budget") and frappe.db.table_exists("Budget Distribution")
			and frappe.db.table_exists("Production Section")):
		return
	create_custom_fields(field_spec(), ignore_validate=True, update=True)
	frappe.clear_cache(doctype="Budget")
