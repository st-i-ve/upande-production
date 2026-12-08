"""Every production cycle is a Season: the "Planting" cycle type is retired.

cycle_setup has written "Season" for a long time; older cycles, sections and field crops may still hold
"Planting" (or a blank, or an old fish / bee type). Set each to "Season". Only the production doctypes are
touched: the bed sections' own Crop Cycle doctype (roses and summer flowers) is a different doctype and is
left alone. Guarded per table and column, and idempotent: a second run changes nothing.
"""

import frappe

FIELDS = (
	("Production Crop Cycle", "cycle_type"),
	("Production Section", "default_cycle_type"),
	("Production Field Crop", "default_cycle_type"),
)


def execute():
	for doctype, field in FIELDS:
		if not frappe.db.table_exists(doctype) or not frappe.db.has_column(doctype, field):
			continue
		frappe.db.sql(
			f"""update `tab{doctype}` set `{field}` = 'Season'
			where ifnull(`{field}`, '') != 'Season'"""
		)
