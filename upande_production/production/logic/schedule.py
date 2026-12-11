"""Scheduling engine: what a protocol plans for a cycle between two dates.

Week N of a cycle covers days [(N-1)*7, N*7) from the cycle start. Key activities fall in one week;
cultural Interval activities repeat every `interval_weeks` after their establishment period and are
left out when they would fall inside the pre-harvest interval (PHI, days before the next harvest).
`occurrences` counts those due weeks. In each due week the activity is done `times_per_week` times (1..7):
it stays one plan item, with the quantity multiplied and a "x3 this week" note, so one task / one set of
casual-labour records covers the week.
As needed and capital rows are never scheduled. Pure over plain objects (dicts or documents).

Key weeks of 0 or less are pre-planting weeks (week 0 = the 7 days before planting, -1 the week before).
Later cycles (cycle_no > 1, started at a cutback) can keep their own timing, counted from the cutback:
- a key row's `later_cycle_week` (0 / empty = its `week`). A later cycle has no planting, so it skips a
  pre-planting row unless the row gives a later-cycle week;
- a cultural row's `later_cycle_establishment_weeks` / `later_cycle_occurrences`, each used when set
  (0 / empty = the first-cycle value). Ticking `later_cycle_timing` makes their zeros count too: from the
  cutback week, and until the cycle ends. Rows without these fields plan as before.
"""

from frappe.utils import add_days, cint, getdate


def _g(obj, key, default=None):
	v = obj.get(key) if hasattr(obj, "get") else getattr(obj, key, default)
	return default if v is None else v


def cycle_start(cycle_doc):
	return getdate(_g(cycle_doc, "start_date"))


def week_start(start, week):
	return getdate(add_days(getdate(start), (cint(week) - 1) * 7))


