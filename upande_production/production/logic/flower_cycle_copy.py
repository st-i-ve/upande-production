"""Copy the old flower Crop Cycles into Production Crop Cycle (greenhouse convergence, phase 1: copy).

Each Crop Cycle without a copy (`Production Crop Cycle.legacy_crop_cycle`) becomes one Production Crop Cycle on the
unit of its block (or greenhouse), with its bed rows one to one, its stage dates and its dates and counts (field
map in docs/superpowers/specs/2026-12-08-greenhouse-convergence-plan.md §1). A second pass links `previous_cycle`
from `replaces`; then each copy with a flush schedule gets a Crop Forecast (the flush weeks' expected stems, the
weekly targets as overridden weeks; locked when the targets were validated).

The old cycle is not touched (royalty and biological-asset fields stay on it, decision 9). Phase 2 writes the back
link `Crop Cycle.production_crop_cycle`. A cycle with no unit or no crop (its item group names none) is reported, not
copied; a cycle the new rules refuse (e.g. two crop groups running on one block) is reported with the reason.

Hook point for the one-way copy that keeps the copies in step while planning and propagation still write the old
record (decision 8, a later slice): Crop Cycle.on_update -> copy_one(name, update=True) for a cycle that has a copy.
"""

import frappe
from frappe.utils import add_days, cint, flt, getdate, now_datetime

from upande_production.production.logic import field_crops, protocol_copy

OLD = "Crop Cycle"
NEW = "Production Crop Cycle"
FORECAST = "Crop Forecast"
BED_FIELDS = ("bed", "bed_length", "bed_width", "bed_area", "fraction_planted", "plants", "plants_remaining", "status")
STAGES = (("custom_actual_pinch_date", "Pinch"), ("actual_first_bending_date", "Bending 1"),
	("actual_second_bending_date", "Bending 2"))


# -- pure ------------------------------------------------------------------------------------------------------


def new_status(old_status, harvested: bool) -> str:
	"""The old cycle's real status (custom_sf_cycle_status, else status) as a Production Crop Cycle status."""
	if old_status in ("Ended", "Closed"):
		return "Closed"
	if old_status == "Planned":
		return "Planned"
	return "Harvesting" if harvested else "Active"


def monday(d):
	d = getdate(d)
	return add_days(d, -d.weekday())


def forecast_weeks(flushes, targets) -> list:
	"""[{week_start, generated_qty, overridden, override_qty}] from flush rows (harvest_date, expected_stems) and
	weekly target rows (week_start_date, target_stems; several grades a week are added up), by Monday."""
	gen, tgt = {}, {}
	for f in flushes or []:
		if f.get("harvest_date"):
			w = monday(f["harvest_date"])
			gen[w] = gen.get(w, 0) + flt(f.get("expected_stems"))
	for t in targets or []:
		if t.get("week_start_date"):
			w = monday(t["week_start_date"])
			tgt[w] = tgt.get(w, 0) + flt(t.get("target_stems"))
	out = []
	for w in sorted(set(gen) | set(tgt)):
		row = {"week_start": w, "generated_qty": gen.get(w, 0), "overridden": 0, "override_qty": 0}
		if w in tgt:
			row.update({"overridden": 1, "override_qty": tgt[w]})
		out.append(row)
	return out


# -- reading the old cycle -----------------------------------------------------------------------------------


def _col(field) -> bool:
	return frappe.db.has_column(OLD, field)


def unit_of(cc) -> str | None:
	"""The unit of an old cycle: the unit on its block's warehouse (Block.greenhouse, else `<block> - <abbr>`), else
	on its greenhouse."""
	block = cc.get("custom_block")
	if block:
		wh = frappe.db.get_value("Block", block, "greenhouse") if frappe.db.has_column("Block", "greenhouse") else None
		if not wh:
			farm = frappe.db.get_value("Block", block, "farm")
			company = frappe.db.get_value("Farm", farm, "company") if farm else None
			wh = frappe.db.get_value("Warehouse", {"warehouse_name": block, "company": company, "is_group": 0}, "name")
		unit = frappe.db.get_value("Production Unit", {"warehouse": wh}, "name") if wh else None
		if unit:
			return unit
	for f in ("greenhouse", "custom_greenhouse"):
		wh = cc.get(f)
		if wh:
			unit = frappe.db.get_value("Production Unit", {"warehouse": wh}, "name")
			if unit:
				return unit
	return None


