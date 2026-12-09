"""A unit's season total: the recorded picks against a total someone typed.

Recorded picks (Production Harvest rows without harvest_to) are the truth: when a season has picks on a unit, the
numbers use them. A total typed for the season is kept and shown beside them, never added to them:

    Production Harvest with harvest_to   a period total (a season typed as one row; the old yield history)
    Production Crop Cycle                last_season_yield_kg, typed when an existing cycle was set up (its season is
                                         the year of the cycle's last_harvest_date; none: no season to compare)
    the old avocado yield history        the rows the retire patch did not copy because their season had picks
                                         (patches/retire_avocado_doctypes.typed_history_left)

A typed total is used only for a season with no picks on the unit (the fallback). Where both exist, the difference is
reported (kg and %), flagged past a small tolerance.

The arithmetic is pure (rows in, rows out); `unit_rows` / `crop_rows` fetch and hand over.
"""

import frappe
from frappe.utils import cint, flt, getdate

TOLERANCE_PCT = 2.0
PART_LABEL = {"Year": "whole year", "Early": "early crop", "Late": "late crop"}
SOURCE_PERIOD_TOTAL = "Period total"
SOURCE_CYCLE = "Cycle setup"
SOURCE_OLD_HISTORY = "Old yield history"


def season_part(flowering_season) -> str:
	from upande_production.api.avocadoapi import season_part as part

	return part(flowering_season)


def picking_rule(picks_kg, typed_kg) -> tuple[float, str | None]:
	"""(kilograms the numbers use, basis): the picks when there are any, else the typed total, else nothing. Pure."""
	if flt(picks_kg) > 0:
		return flt(picks_kg), "picks"
	if flt(typed_kg) > 0:
		return flt(typed_kg), "typed"
	return 0.0, None


def season_label(year, part) -> str:
	if not cint(year):
		return "Season not dated"
	return f"{cint(year)} {PART_LABEL.get(part, part)}"


def typed_from_harvests(rows) -> list[dict]:
	"""Typed entries of the period totals (Production Harvest rows with harvest_to). Pure."""
	out = []
	for r in rows:
		if not (r.get("harvest_to") and r.get("unit") and r.get("harvest_date") and flt(r.get("qty")) > 0):
			continue
		out.append({"unit": r["unit"], "year": getdate(r["harvest_date"]).year,
			"part": season_part(r.get("flowering_season")), "kg": flt(r["qty"]), "source": SOURCE_PERIOD_TOTAL,
			"record": r.get("name")})
	return out


def typed_from_cycles(cycles) -> list[dict]:
	"""Typed entries of the cycles' last_season_yield_kg: the season of the cycle's last harvest date, the whole year
	(a unit's cycles share its picks: two varieties on a block add up). No last harvest date: not dated. Pure."""
	out = []
	for c in cycles:
		if not (c.get("unit") and flt(c.get("last_season_yield_kg")) > 0):
			continue
		year = getdate(c["last_harvest_date"]).year if c.get("last_harvest_date") else 0
		out.append({"unit": c["unit"], "year": year, "part": "Year", "kg": flt(c["last_season_yield_kg"]),
			"source": SOURCE_CYCLE, "record": c.get("name")})
	return out


def _covers(typed_part, pick_part) -> bool:
	"""A typed whole year takes every pick of the year; a typed crop takes its own picks and the unlabelled ones."""
	return typed_part == "Year" or pick_part in (typed_part, "Year")


