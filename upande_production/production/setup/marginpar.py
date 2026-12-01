"""Margin Par's Production crops (roses and summer flowers). Inert unless run; safe to re-run.

bench --site marginpar.local execute upande_production.production.setup.marginpar.setup_marginpar

Follows the model the F&V demo uses (see production/demo/varieties_seed.py: Potatoes -> Shangi):
Production Section -> Production Variety (the product is on its Field Crop / Sub Crop; the varieties themselves are real data, not
created here). Flowers are sold by
the stem, so the yield UOM is Nos, the units are Greenhouse -> Bed, and nothing is packed in crates.
Their launcher tiles open the Crop Production desk pages (desk_launcher), not the Production app.
"""

import frappe

DESK = "Crop Production desk"
UOM = "Nos"
PARENT = "Farm"

CROPS = [
	# No demo varieties: Margin Par's real varieties come with its data (the summer flowers carry 61 of them,
	# their items named by the real codes), and a re-run must never recreate a stand-in such as "Orion".
	{"name": "Standard Roses", "key": "standard-roses", "accent": "#b8335a", "icon": "rose", "sort": 1,
	 "product": "Rose", "unit": "Greenhouse"},
	{"name": "Spray Roses", "key": "spray-roses", "accent": "#d46a8c", "icon": "spray-rose", "sort": 2,
	 "product": "Rose", "unit": "Greenhouse"},
	# The summer flowers are planted per block of beds, not per greenhouse.
	{"name": "Summer Flowers", "key": "summer-flowers", "accent": "#3b6fb6", "icon": "eryngium", "sort": 3,
	 "product": None, "unit": "Block"},
]


def _item_group():
	for g in ("Products", "All Item Groups"):
		if frappe.db.exists("Item Group", g):
			return g
	return frappe.db.get_value("Item Group", {"is_group": 0}) or "All Item Groups"


def _ensure_item(code):
	if frappe.db.exists("Item", code):
		return code
	frappe.get_doc({
		"doctype": "Item", "item_code": code, "item_name": code, "item_group": _item_group(),
		"stock_uom": UOM, "is_stock_item": 1, "include_item_in_manufacturing": 0,
	}).insert(ignore_permissions=True)
	return code


def _ensure_uom():
	if not frappe.db.exists("UOM", UOM):
		frappe.get_doc({"doctype": "UOM", "uom_name": UOM}).insert(ignore_permissions=True)


def _ensure_crop(c):
	vals = {
		"crop_key": c["key"], "accent_color": c["accent"], "icon_key": c["icon"],
		"parent_unit_label": PARENT, "unit_label": c["unit"], "sub_unit_label": "Bed",
		"yield_uom": UOM, "uses_crop_cycles": 1, "default_cycle_type": "Planting",
		"enabled": 1, "sort_order": c["sort"], "harvests_in_crates": 0, "desk_launcher": DESK,
	}
	name = frappe.db.get_value("Production Section", {"crop_key": c["key"]}) or frappe.db.get_value(
		"Production Section", {"crop_name": c["name"]})
	if name:
		doc = frappe.get_doc("Production Section", name)
		doc.update(vals)
		doc.save(ignore_permissions=True)
		return doc.name
	doc = frappe.get_doc({"doctype": "Production Section", "crop_name": c["name"], **vals})
	doc.insert(ignore_permissions=True)
	return doc.name


def setup_marginpar():
	_ensure_uom()
	for c in CROPS:
		if c["product"]:
			_ensure_item(c["product"])
		_ensure_crop(c)
	frappe.db.commit()
	return [c["name"] for c in CROPS]


# ---------------------------------------------------------------------------------------------- flower protocols
#
# The Production app's Protocols screen (Production Protocol: key and cultural activities, versioned and approved)
# is what Margin Par's flower crops now use. Crop Protocols belong to crop material planning, so this reads them
# once to start the Production Protocols from the data already on the site.

SF_CROP = "Summer Flowers"

