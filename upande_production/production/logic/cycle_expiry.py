"""Cycle expiry: when a running cycle should have ended, and whether it is past that today.

The expected end comes from the first source that has data, in this order:

    cutback          the protocol's Cutback key row (key_events), on this cycle's own dates
    harvest_end      the cycle's expected_harvest_end
    weeks_in_ground  the variety's weeks in ground from planting (or the start): uprooting due
    harvest_window   the variety's weeks to first harvest + harvest window weeks from the start
    lifespan         the variety's lifespan in years from the start of the first cycle on the block (previous_cycle
                     chain): end of life

Each row: {cycle, unit, variety, protocol, status, expected_end, source, overdue_days, level, missing,
due_for_uprooting}. level is "overdue" past the expected end, "due_soon" within DUE_SOON_DAYS of it, else "ok";
missing is true (and expected_end/source None) when no source has data, so the page can ask for a length.
"""

import frappe
from frappe.utils import add_days, cint, date_diff, flt, getdate, today

from upande_production.production.logic import key_events

CYCLE_DT = "Production Crop Cycle"
VARIETY_DT = "Production Variety"
RUNNING = ("Planned", "Active", "Harvesting")
DUE_SOON_DAYS = 14


def _root_start(c):
	"""Start of the first cycle in this cycle's previous_cycle chain (itself when it has none)."""
	seen, d = {c.get("name")}, c
	while d.get("previous_cycle") and d.get("previous_cycle") not in seen:
		seen.add(d.get("previous_cycle"))
		prev = frappe.db.get_value(CYCLE_DT, d.get("previous_cycle"), ["start_date", "previous_cycle"], as_dict=True)
		if not prev:
			break
		d = prev
	return getdate(d.get("start_date")) if d.get("start_date") else None


def _cutback(c, events):
	cut = next((e for e in events or [] if e["kind"] == "cutback" and not e.get("projected") and e.get("cycle") == c.name), None)
	return getdate(cut["date"]) if cut else None


def expected_end(c, v, events=None):
	"""(date, source) of when cycle `c` should end, from the first source with data; (None, None) without any.
	`v` is the variety row (or None); `events` the cycle's key events (fetched when not given)."""
	start = getdate(c.start_date) if c.get("start_date") else None
	if c.get("protocol"):
		if events is None:
			events = key_events.key_events(c)
		d = _cutback(c, events)
		if d:
			return d, "cutback"
	if c.get("expected_harvest_end"):
		return getdate(c.expected_harvest_end), "harvest_end"
	v = v or frappe._dict()
	planted = getdate(c.planting_date) if c.get("planting_date") else start
	if cint(v.get("weeks_in_ground")) and planted:
		return add_days(planted, 7 * cint(v.weeks_in_ground)), "weeks_in_ground"
	if cint(v.get("harvest_window_weeks")) and cint(v.get("weeks_to_first_harvest")) and start:
		return add_days(start, 7 * (cint(v.weeks_to_first_harvest) + cint(v.harvest_window_weeks))), "harvest_window"
	if flt(v.get("lifespan_years")):
		root = _root_start(c)
		if root:
			return add_days(root, int(flt(v.lifespan_years) * 365)), "lifespan"
	return None, None


def _row(c, v, events, on):
	end, source = expected_end(c, v, events)
	days = date_diff(on, end) if end else 0
	level = "ok"
	if end and days > 0:
		level = "overdue"
	elif end and -days <= DUE_SOON_DAYS:
		level = "due_soon"
	return {"cycle": c.name, "unit": c.unit, "variety": c.get("variety"), "protocol": c.get("protocol"), "status": c.status,
		"expected_end": str(end) if end else None, "source": source, "overdue_days": max(days, 0), "level": level,
		"missing": end is None, "due_for_uprooting": bool(cint(c.get("due_for_uprooting")))}


def crop_expiry(crop, farm=None, on=None) -> list:
	"""Every running cycle of a section (optionally one farm) with its expected end, most overdue first."""
	from upande_production.production.logic.units import unit_filter

	on = getdate(on or today())
	fields = list(dict.fromkeys(key_events.FIELDS + ["planting_date", "previous_cycle"]))
	rows = frappe.get_all(CYCLE_DT, filters=unit_filter({"crop": crop, "status": ("in", list(RUNNING))}), fields=fields)
	if farm:
		units = set(frappe.get_all("Production Unit", filters={"farm": farm}, pluck="name"))
		rows = [r for r in rows if r.unit in units]
	if not rows:
		return []
	varieties = {v.name: v for v in frappe.get_all(VARIETY_DT, filters={"name": ("in", list({r.variety for r in rows if r.variety}) or [""])},
		fields=["name", "weeks_in_ground", "harvest_window_weeks", "weeks_to_first_harvest", "lifespan_years"])}
	events = key_events.events_for_cycles([r for r in rows if r.get("protocol")])
	out = [_row(r, varieties.get(r.variety), events.get(r.name, []), on) for r in rows]
	out.sort(key=lambda x: (-x["overdue_days"], x["expected_end"] or "9999", x["unit"] or ""))
	return out


def cycle_expiry(cycle, on=None) -> dict:
	"""One cycle's row (any status), for a dialog or a test."""
	fields = list(dict.fromkeys(key_events.FIELDS + ["planting_date", "previous_cycle"]))
	c = frappe.db.get_value(CYCLE_DT, cycle, fields, as_dict=True)
	if not c:
		frappe.throw(frappe._("Cycle {0} not found").format(cycle), frappe.DoesNotExistError)
	v = frappe.db.get_value(VARIETY_DT, c.variety, ["weeks_in_ground", "harvest_window_weeks", "weeks_to_first_harvest",
		"lifespan_years"], as_dict=True) if c.variety else None
	return _row(c, v, None, getdate(on or today()))