def next_pick(on, harvest_start, picks=(), harvest_interval_weeks=None):
	"""The first expected pick on or after `on`; None without a harvest start, or once a single (Once) harvest
	has been picked. While no pick is recorded on/after the harvest start the pick is imminent (`on`), so a
	late harvest keeps the pre-harvest interval in force."""
	if not harvest_start:
		return None
	on, hs = getdate(on), getdate(harvest_start)
	if on <= hs:
		return hs
	if not any(getdate(p) >= hs for p in picks or []):
		return on
	step = cint(harvest_interval_weeks) * 7
	past = [getdate(p) for p in picks or [] if getdate(p) <= on]
	last = max(past) if past else hs
	if last == on:
		return on
	if step < 1:
		return None
	days = (on - last).days
	k = -(-days // step)  # ceil
	return getdate(add_days(last, k * step))


def times_per_week(row) -> int:
	"""Times a cultural activity is done in each week it falls due: 1 (the default) to 7."""
	return min(max(cint(_g(row, "times_per_week")), 1), 7)


def key_week(row, cycle_no=1):
	"""The week a key row falls in for a cycle, or None when that cycle skips it ("First cycle only" rows,
	and pre-planting rows without a later-cycle week, in later cycles)."""
	week = cint(_g(row, "week"))
	if cint(cycle_no) <= 1:
		return week
	if _g(row, "repeats") == "First cycle only":
		return None
	later = cint(_g(row, "later_cycle_week"))
	if later:
		return later
	return week if week >= 1 else None


def cultural_timing(row, cycle_no=1) -> tuple[int, int]:
	"""(establishment period weeks, occurrences; 0 = until the cycle ends) of a cultural row in a cycle."""
	est, occ = cint(_g(row, "establishment_period_weeks")), cint(_g(row, "occurrences"))
	if cint(cycle_no) <= 1:
		return est, occ
	exact = cint(_g(row, "later_cycle_timing"))
	later_est, later_occ = cint(_g(row, "later_cycle_establishment_weeks")), cint(_g(row, "later_cycle_occurrences"))
	return (later_est if exact or later_est else est), (later_occ if exact or later_occ else occ)


def due_items(cycle_doc, protocol_doc, frm, to, harvest_start=None, picks=(), harvest_interval_weeks=None,
		backfill=False):
	"""Every planned occurrence in [frm, to], sorted by date. `backfill` (a past week generated on purpose)
	also plans what falls before the cycle's schedule_from."""
	frm, to = getdate(frm), getdate(to)
	if _g(cycle_doc, "schedule_from") and not backfill:  # an existing cycle: nothing before it is planned (no overdue backlog)
		frm = max(frm, getdate(_g(cycle_doc, "schedule_from")))
	start = cycle_start(cycle_doc)
	cycle = _g(cycle_doc, "name")
	cycle_no = cint(_g(cycle_doc, "cycle_no", 1)) or 1
	out = []
	for row in protocol_doc.get("key_activities") or []:
		week = key_week(row, cycle_no)
		if week is None:
			continue
		due = week_start(start, week)
		if frm <= due <= to:
			out.append({"ref": f"{cycle}:{_g(row, 'name')}:k", "kind": "key", "operation": _g(row, "operation"),
				"due_date": due, "planned_qty": _g(row, "planned_qty", None), "note": _g(row, "description", None),
				"row": _g(row, "name")})
	for row in protocol_doc.get("cultural_activities") or []:
		interval = cint(_g(row, "interval_weeks"))
		if _g(row, "schedule") != "Interval" or interval < 1:
			continue
		establishment, occurrences = cultural_timing(row, cycle_no)
		first = week_start(start, establishment + 1)
		phi = cint(_g(row, "pre_harvest_interval_days"))
		times = times_per_week(row)
		qty = _g(row, "planned_qty", None)
		note = _g(row, "description", None)
		if times > 1:
			qty = qty * times if qty is not None else None
			tag = f"\u00d7{times} this week"
			note = f"{tag}. {note}" if note else tag
		k = 0
		while True:
			if occurrences and k >= occurrences:
				break
			due = getdate(add_days(first, k * interval * 7))
			if due > to:
				break
			if due >= frm:
				inside = False
				if phi > 0:
					nh = next_pick(due, harvest_start, picks, harvest_interval_weeks)
					inside = nh is not None and 0 <= (nh - due).days < phi
				if not inside:
					out.append({"ref": f"{cycle}:{_g(row, 'name')}:{k}", "kind": "cultural",
						"operation": _g(row, "operation"), "due_date": due, "planned_qty": qty,
						"note": note, "row": _g(row, "name"), "times_per_week": times})
			k += 1
	out.sort(key=lambda r: (r["due_date"], r["ref"]))
	return out


def rows_for_check(protocol_doc, operation):
	"""Cultural rows of an operation (for the buffer rules)."""
	return [r for r in protocol_doc.get("cultural_activities") or [] if _g(r, "operation") == operation]


def harvest_context(cycle) -> dict:
	"""{"harvest_start", "picks", "harvest_interval_weeks"} of a cycle from the database: the expected harvest
	start (stages.harvest_start), the distinct dates of its Production Harvests and its variety's interval."""
	import frappe

	from upande_production.production.logic import stages

	name = cycle if isinstance(cycle, str) else cycle.get("name")
	try:
		hs = stages.harvest_start(name)
	except Exception:
		hs = None
	picks = sorted({getdate(d) for d in frappe.get_all("Production Harvest", filters={"cycle": name},
		pluck="harvest_date") if d})
	variety = frappe.db.get_value("Production Crop Cycle", name, "variety")
	interval = None
	if variety:
		interval, pattern = frappe.db.get_value("Production Variety", variety, ["harvest_interval_weeks", "harvest_pattern"])
		interval = cint(interval) or None
		if pattern == "Continuous":  # one cycle until removal: it is picked every week
			interval = 1
	return {"harvest_start": hs, "picks": picks, "harvest_interval_weeks": interval}


def schedule_from(cycle_doc):
	"""The cycle's schedule_from (from the object, else the database), or None."""
	import frappe

	name = _g(cycle_doc, "name")
	return _g(cycle_doc, "schedule_from") or (frappe.db.get_value("Production Crop Cycle", name, "schedule_from") if name else None)


def due_for_cycle(cycle_doc, protocol_doc, frm, to, backfill=False) -> list:
	"""due_items with the cycle's harvest context filled in from the database. A cycle with `schedule_from`
	(an existing cycle already in production) plans nothing before that date, unless `backfill` (a past week
	the user generates on purpose; its tasks are flagged past_planned and read only)."""
	sf = schedule_from(cycle_doc)
	if sf and not backfill:
		frm = max(getdate(frm), getdate(sf))
	return due_items(cycle_doc, protocol_doc, frm, to, backfill=backfill, **harvest_context(cycle_doc))


def _week_key(d):
	return tuple(getdate(d).isocalendar()[:2])


def legacy_tasks(tasks, cycle, protocol_doc) -> dict:
	"""Plan tasks of a cycle whose protocol_ref points at a row the protocol no longer has (refs written
	before the steps became key / cultural rows): {(operation, iso year, iso week): task}. Matching an item
	by cycle + operation + ISO week keeps such tasks from being planned twice or reported as never planned."""
	rows = {_g(r, "name") for t in ("key_activities", "cultural_activities") for r in protocol_doc.get(t) or []}
	out = {}
	for t in tasks:
		ref, due = _g(t, "protocol_ref"), _g(t, "due_date")
		if _g(t, "cycle") != cycle or not ref or not due:
			continue
		parts = ref.rsplit(":", 2)
		if len(parts) == 3 and parts[1] in rows:
			continue
		out.setdefault((_g(t, "operation"), *_week_key(due)), t)
	return out


def legacy_match(legacy, operation, due):
	return legacy.get((operation, *_week_key(due)))


def is_key_ref(ref) -> bool:
	"""True for a plan task generated from a protocol key activity: its protocol_ref is `{cycle}:{row}:k`
	(cultural rows end with their occurrence index)."""
	return bool(ref) and str(ref).endswith(":k")


def mark_key(rows) -> None:
	"""Set `is_key` on plan task rows (dicts with protocol_ref) for the desk and phone payloads."""
	for r in rows:
		r["is_key"] = is_key_ref(r.get("protocol_ref"))
