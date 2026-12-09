"""Greenhouse convergence, phase 1 (copy): a Production Unit for each flower Block (with its warehouse) and for each
rose greenhouse warehouse that holds beds, under a farm parent unit. Never a cost centre (decision 2026-12-09).
See production/logic/greenhouse_units.py. Idempotent (matched on the warehouse); prints counts; touches no Block or
Bed. Also runnable by hand: bench --site <site> execute upande_production.patches.greenhouse_units.execute

A no-op on a site without Blocks and without bed-holding Greenhouse warehouses lacking a unit. Mutara has six such
warehouses but no crop group whose unit word is Greenhouse, so nothing is made there (the count is printed).
"""


def execute():
	from upande_production.production.logic import greenhouse_units

	r = greenhouse_units.run()
	print(f"greenhouse_units: {r['blocks']} blocks, {r['units_made']} units made, {r['units_existing']} had one, "
		f"{r['warehouses_made']} warehouses and {len(r['group_warehouses_made'])} farm group warehouses made, "
		f"{len(r['farm_units_made'])} farm units made, {len(r['skipped'])} skipped")
	for name, why in r["skipped"][:50]:
		print(f"greenhouse_units: skipped {name}: {why}")
	if r["greenhouses_waiting"]:
		print(f"greenhouse_units: {r['greenhouses_waiting']} greenhouse warehouses with beds wait for a crop group whose "
			"unit word is Greenhouse (this site has none, or several); run again once it is set up")