def _harvested(cc, flushes) -> bool:
	return bool(cint(cc.get("custom_total_harvested_stems")) or any(cint(f.get("is_harvested")) or cint(f.get("actual_stems"))
		for f in flushes))


def _flushes(name):
	if not frappe.db.table_exists("Planting Calendar Flush"):
		return []
	return frappe.get_all("Planting Calendar Flush", filters={"parent": name, "parenttype": OLD},
		fields=["harvest_date", "expected_stems", "actual_stems", "is_harvested"], order_by="harvest_date asc",
		limit_page_length=0)


def _targets(name):
	if not frappe.db.table_exists("Crop Cycle Weekly Target"):
		return []
	return frappe.get_all("Crop Cycle Weekly Target", filters={"parent": name, "parenttype": OLD},
		fields=["week_start_date", "target_stems"], limit_page_length=0)


def _protocol(cc, variety):
	"""The Production Protocol for the copy: the copy of its Crop Protocol Version, else the Active copy of its Crop
	Protocol for the farm, else the variety's Active protocol. Only one of the same variety."""
	name = protocol_copy.copy_of(cc.get("custom_crop_protocol_version"), cc.get("crop_protocol"), cc.get("farm"))
	if not name:
		from upande_production.production.logic.stages import variety_protocol

		name = variety_protocol(variety)
	if name and frappe.db.get_value("Production Protocol", name, "variety") == variety:
		return name
	return None


def build(cc) -> tuple[dict | None, str | None]:
	"""(values for the new cycle, None) or (None, why it is not copied)."""
	unit = unit_of(cc)
	if not unit:
		return None, "no unit"
	item = cc.get("variety")
	variety = frappe.db.get_value("Production Variety", {"item": item}, ["name", "crop", "field_crop", "sub_crop"],
		as_dict=True) if item else None
	if not variety:
		return None, "no Production Variety for its item"
	if not variety.field_crop and field_crops.has_field_crops(variety.crop):
		return None, "no crop (its item group names none)"
	flushes = _flushes(cc.name)
	old_status = cc.get("custom_sf_cycle_status") if _col("custom_sf_cycle_status") else cc.get("status")
	status = new_status(old_status, _harvested(cc, flushes))
	planted = cc.get("custom_planting_date") or cc.get("planting_date")
	closed_on = (cc.get("custom_actual_uproot_date") or cc.get("cycle_end_date")) if status == "Closed" else None
	area_sqm = flt(cc.get("custom_area_planted_sqm")) or flt(cc.get("planted_area"))
	values = {
		"unit": unit, "crop": variety.crop, "field_crop": variety.field_crop, "sub_crop": variety.sub_crop,
		"variety": variety.name, "item": item, "status": status,
		"start_date": planted or getdate(cc.creation), "planting_date": planted, "existing_cycle": 1,
		"expected_harvest_start": flushes[0].harvest_date if flushes and flushes[0].harvest_date else None,
		"expected_harvest_end": cc.get("custom_planned_uproot_date") or cc.get("planned_uprooting_date"),
		"last_harvest_date": cc.get("custom_last_harvest_date"),
		"plant_count": cint(cc.get("qty_planted")),
		"plants_standing": cint(cc.get("custom_live_plant_count") or cc.get("plants_standing")),
		"area_ha": round(area_sqm / 10000.0, 4) if area_sqm else None,
		"protocol": _protocol(cc, variety.name),
		"closed_on": closed_on, "close_reason": "Uprooted" if closed_on else None,
		"bed_range": cc.get("bed_range"), "legacy_crop_cycle": cc.name, "notes": cc.get("notes"),
		"stage_actuals": [{"stage": label, "actual_date": cc.get(f)} for f, label in STAGES if cc.get(f)],
		"beds": [{k: r.get(k) for k in BED_FIELDS} for r in cc.get("beds") or []],
	}
	return values, None


# -- writing ---------------------------------------------------------------------------------------------------