# Field Activity.role -> Field Operation.activity_type (an empty role is a husbandry step: a key activity)
ROLE_TYPE = {"Planting": "Planting", "Pinching": "Key activity", "Harvesting": "Harvesting", "Uprooting": "Uprooting"}
TYPE_CATEGORY = {"Planting": "Other", "Key activity": "Pruning", "Harvesting": "Harvesting", "Uprooting": "Other"}


def _flower_operations(crop, apply, report):
	"""A Field Operation per Field Activity, found by name when it exists. Returns {activity name: operation name}."""
	ops = {}
	for fa in frappe.get_all("Field Activity", fields=["name", "activity_name", "role"], order_by="idx asc, name asc"):
		label = fa.activity_name or fa.name
		atype = ROLE_TYPE.get(fa.role or "", "Key activity")
		existing = frappe.db.get_value("Field Operation", {"crop": crop, "operation_name": label})
		if existing:
			ops[fa.name] = existing
			report["operations_existing"].append(label)
			continue
		report["operations_created"].append({"operation": label, "activity_type": atype})
		if apply:
			doc = frappe.get_doc({
				"doctype": "Field Operation", "crop": crop, "operation_name": label, "activity_type": atype,
				"category": TYPE_CATEGORY[atype], "is_harvest": 1 if atype == "Harvesting" else 0,
			}).insert(ignore_permissions=True)
			ops[fa.name] = doc.name
		else:
			ops[fa.name] = f"(new) {label}"
	return ops


def _source_rows(cp):
	"""The key-activity source of a Crop Protocol: its current version's Crop Field Activity rows, else its own."""
	version = cp.get("custom_sf_current_version")
	if version and frappe.db.exists("Crop Protocol Version", version):
		rows = frappe.get_all("Crop Field Activity", filters={"parent": version, "parenttype": "Crop Protocol Version"},
			fields=["activity", "weeks_from_planting", "notes", "idx"], order_by="idx asc")
		if rows:
			return rows, f"version {version}"
	rows = frappe.get_all("Crop Field Activity", filters={"parent": cp.name, "parenttype": "Crop Protocol"},
		fields=["activity", "weeks_from_planting", "notes", "idx"], order_by="idx asc")
	return rows, ("protocol itself (no current version rows)" if rows else "no activities on the source")


def _pick_source(candidates):
	"""One Crop Protocol per variety (they are per variety and farm): Approved first, then the one with most
	activities, then the most recently changed."""
	def key(cp):
		n = len(_source_rows(cp)[0])
		return (1 if cp.custom_sf_protocol_status == "Approved" else 0, n, str(cp.modified))
	return sorted(candidates, key=key, reverse=True)[0]