def discrepancies(picks, typed, tolerance_pct=TOLERANCE_PCT, plausible_rate=None) -> list[dict]:
	"""One row per unit and typed season: typed total, recorded picks, the kilograms the numbers use, difference.

	`picks` [{unit, harvest_date, qty, flowering_season, pickers, harvest_batch}] (rows with harvest_to are left out:
	they are typed). `typed` entries {unit, year, part, kg, source, record}; entries of one unit and season add up.
	`diff_kg` / `diff_pct` are picks minus typed (None with no picks); `flagged` when they differ by more than
	`tolerance_pct` % of the typed total. With `plausible_rate`, `mis_keyed_kg` is the picks' kilograms keyed as
	several days in one row (still counted: they are recorded picks). Flagged rows first. Pure."""
	from upande_production.api.avocadoapi import mis_keyed

	by_key = {}
	for t in typed:
		if flt(t.get("kg")) <= 0 or not t.get("unit"):
			continue
		key = (t["unit"], cint(t.get("year")), t.get("part") or "Year")
		e = by_key.setdefault(key, {"kg": 0.0, "sources": []})
		e["kg"] += flt(t["kg"])
		e["sources"].append({"source": t.get("source"), "record": t.get("record"), "kg": round(flt(t["kg"]), 1)})

	picked = {}
	for p in picks:
		if p.get("harvest_to") or not (p.get("unit") and p.get("harvest_date")) or flt(p.get("qty")) <= 0:
			continue
		picked.setdefault((p["unit"], getdate(p["harvest_date"]).year), []).append(p)

	rows = []
	tol = flt(tolerance_pct)
	for (unit, year, part), e in by_key.items():
		mine = [p for p in picked.get((unit, year), []) if _covers(part, season_part(p.get("flowering_season")))] if year else []
		picks_kg = sum(flt(p["qty"]) for p in mine)
		used, basis = picking_rule(picks_kg, e["kg"])
		diff = pct = None
		if picks_kg > 0:
			diff = picks_kg - e["kg"]
			pct = diff / e["kg"] * 100 if e["kg"] else None
		rows.append({
			"unit": unit, "year": year or None, "season_part": part, "season": season_label(year, part),
			"typed_kg": round(e["kg"], 1), "typed_sources": e["sources"],
			"picks_kg": round(picks_kg, 1), "picks": len(mine),
			"mis_keyed_kg": round(sum(flt(p["qty"]) for p in mine if mis_keyed(p, plausible_rate)), 1),
			"used_kg": round(used, 1), "used_basis": basis,
			"diff_kg": None if diff is None else round(diff, 1), "diff_pct": None if pct is None else round(pct, 1),
			"flagged": pct is not None and abs(pct) > tol,
		})
	rows.sort(key=lambda r: (not r["flagged"], r["unit"], -(r["year"] or 0), r["season_part"]))
	return rows


# -- site --------------------------------------------------------------------------------------------------------------

HARVEST_FIELDS = ["name", "unit", "harvest_date", "harvest_to", "qty", "uom", "flowering_season", "pickers",
	"harvest_batch"]


def _kg(rows):
	return [r for r in rows if str(r.get("uom") or "Kg").lower() in ("kg", "kgs")]


def rows_for_units(units, tolerance_pct=TOLERANCE_PCT) -> list[dict]:
	"""discrepancies() for these Production Units, with each unit's name and crop."""
	units = [u for u in (units or []) if u]
	if not units:
		return []
	harvests = _kg(frappe.get_all("Production Harvest", filters={"unit": ("in", units)}, fields=HARVEST_FIELDS,
		limit_page_length=0))
	cycles = frappe.get_all("Production Crop Cycle", filters={"unit": ("in", units), "last_season_yield_kg": (">", 0)},
		fields=["name", "unit", "last_season_yield_kg", "last_harvest_date"], limit_page_length=0)
	from upande_production.patches.retire_avocado_doctypes import typed_history_left

	wanted = set(units)
	typed = typed_from_harvests(harvests) + typed_from_cycles(cycles) + [
		t for t in typed_history_left() if t["unit"] in wanted]
	picks = [h for h in harvests if not h.get("harvest_to")]
	rate = _plausible_rate()
	rows = discrepancies(picks, typed, tolerance_pct, rate)
	info = {u.name: u for u in frappe.get_all("Production Unit", filters={"name": ("in", units)},
		fields=["name", "unit_name", "crop", "farm", "status"], limit_page_length=0)}
	for r in rows:
		u = info.get(r["unit"]) or {}
		r.update({"unit_name": u.get("unit_name") or r["unit"], "crop": u.get("crop"), "farm": u.get("farm"),
			"status": u.get("status")})
	return rows


def _plausible_rate():
	try:
		from upande_production.api import avocado_model

		return avocado_model.load_model().get("plausible_rate")
	except Exception:
		frappe.local.message_log = []
		return None


def summary(rows, tolerance_pct=TOLERANCE_PCT) -> dict:
	"""The payload: rows, how many are flagged, the tolerance. Pure."""
	return {"tolerance_pct": flt(tolerance_pct), "rows": rows, "flagged": sum(1 for r in rows if r["flagged"]),
		"typed_only": sum(1 for r in rows if r["used_basis"] == "typed")}