def copy_one(name) -> tuple[str | None, str | None]:
	"""(new cycle, None) or (None, reason). Makes nothing when the cycle has a copy already."""
	existing = frappe.db.get_value(NEW, {"legacy_crop_cycle": name}, "name")
	if existing:
		return existing, None
	cc = frappe.get_doc(OLD, name).as_dict()
	values, why = build(cc)
	if not values:
		return None, why
	doc = frappe.get_doc({"doctype": NEW, **values})
	doc.flags.in_cycle_import = True
	doc.insert(ignore_permissions=True)
	return doc.name, None


def link_previous() -> int:
	"""Second pass: each copy's previous_cycle is the copy of the cycle its source replaced."""
	if not _col("replaces"):
		return 0
	copies = dict(frappe.db.sql(f"select legacy_crop_cycle, name from `tab{NEW}` where ifnull(legacy_crop_cycle, '') != ''"))
	n = 0
	for old, new in copies.items():
		if frappe.db.get_value(NEW, new, "previous_cycle"):
			continue
		replaced = frappe.db.get_value(OLD, old, "replaces")
		if replaced and replaced in copies:
			frappe.db.set_value(NEW, new, "previous_cycle", copies[replaced], update_modified=False)
			n += 1
	return n


def make_forecast(new, old) -> str | None:
	"""The copy's Crop Forecast from the old flush schedule and weekly targets, once."""
	if frappe.db.exists(FORECAST, {"cycle": new, "source_record": f"{OLD} {old}"}):
		return None
	weeks = forecast_weeks(_flushes(old), _targets(old))
	if not weeks:
		return None
	c = frappe.db.get_value(NEW, new, ["unit", "crop", "field_crop", "sub_crop", "item"], as_dict=True)
	validated = _col("custom_targets_status") and frappe.db.get_value(OLD, old, "custom_targets_status") == "Validated"
	uom = field_crops.harvest_uom(c.field_crop, frappe.db.get_value("Item", c.item, "stock_uom") if c.item else None, c.sub_crop)
	doc = frappe.get_doc({"doctype": FORECAST, "unit": c.unit, "cycle": new, "crop": c.crop, "field_crop": c.field_crop,
		"sub_crop": c.sub_crop, "season": weeks[0]["week_start"].isocalendar()[0], "source": "Model", "method": "Per cut",
		"uom": uom, "locked": 1 if validated else 0, "generated_on": now_datetime(), "source_record": f"{OLD} {old}",
		"basis": f"Copied from the flush schedule and weekly targets of {OLD} {old}.", "weeks": weeks})
	doc.flags.forecast_generator = True
	doc.insert(ignore_permissions=True)
	return doc.name


def run() -> dict:
	report = {"cycles": 0, "copied": 0, "existing": 0, "not_copied": {}, "previous_linked": 0, "forecasts": 0}
	if not (frappe.db.table_exists(OLD) and frappe.db.table_exists(NEW) and frappe.db.has_column(NEW, "legacy_crop_cycle")):
		return report
	names = frappe.get_all(OLD, pluck="name", order_by="creation asc", limit_page_length=0)
	if not names:
		return report
	done = set(frappe.get_all(NEW, filters={"legacy_crop_cycle": ("is", "set")}, pluck="legacy_crop_cycle",
		limit_page_length=0))
	for name in names:
		report["cycles"] += 1
		if name in done:
			report["existing"] += 1
			continue
		frappe.db.savepoint("flower_cycle_copy")
		try:
			new, why = copy_one(name)
		except Exception as e:
			frappe.db.rollback(save_point="flower_cycle_copy")
			new, why = None, f"refused: {frappe.utils.strip_html(str(e))[:140]}"
		if new:
			report["copied"] += 1
		else:
			report["not_copied"].setdefault(why, []).append(name)
	report["previous_linked"] = link_previous()
	if frappe.db.table_exists(FORECAST):
		for old, new in frappe.db.sql(f"select legacy_crop_cycle, name from `tab{NEW}` where ifnull(legacy_crop_cycle, '') != ''"):
			if make_forecast(new, old):
				report["forecasts"] += 1
	return report
