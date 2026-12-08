# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

# Entering a dry matter test the way the lab actually runs one.
#
# A test is not one number. Fruit is sorted into export count sizes — a low count is big
# fruit and a high count small fruit — and each size is dried
# and weighed separately, because a small fruit matures ahead of a big one on the
# same tree. So one visit to one block produces up to ten readings, and the desk
# form's one-record-at-a-time is the wrong shape for that: ten saves, ten chances
# to mistype the block.
#
# The lab records MOISTURE. Dry matter is the remainder, and the export window is
# set on the crop. Nobody should be doing that subtraction by hand — reading 0.77 as dry
# matter instead of moisture calls a green fruit ripe, and that is a rejected
# container.
#
# A visit is saved as one Dry Matter Test on the block's Production Unit (or on a group
# of blocks, a planting, when the fruit was taken per planting), one sample row per
# fruit size with its count size and dry matter.

import frappe
from frappe.utils import cint, flt, getdate, nowdate

from upande_production.api import avocado_model
from upande_production.production.logic import count_sizes

DOCTYPE = "Dry Matter Test"

# The export count sizes and the gram band each one covers are rows on the avocado
# Production Section (count_sizes); the window is its dry matter target and max.


def _dry_matter(moisture):
	"""Moisture as a fraction (0.77) or a percentage (77) — dry matter either way."""
	v = flt(moisture)
	if v <= 0:
		return 0.0
	if v <= 1.0:
		return round((1.0 - v) * 100, 1)
	if v >= 50:
		return round(100 - v, 1)
	# Between 1 and 50 it cannot be moisture for any fruit that exists: an avocado
	# is 60-85% water. Treated as already being dry matter.
	return round(v, 1)


@frappe.whitelist()
@avocado_model.scoped
def get_form(section=None):
	"""Everything the entry screen needs to draw itself."""
	model = avocado_model.load_model()
	blocks, source = [], None
	try:
		from upande_production.api.avocadoapi import _read_blocks

		rows, source = _read_blocks()
		blocks = sorted(
			({"block": r["name"], "farm": r.get("farm"), "planting_year": r.get("planting_year")}
			 for r in rows),
			key=lambda r: str(r["block"]),
		)
	except Exception:
		# No block master yet is not a reason to refuse a reading — an area-level
		# test is still worth recording.
		blocks = []

	# a planting area is a group of the section's blocks (a Production Unit with units under it)
	section = avocado_model.crop_name()
	areas = frappe.get_all("Production Unit", filters={"crop": section, "is_group": 1, "status": ("!=", "Retired")},
						   pluck="name", order_by="name asc", limit_page_length=0) if section else []
	return {
		"blocks": blocks,
		"block_source": source,
		"areas": areas,
		"sizes": [{"count": c, "min_g": lo, "max_g": hi} for c, lo, hi in model["count_sizes"]],
		"min_pct": model["dm_min"],
		"max_pct": model["dm_max"],
		"today": nowdate(),
		"week_number": getdate(nowdate()).isocalendar()[1],
	}


@frappe.whitelist()
@avocado_model.scoped
def count_for_weight(grams, section=None):
	"""{count, warning}: the export count a fruit of `grams` belongs to. When the weight falls in a gap
	between bands, count is None and the warning names the nearest counts."""
	crop = avocado_model.crop_name()
	return {"count": count_sizes.count_for_weight(crop, grams) if crop else None,
			"warning": count_sizes.weight_warning(crop, grams) if crop else None}


def _unit_for(orchard_block, planting_area):
	"""(unit, block row or None): the block's Production Unit, else the planting area's (a group unit)."""
	from upande_production.api.avocadoapi import block_row

	if orchard_block:
		b = block_row(orchard_block)
		if not b:
			frappe.throw(f"There is no block {orchard_block}.")
		return b.get("unit") or orchard_block, b
	section = avocado_model.crop_name()
	unit = frappe.db.get_value("Production Unit", {"name": planting_area, "crop": section}, "name") if section else None
	if not unit:
		frappe.throw(f"{planting_area} is not a block or a group of blocks of {section or 'this crop'}.")
	return unit, None


