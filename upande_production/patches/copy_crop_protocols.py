"""Greenhouse convergence, phase 1 (copy): every Crop Protocol Version (and version-less Crop Protocol) becomes a
Production Protocol that keeps its source link (one protocol system, decision 2026-12-09). Copy only; readers switch
later. See production/logic/protocol_copy.py. Idempotent; prints counts. Also runnable by hand:
bench --site <site> execute upande_production.patches.copy_crop_protocols.execute

A no-op where there are no Crop Protocols (Mutara, Kaitet, a fresh site).
"""


def execute():
	from upande_production.production.logic import protocol_copy

	r = protocol_copy.run()
	print(f"copy_crop_protocols: {r['copied']} copied, {r['existing']} already copied, "
		f"{r['linked_previous']} linked to their previous version, {len(r['no_variety'])} without a variety, "
		f"{len(r['name_taken'])} names taken")
	for name in r["no_variety"] + r["name_taken"]:
		print(f"copy_crop_protocols: not copied: {name}")
