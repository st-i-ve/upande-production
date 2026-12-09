"""Greenhouse convergence, phase 1 (copy): every old flower Crop Cycle becomes a Production Crop Cycle on its block's
unit, bed rows one to one, with a Crop Forecast from its flush schedule and weekly targets. The old cycles are not
touched. See production/logic/flower_cycle_copy.py. Idempotent (legacy_crop_cycle); prints counts. Also runnable by
hand: bench --site <site> execute upande_production.patches.copy_flower_cycles.execute

A no-op where there are no old Crop Cycles (Mutara, Kaitet, a fresh site).
"""


def execute():
	from upande_production.production.logic import flower_cycle_copy

	r = flower_cycle_copy.run()
	print(f"copy_flower_cycles: {r['cycles']} cycles, {r['copied']} copied, {r['existing']} already copied, "
		f"{r['previous_linked']} previous cycles linked, {r['forecasts']} forecasts made")
	for why, names in r["not_copied"].items():
		print(f"copy_flower_cycles: {len(names)} not copied ({why}): {', '.join(names[:10])}")
