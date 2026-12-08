"""Dashboards follow the crop group (Production Section) of the crop a block grows, not the land.

* A crop listed in two crop groups stays in the first (oldest listing) and is taken out of the others (printed).
* Each cycle's crop group becomes its crop's group (crop_properties.group_of) where they differ.
* Each block running an Active or Harvesting cycle takes that cycle's crop group.

Idempotent: a second run finds nothing to move. See production/logic/unit_groups.py.
"""

import frappe


def execute():
	if not (frappe.db.table_exists("Production Section Crop") and frappe.db.has_column("Production Crop Cycle", "field_crop")):
		return
	from upande_production.production.logic import unit_groups

	out = unit_groups.backfill()
	for crop, d in out["duplicates"].items():
		print(f"cycle_crop_groups: {crop} was in {', '.join([d['kept'], *d['removed_from']])}; kept in {d['kept']}, "
			f"taken out of {', '.join(d['removed_from'])}")
	for name, old, new in out["cycles"]:
		print(f"cycle_crop_groups: cycle {name} {old or '-'} -> {new}")
	for unit, old, new in out["units"]:
		print(f"cycle_crop_groups: block {unit} {old or '-'} -> {new}")
	print(f"cycle_crop_groups: {len(out['cycles'])} cycles and {len(out['units'])} blocks moved, "
		f"{len(out['duplicates'])} crops were in more than one crop group")
