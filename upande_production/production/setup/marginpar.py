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



def _flower_operations(crop, apply, report):
	"""Crop Field Activity rows name Field Operations (Field Activity was merged into them, see
	patches/merge_field_activity_into_field_operation.py), so each maps to itself. Returns {name: name}."""
	return {n: n for n in frappe.get_all("Field Operation", pluck="name")}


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

	Summer Flowers: one Production Protocol per variety that has a summer-flower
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


# -- Planning figures: Crop Protocol -> Production Variety (what the variety does) and Production Protocol
# (how the farm grows it). Blanks only: a figure someone has entered is never overwritten.

CYCLE_TYPE = {"Single flush cycle": "Single harvest"}
# the variety's harvest pattern that its growing cycle type implies (set only while the pattern is the default Once)
PATTERN = {"Perennial - continuous": "Continuous", "Perennial - distinct flushes": "Interval",
	"Multi-flush (cutback between flushes)": "Interval", "Single harvest": "Once"}
# Production Variety field <- Crop Protocol columns, first one that holds a value
VARIETY_FROM = {
	"plants_per_m2": ("plants_per_sqm",),
	"weeks_to_first_harvest": ("custom_sf_first_harvest_offset_weeks", "weeks_to_first_flush"),
	"harvest_interval_weeks": ("weeks_between_flushes", "flush_interval_weeks"),
	"weeks_in_ground": ("total_weeks_in_ground", "productive_life_weeks"),
	"establishment_weeks": ("custom_sf_establishment_weeks",),
	"total_flushes": ("total_flushes",),
	"stems_per_plant_life": ("total_stems_per_plant_life",),
	"stems_per_cut": ("stems_per_cut",),
	"field_losses_pct": ("reject_pct",),
	"harvest_weeks_per_year": ("custom_sf_harvest_weeks_per_year",),
	"growing_cycle_type": ("custom_sf_growing_cycle",),
}
PROTOCOL_FROM = {"net_bed_m2": ("custom_sf_sqm_net_per_bed",), "plants_per_bed": ("custom_sf_plants_per_bed",)}


def _first(cp, cols):
	for c in cols:
		v = cp.get(c)
		if v not in (None, "", 0, 0.0):
			return CYCLE_TYPE.get(v, v) if c == "custom_sf_growing_cycle" else v
	return None


def _flushes(cp):
	rows = frappe.get_all("Summer Flower Protocol Flush", filters={"parent": cp.name, "parenttype": "Crop Protocol"},
		fields=["flush_number", "weeks_from_planting", "stems_per_plant"], order_by="idx asc") \
		if frappe.db.table_exists("Summer Flower Protocol Flush") else []
	if rows:
		start = min(int(r.weeks_from_planting or 0) for r in rows)
		return [{"flush_number": r.flush_number, "weeks_after_first_flush": int(r.weeks_from_planting or 0) - start,
			"stems_per_plant": r.stems_per_plant} for r in rows if r.flush_number]
	return [{"flush_number": r.flush_number, "weeks_after_first_flush": r.weeks_after_first_flush, "stems_per_plant": r.stems_per_plant}
		for r in frappe.get_all("Crop Protocol Flush", filters={"parent": cp.name, "parenttype": "Crop Protocol"},
			fields=["flush_number", "weeks_after_first_flush", "stems_per_plant"], order_by="idx asc") if r.flush_number]


def _grades(cp):
	rows = frappe.get_all("Summer Flower Protocol Grade", filters={"parent": cp.name, "parenttype": "Crop Protocol"},
		fields=["grade", "allocation_pct"], order_by="idx asc") if frappe.db.table_exists("Summer Flower Protocol Grade") else []
	if rows:
		return [{"grade": r.grade, "share_pct": r.allocation_pct} for r in rows if r.grade]
	return [{"grade": f"{r.length_cm}cm", "share_pct": r.pct}
		for r in frappe.get_all("Crop Protocol Grade Mix", filters={"parent": cp.name, "parenttype": "Crop Protocol"},
			fields=["length_cm", "pct"], order_by="idx asc") if r.length_cm]


def seed_planning_figures(apply=False):
	"""Fill the Production Varieties' and Production Protocols' planning figures from the Crop Protocols linked to
	them (Crop Protocol.production_variety). One source per variety: Approved first, then the most recently changed.
	Blanks only. Dry run unless apply.

	bench --site marginpar.local execute upande_production.production.setup.marginpar.seed_planning_figures --kwargs '{"apply": 1}'
	"""
	apply = bool(int(apply)) if not isinstance(apply, bool) else apply
	report = {"applied": apply, "varieties": [], "protocols": [], "errors": []}
	if not (frappe.db.table_exists("Crop Protocol") and frappe.db.has_column("Crop Protocol", "production_variety")):
		return report
	cols = ["name", "farm", "production_variety", "custom_sf_protocol_status", "modified"]
	cols += [c for cs in list(VARIETY_FROM.values()) + list(PROTOCOL_FROM.values()) for c in cs if frappe.db.has_column("Crop Protocol", c)]
	by_variety = {}
	for cp in frappe.get_all("Crop Protocol", filters={"production_variety": ("is", "set")}, fields=list(dict.fromkeys(cols))):
		by_variety.setdefault(cp.production_variety, []).append(cp)
	for variety, cps in sorted(by_variety.items()):
		cp = sorted(cps, key=lambda c: (1 if c.get("custom_sf_protocol_status") == "Approved" else 0, str(c.modified)), reverse=True)[0]
		v = frappe.get_doc("Production Variety", variety)
		filled = [f for f, src in VARIETY_FROM.items() if v.meta.has_field(f) and not v.get(f) and _first(cp, src) is not None]
		for f in filled:
			v.set(f, _first(cp, VARIETY_FROM[f]))
		want = PATTERN.get(v.get("growing_cycle_type"))
		if want and want != "Once" and v.get("harvest_pattern") in (None, "", "Once"):
			v.harvest_pattern = want
			filled.append("harvest_pattern")
		if v.get("harvest_pattern") != "Interval" and "harvest_interval_weeks" in filled:
			filled.remove("harvest_interval_weeks")  # only an Interval pattern keeps an interval (derive clears it)
			v.harvest_interval_weeks = 0
		tables = []
		if not v.get("flushes") and (rows := _flushes(cp)):
			v.set("flushes", rows)
			tables.append(f"flushes ({len(rows)})")
		if not v.get("grade_mix") and (rows := _grades(cp)):
			v.set("grade_mix", rows)
			tables.append(f"grade mix ({len(rows)})")
		if filled or tables:
			entry = {"variety": variety, "source": cp.name, "fields": filled, "tables": tables}
			if apply:
				try:
					v.save(ignore_permissions=True)
				except Exception as e:
					entry["error"] = str(e)
					report["errors"].append(entry)
					frappe.clear_messages()
					continue
			report["varieties"].append(entry)
		for name in frappe.get_all("Production Protocol", filters={"variety": variety, "version_status": ("in", ["Draft", "Active", "Pending Approval"])}, pluck="name"):
			vals = {f: _first(cp, src) for f, src in PROTOCOL_FROM.items()}
			cur = frappe.db.get_value("Production Protocol", name, list(PROTOCOL_FROM), as_dict=True)
			vals = {f: x for f, x in vals.items() if x is not None and not cur.get(f)}
			if vals:
				report["protocols"].append({"protocol": name, "source": cp.name, "source_farm": cp.farm, "fields": sorted(vals)})
				if apply:
					frappe.db.set_value("Production Protocol", name, vals, update_modified=False)
	return report
