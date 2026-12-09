"""Greenhouse convergence, phase 1 (copy): the crop group, crop and sub-crop of every old flower cycle's variety.

The old "Standard Roses" / "Spray Roses" crop groups fold into "Roses" (crop Roses, sub-crops Standard and Spray),
then each old Crop Cycle's variety item takes the crop its Item Group names (production/logic/flower_groups.py: the
mapping is data there). Crops and varieties are made where missing; old records are not touched and nothing is
deleted. Idempotent; prints counts. Also runnable by hand:
bench --site <site> execute upande_production.patches.flower_crop_groups.execute

A no-op where there are no old Crop Cycles and no folded crop groups (Mutara, Kaitet, a fresh site).
"""

KEYS = ("groups_made", "crops_made", "crops_listed", "sub_crops_made", "varieties_made", "varieties_aligned",
	"production_protocol_aligned", "production_crop_cycle_aligned", "folded", "crops_in_other_group",
	"sub_crop_clash", "groups_missing", "no_target")


def execute():
	from upande_production.production.logic import flower_groups

	r = flower_groups.run()
	if not any(r.values()):
		print("flower_crop_groups: nothing to do")
		return
	for key in KEYS:
		if r.get(key):
			print(f"flower_crop_groups: {key}: {len(r[key])}")
	for ig, n in sorted(r["no_crop"].items()):
		print(f"flower_crop_groups: {n} cycles of item group {ig} have no crop (they are not copied)")