@frappe.whitelist()
@avocado_model.scoped
def save_readings(readings, orchard_block=None, planting_area=None, week_number=None,
				  test_date=None, notes=None, section=None):
	"""Save one visit: several fruit sizes for one block (or one planting area), in one go: one Dry Matter Test.

	`readings` is [{count_size, moisture}] — sizes left blank are simply not saved,
	because a size that was not tested is not a zero. `week_number` is kept for the
	old form; the test's date says the week.
	"""
	if isinstance(readings, str):
		import json

		readings = json.loads(readings)
	model = avocado_model.load_model()

	orchard_block = (orchard_block or "").strip()
	planting_area = (planting_area or "").strip()
	if not (orchard_block or planting_area):
		frappe.throw("Say which block the fruit came off, or which planting area it "
					 "belongs to. A reading with neither cannot be used.")
	unit, block = _unit_for(orchard_block, planting_area)
	minimum = avocado_model.dm_min_for(model, (block or {}).get("variety"))

	samples, skipped = [], []
	for r in readings:
		size = cint(r.get("count_size"))
		if not size and r.get("weight_g") not in (None, ""):
			# A reading given by fruit weight: find its count, never guess one in a gap.
			found = count_for_weight(r.get("weight_g"))
			if not found["count"]:
				skipped.append({"count_size": None, "weight_g": flt(r.get("weight_g")),
								"why": found["warning"] or "no count size set on the crop"})
				continue
			size = found["count"]
		moisture = r.get("moisture")
		if not size or moisture in (None, ""):
			continue
		dm = _dry_matter(moisture)
		if not dm:
			skipped.append({"count_size": size, "why": "not a reading we can use"})
			continue
		samples.append({"count_size": size, "dry_matter_pct": dm})

	if not samples:
		frappe.throw("Nothing to save — enter the moisture for at least one fruit size.")
	doc = frappe.get_doc({
		"doctype": DOCTYPE, "unit": unit, "test_date": getdate(test_date or nowdate()), "notes": notes,
		"samples": [{"sample_no": i, **smp} for i, smp in enumerate(samples, start=1)],
	}).insert(ignore_permissions=False)
	frappe.db.commit()
	saved = [{"name": doc.name, "count_size": smp.count_size, "dry_matter_pct": flt(smp.dry_matter_pct),
			  "ready": flt(smp.dry_matter_pct) >= minimum} for smp in doc.samples]
	dms = [s["dry_matter_pct"] for s in saved]
	return {
		"saved": saved,
		"skipped": skipped,
		"average_dry_matter": round(sum(dms) / len(dms), 1),
		"ready": sum(1 for s in saved if s["ready"]),
		"of": len(saved),
		"verdict": _verdict(sum(dms) / len(dms), minimum, model["dm_max"]),
	}


def _verdict(dm, minimum, maximum):
	if dm >= maximum:
		return f"{dm:.1f}% — over the {maximum:.0f}% top of the window. Pick now."
	if dm >= minimum:
		return f"{dm:.1f}% — inside the export window. Ready to pick."
	return (f"{dm:.1f}% — below the {minimum:.0f}% export floor. "
			f"Not pickable for export yet.")


@frappe.whitelist()
@avocado_model.scoped
def recent(orchard_block=None, limit=40, section=None):
	"""This block's own visits (Dry Matter Tests), newest first, with what they imply."""
	from upande_production.api.avocadoapi import _section_unit_codes, retired_codes

	model = avocado_model.load_model()
	minimums = _block_minimums(model)
	codes = _section_unit_codes(model.get("crop"), leaves_only=False)
	gone = retired_codes()
	units = [u for u, c in codes.items() if c not in gone and (not orchard_block or c == orchard_block)]
	groups = set(frappe.get_all("Production Unit", filters={"name": ("in", units or [""]), "is_group": 1},
								pluck="name"))
	tests = frappe.get_all(DOCTYPE, filters={"unit": ("in", units or [""])},
						   fields=["name", "unit", "test_date", "stage", "avg_pct"],
						   order_by="test_date desc, creation desc", limit_page_length=cint(limit) or 40)
	samples = {}
	for smp in frappe.get_all("Dry Matter Sample", filters={"parenttype": DOCTYPE,
			"parent": ("in", [t.name for t in tests] or [""])}, fields=["parent", "count_size", "dry_matter_pct"],
			order_by="count_size asc, idx asc", limit_page_length=0):
		samples.setdefault(smp.parent, []).append(smp)
	out = []
	for t in tests:
		where = codes[t.unit]
		sizes = [{"count_size": smp.count_size, "dry_matter_pct": flt(smp.dry_matter_pct),
				  "moisture_pct": round(100 - flt(smp.dry_matter_pct), 1)} for smp in samples.get(t.name, [])]
		avg = round(flt(t.avg_pct), 1)
		out.append({"test_date": str(t.test_date), "where": where,
					"measured_on": "area" if t.unit in groups else "block",
					"week_number": getdate(t.test_date).isocalendar()[1], "stage": t.stage or None, "sizes": sizes,
					"average_dry_matter": avg, "ready": avg >= (minimums.get(where) or model["dm_min"])})
	return {"visits": out, "min_pct": model["dm_min"], "max_pct": model["dm_max"]}


def _block_minimums(model):
	"""{block: export minimum}; empty where this site has no block master."""
	try:
		from upande_production.api.avocadoapi import block_minimums

		return block_minimums(model)
	except Exception:
		return {}
