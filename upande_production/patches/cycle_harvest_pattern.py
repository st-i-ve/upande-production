"""Cycles show their variety's harvest pattern instead of a cycle type. Copy the pattern onto existing
cycles, and fold the old fish and bee cycle types (Pond Cycle, Hive Season) into Season."""

import frappe


def execute():
	frappe.reload_doc("production", "doctype", "production_crop_cycle")
	frappe.db.sql(
		"""update `tabProduction Crop Cycle` c join `tabProduction Variety` v on v.name = c.variety
		set c.harvest_pattern = v.harvest_pattern"""
	)
	frappe.db.sql(
		"""update `tabProduction Crop Cycle` set cycle_type = 'Season'
		where ifnull(cycle_type, '') not in ('Season', 'Planting')"""
	)
	if frappe.db.has_column("Production Section", "default_cycle_type"):
		frappe.db.sql(
			"""update `tabProduction Section` set default_cycle_type = 'Season'
			where ifnull(default_cycle_type, '') not in ('Season', 'Planting')"""
		)
