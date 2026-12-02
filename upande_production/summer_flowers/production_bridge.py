"""Where the flower form (Crop Protocol) meets the Production doctypes.

crop_type on a Crop Protocol is the form's switch (Roses or Summer Flowers): 151 fields show or hide
on it, so it stays. What the protocol is about, in Production terms, is held beside it:
  section             the Production Section (Summer Flowers, Standard Roses, Spray Roses)
  production_variety  the Production Variety of its variety item, made on that section when missing
so dry matter, casual labour, forecasts and the Production Protocols can reach flower data by the same
links every other crop uses. See docs/superpowers/specs/2026-12-01-standardise-production-doctypes.md.
"""

import frappe

SUMMER_FLOWERS = "Summer Flowers"
STANDARD_ROSES = "Standard Roses"
SPRAY_ROSES = "Spray Roses"


def item_of(doc):
	return doc.get("variety_item") or doc.get("variety")


def section_for(switch, item):
	"""The Production Section: the variety's own when it has one, else the site's mapping of its crop type,
	else read off the form's switch."""
	if item:
		own = frappe.db.get_value("Production Variety", {"item": item}, "crop")
		if own:
			return own
	# a crop type the site keeps (Upande Production Settings > Crop Type Sections), e.g. Spray Rose
	from upande_production.summer_flowers import crop_type_map

	if crop_type_map.is_kept(switch):
		return crop_type_map.section_of(switch)
	if switch == SUMMER_FLOWERS:
		wanted = SUMMER_FLOWERS
	elif switch == "Roses":
		text = " ".join(str(x or "") for x in (frappe.db.get_value("Item", item, ["item_name", "item_group"]) or ()) if item)
		wanted = SPRAY_ROSES if "spray" in f"{item} {text}".lower() else STANDARD_ROSES
	else:
		return None
	return wanted if frappe.db.exists("Production Section", wanted) else None


def ensure_variety(item, section, apply=True):
	"""The Production Variety for this item, made on the section when missing. Returns (name, created)."""
	if not item:
		return None, False
	name = frappe.db.get_value("Production Variety", {"item": item}, "name")
	if name:
		return name, False
	if not section or not frappe.db.exists("Item", item):
		return None, False
	label = frappe.db.get_value("Item", item, "item_name") or item
	if frappe.db.exists("Production Variety", label):  # variety_name is the name: keep it unique
		label = f"{label} ({item})"
	if not apply:
		return label, True
	doc = frappe.get_doc({"doctype": "Production Variety", "variety_name": label, "crop": section, "item": item})
	doc.insert(ignore_permissions=True)
	return doc.name, True


def link(doc):
	"""Crop Protocol before_validate: fill section and production_variety (making the variety if missing)."""
	item = item_of(doc)
	doc.section = section_for(doc.get("crop_type"), item)
	doc.production_variety = ensure_variety(item, doc.section)[0] if doc.section else None


def link_all(apply=False):
	"""Every Crop Protocol gets its section and Production Variety, and every flower Crop Cycle's item a
	Production Variety. Idempotent; dry run unless apply. Returns a report.

	bench --site <site> execute upande_production.summer_flowers.production_bridge.link_all --kwargs '{"apply": 1}'
	"""
	apply = bool(int(apply)) if not isinstance(apply, bool) else apply
	report = {"applied": apply, "varieties_created": [], "protocols_linked": 0, "protocols_unlinked": [], "cycle_items_without_variety": []}
	if not frappe.db.table_exists("Crop Protocol"):
		return report
	has_cols = frappe.db.has_column("Crop Protocol", "section") and frappe.db.has_column("Crop Protocol", "production_variety")
	item_cols = [c for c in ("variety_item", "variety") if frappe.db.has_column("Crop Protocol", c)]
	if not item_cols:
		return report
	for cp in frappe.get_all("Crop Protocol", fields=["name", "crop_type", *item_cols]):
		item = cp.get("variety_item") or cp.get("variety")
		section = section_for(cp.crop_type, item)
		variety, created = ensure_variety(item, section, apply) if section else (None, False)
		if created:
			report["varieties_created"].append({"variety": variety, "item": item, "section": section, "from": cp.name})
		if not (section and variety):
			report["protocols_unlinked"].append({"protocol": cp.name, "item": item, "crop_type": cp.crop_type})
			continue
		report["protocols_linked"] += 1
		if apply and has_cols:
			frappe.db.set_value("Crop Protocol", cp.name, {"section": section, "production_variety": variety}, update_modified=False)
	if frappe.db.table_exists("Crop Cycle") and frappe.db.has_column("Crop Cycle", "variety"):
		sf = frappe.db.has_column("Crop Cycle", "custom_is_summer_flower_cycle")
		fields = ["variety"] + (["custom_is_summer_flower_cycle"] if sf else [])
		seen = set()
		for cc in frappe.get_all("Crop Cycle", fields=fields, distinct=True):
			if not cc.variety or cc.variety in seen:
				continue
			seen.add(cc.variety)
			switch = SUMMER_FLOWERS if (cc.get("custom_is_summer_flower_cycle") if sf else 0) else "Roses"
			section = section_for(switch, cc.variety)
			variety, created = ensure_variety(cc.variety, section, apply)
			if created:
				report["varieties_created"].append({"variety": variety, "item": cc.variety, "section": section, "from": "Crop Cycle"})
			if not variety:
				report["cycle_items_without_variety"].append(cc.variety)
	return report