def seed_flower_protocols(apply=False):
	"""Start Margin Par's flower Production Protocols from the Crop Protocols already on the site.

	bench --site marginpar.local execute upande_production.production.setup.marginpar.seed_flower_protocols
	bench --site marginpar.local execute upande_production.production.setup.marginpar.seed_flower_protocols --kwargs '{"apply": 1}'

	Summer Flowers: a Field Operation per Field Activity, and one Production Protocol per variety that has a summer-flower
	Crop Protocol (its current version's Crop Field Activity rows become key activities; cultural activities start
	empty). Active when the source Crop Protocol is Approved, else Draft. Rows already there are left alone, so a
	re-run adds only what is missing and never overwrites what was edited. Without `apply` nothing is written.
	Returns a report of what was (or would be) made and what could not be.
	"""
	apply = bool(int(apply)) if not isinstance(apply, bool) else apply
	report = {
		"applied": apply, "operations_created": [], "operations_existing": [],
		"protocols_created": [], "protocols_existing": [], "skipped": [], "farms_not_used": [], "week_zero_raised_to_1": 0,
		"roses": {},
	}
	if not frappe.db.exists("Production Section", SF_CROP) or not frappe.db.exists("DocType", "Crop Protocol"):
		report["skipped"].append({"what": "Summer Flowers", "why": "no Production Crop or Crop Protocol on this site"})
		return report
	ops = _flower_operations(SF_CROP, apply, report)

	by_item = {}
	for cp in frappe.get_all("Crop Protocol", filters={"crop_type": SF_CROP},
			fields=["name", "variety", "variety_item", "farm", "custom_sf_protocol_status", "custom_sf_current_version",
				"custom_sf_approved_by", "custom_sf_approved_on", "modified"]):
		item = cp.variety_item or cp.variety
		if not item:
			report["skipped"].append({"what": cp.name, "why": "no variety item"})
			continue
		by_item.setdefault(item, []).append(cp)

	for item, candidates in sorted(by_item.items()):
		var = frappe.db.get_value("Production Variety", {"crop": SF_CROP, "item": item}, ["name", "variety_name"], as_dict=True)
		if not var:
			report["skipped"].append({"what": item, "why": "no Production Variety for this item on Summer Flowers",
				"crop_protocols": [c.name for c in candidates]})
			continue
		name = var.variety_name
		if frappe.db.exists("Production Protocol", name):
			report["protocols_existing"].append(name)
			continue
		cp = _pick_source(candidates)
		report["farms_not_used"] += [{"protocol": name, "crop_protocol": c.name, "farm": c.farm}
			for c in candidates if c.name != cp.name]
		rows, origin = _source_rows(cp)
		key, unmapped = [], []
		for r in rows:
			op = ops.get(r.activity)
			if not op:
				unmapped.append(r.activity)
				continue
			week = int(r.weeks_from_planting or 0)
			if week < 1:
				week = 1
				report["week_zero_raised_to_1"] += 1
			key.append({"operation": op, "week": week, "repeats": "Every cycle", "description": r.notes or None})
		key.sort(key=lambda k: k["week"])  # stable: same-week rows keep the source order
		for a in unmapped:
			report["skipped"].append({"what": f"{name}: activity {a}", "why": "no Field Operation for it"})
		approved = cp.custom_sf_protocol_status == "Approved"
		entry = {"protocol": name, "variety": var.name, "item": item, "source": cp.name, "origin": origin, "farm": cp.farm,
			"status": "Active" if approved else "Draft", "key_activities": len(key)}
		doc = frappe.get_doc({
			"doctype": "Production Protocol", "protocol_name": name, "protocol_family": name, "crop": SF_CROP,
			"variety": var.name, "item": item, "version": 1, "version_status": entry["status"],
			"approved_by": cp.custom_sf_approved_by if approved and frappe.db.exists("User", cp.custom_sf_approved_by) else None,
			"approved_at": cp.custom_sf_approved_on if approved else None,
			"key_activities": key, "cultural_activities": [],
		})
		if not apply:
			try:
				doc.validate()  # the same checks the insert would make
			except Exception as e:
				entry["error"] = str(e)
				report["skipped"].append({"what": name, "why": str(e)})
				continue
			report["protocols_created"].append(entry)
			continue
		try:
			doc.insert(ignore_permissions=True)
		except Exception as e:
			entry["error"] = str(e)
			report["skipped"].append({"what": name, "why": str(e)})
			continue
		report["protocols_created"].append(entry)

	# Roses: nothing carries activities to start from (Crop Protocol growth stages are what there is).
	for ct in ("Standard Roses", "Spray Roses"):
		if frappe.db.exists("Production Section", ct):
			report["roses"][ct] = {"production_protocols_seeded": 0}
	rose_cps = frappe.get_all("Crop Protocol", filters={"crop_type": "Roses"}, pluck="name")
	staged = [n for n in rose_cps if frappe.db.count("Crop Protocol Growth Stage", {"parent": n})]
	report["roses"]["crop_protocols"] = len(rose_cps)
	report["roses"]["with_growth_stages"] = len(staged)
	report["roses"]["note"] = "growth stages (not activities) are all a rose Crop Protocol carries; none seeded"
	return report  # `bench execute` commits
