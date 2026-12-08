"""Silage Cycle.crop was a fixed list (Maize, Napier, Sorghum, Other); it is a Link to Production Field Crop now.

Each cycle's old value is matched to a Production Field Crop by name (case and spacing ignored). A value no crop
matches ("Other", or a crop the site never set up) is cleared and printed: the cycle keeps its costs, and a draft
asks for its crop on the next save. Idempotent: a value that already names a crop is left alone. A no-op on a
fresh site.
"""

import frappe


def _key(v) -> str:
	return " ".join(str(v or "").split()).lower()


def match(value, crops) -> str | None:
	"""The Production Field Crop `value` names: {key: name} built from each crop's name and crop_name. Pure."""
	return crops.get(_key(value))


def execute():
	if not (frappe.db.table_exists("Silage Cycle") and frappe.db.table_exists("Production Field Crop")):
		return
	crops = {}
	for c in frappe.get_all("Production Field Crop", fields=["name", "crop_name"], limit_page_length=0):
		crops.setdefault(_key(c.crop_name), c.name)
		crops[_key(c.name)] = c.name
	moved, cleared = 0, []
	for r in frappe.db.sql("select name, crop from `tabSilage Cycle` where ifnull(crop, '') != ''", as_dict=True):
		if r.crop in crops.values():
			continue
		hit = match(r.crop, crops)
		frappe.db.set_value("Silage Cycle", r.name, "crop", hit, update_modified=False)
		if hit:
			moved += 1
		else:
			cleared.append(f"{r.name} ({r.crop})")
	for c in cleared:
		print(f"silage_cycle_field_crop: {c}: no Production Field Crop of that name, crop cleared")
	print(f"silage_cycle_field_crop: {moved} cycles linked to their field crop, {len(cleared)} cleared")
