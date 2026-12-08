"""Splitting one production unit into several, and merging several into one.

Generic: any unit type (block, bed, triad, zone, pivot slice) of any section. A split or merge is a Production
Cycle Change Request with action "Split unit" or "Merge units": the units it starts from and the units it makes are
rows of its `units` table (role Source / Result), and how the running cycles go across is in its `payload`.
A supervisor or assistant manager asks; a manager approves (and the change applies then), sends it back or rejects it.
A manager's own split or merge applies at once and is kept as an approved request, so every new unit can say where
it came from.

Applying a change:
- the new units are made (each gets its own cost centre) and record the request (`origin_change`) and their source
  units (`derived_from`);
- the old units are Retired, never deleted, with `retired_by_change`: their old cycles, harvests and costs stay on
  them and on their cost centres;
- child units (beds of a block, say) move under the new unit they are given, cost centre and all;
- the open cycles go across in one of three ways (`payload.cycles`):
    reopen        closed on the old unit and a copy opened on each new unit, with the same variety, protocol, start
                  and stage actuals (so the same stage); each copy takes the whole of its new unit (the default);
    proportional  as reopen, but each copy takes the cycle's own area and plant count scaled by the new unit's share
                  of the old one (for units shared by several cycles);
    move          the cycle record itself moves to one chosen new unit (`payload.move_to`) and goes on there.
  A merge offers reopen (each copy keeps its own area and plants on the merged unit) and move.
"""

import frappe
from frappe import _
from frappe.utils import cint, cstr, flt, getdate, now_datetime, today

from upande_production.production.logic import units as unit_logic

DT = "Production Cycle Change Request"
ROW_DT = "Production Cycle Change Unit"
UNIT_DT = "Production Unit"
CYCLE_DT = "Production Crop Cycle"
TASK_DT = "Work Plan Task"
SPLIT, MERGE = "Split unit", "Merge units"
ACTIONS = (SPLIT, MERGE)
OPEN = ("Planned", "Active", "Harvesting")
OPEN_TASKS = ("Open", "In Progress")
SPLIT_MODES = ("reopen", "proportional", "move")
MERGE_MODES = ("reopen", "move")
# the new units' area and plants must add up to the old unit's: within half a percent (and a thousandth of a hectare)
TOLERANCE_PCT = 0.5
MIN_AREA_TOL = 0.001
FLAG = "in_unit_change"


def area_tolerance(total) -> float:
	return max(MIN_AREA_TOL, flt(total) * TOLERANCE_PCT / 100)


def plant_tolerance(total) -> int:
	return int(cint(total) * TOLERANCE_PCT / 100)


# -- reading ---------------------------------------------------------------------------------------------


def _unit(name):
	row = frappe.db.get_value(UNIT_DT, name, ["name", "unit_name", "crop", "farm", "unit_type", "is_group",
		"parent_production_unit", "area_ha", "plant_count", "status", "company", "cost_center"], as_dict=True)
	if not row:
		frappe.throw(_("Unit {0} not found.").format(name), frappe.ValidationError)
	if row.status == "Retired":
		frappe.throw(_("{0} is retired and cannot be changed.").format(name), frappe.ValidationError)
	return row


def _children(unit) -> list:
	return frappe.get_all(UNIT_DT, filters={"parent_production_unit": unit, "status": ("!=", "Retired")},
		fields=["name", "area_ha", "plant_count", "unit_type"], order_by="lft asc")


def _cycles(units) -> list:
	return frappe.get_all(CYCLE_DT, filters={"unit": ("in", list(units) or [""]), "status": ("in", OPEN)},
		fields=["name", "title", "unit", "variety", "item", "status", "current_stage", "start_date", "area_ha",
			"plant_count", "previous_cycle", "protocol"], order_by="start_date asc, creation asc")


def pending_on(units, ignore=None):
	"""The open (Pending or Sent Back) split / merge that already names one of `units` as a source, or None."""
	rows = frappe.get_all(ROW_DT, filters={"parenttype": DT, "role": "Source", "unit": ("in", list(units) or [""])},
		pluck="parent")
	for name in dict.fromkeys(rows):
		if name != ignore and frappe.db.get_value(DT, name, "status") in ("Pending", "Sent Back"):
			return name
	return None


def info(unit) -> dict:
	"""What the split and merge dialogs need about a unit: its size, children and open cycles, the units it could
	merge with (same section, farm, type and parent) and any change already waiting on it."""
	u = _unit(unit)
	cands = frappe.get_all(UNIT_DT, filters={"crop": u.crop, "farm": u.farm, "unit_type": u.unit_type,
		"parent_production_unit": u.parent_production_unit or ("is", "not set"), "status": ("!=", "Retired"),
		"name": ("!=", u.name)}, fields=["name", "area_ha", "plant_count", "status", "is_group"], order_by="lft asc")
	return {"unit": u.name, "crop": u.crop, "farm": u.farm, "unit_type": u.unit_type, "parent": u.parent_production_unit,
		"is_group": cint(u.is_group), "area_ha": flt(u.area_ha), "plant_count": cint(u.plant_count), "status": u.status,
		"children": _children(u.name), "cycles": _cycles([u.name]), "candidates": cands,
		"tolerance_pct": TOLERANCE_PCT, "pending": pending_on([u.name])}


# -- checking --------------------------------------------------------------------------------------------


def _date(value):
	if not value:
		frappe.throw(_("Give the date the change takes effect."), frappe.ValidationError)
	d = getdate(value)
	if d > getdate(today()):
		frappe.throw(_("The date is in the future."), frappe.ValidationError)
	return d


def _reason(reason):
	reason = cstr(reason).strip()
	if not reason:
		frappe.throw(_("Give a reason for the change."), frappe.ValidationError)
	return reason


def _name_free(name, taken):
	name = cstr(name).strip()
	if not name:
		frappe.throw(_("Give every new unit a name."), frappe.ValidationError)
	if name.lower() in taken:
		frappe.throw(_("{0} is used twice.").format(name), frappe.ValidationError)
	if frappe.db.exists(UNIT_DT, name) or frappe.db.exists(UNIT_DT, {"unit_name": name}):
		frappe.throw(_("A unit called {0} already exists.").format(name), frappe.ValidationError)
	cc = frappe.get_all("Cost Center", filters={"cost_center_name": name}, pluck="name")
	if cc and frappe.db.exists(UNIT_DT, {"cost_center": ("in", cc)}):
		frappe.throw(_("A cost centre called {0} already belongs to another unit.").format(name), frappe.ValidationError)
	taken.add(name.lower())
	return name


def _no_pending(units, ignore=None):
	other = pending_on(units, ignore)
	if other:
		frappe.throw(_("A split or merge of these units is already waiting ({0}).").format(other), frappe.ValidationError)


def check_split(unit, results, effective_date, cycles="reopen", move_to=None, children=None, ignore=None) -> dict:
	"""Check a split of `unit` into `results` ([{unit_name, area_ha, plant_count}]); raises when it cannot be done.
	Returns the plan: {source, results, date, cycles, move_to, children}."""
	src = _unit(unit)
	d = _date(effective_date)
	_no_pending([src.name], ignore)
	results = [frappe._dict(r) for r in (results or [])]
	if len(results) < 2:
		frappe.throw(_("A split makes at least two units."), frappe.ValidationError)
	if flt(src.area_ha) <= 0:
		frappe.throw(_("Record {0}'s area before splitting it.").format(src.name), frappe.ValidationError)
	taken = set()
	for r in results:
		r.unit_name = _name_free(r.get("unit_name"), taken)
		r.area_ha, r.plant_count = flt(r.get("area_ha")), cint(r.get("plant_count"))
		if r.area_ha <= 0:
			frappe.throw(_("Give {0} an area.").format(r.unit_name), frappe.ValidationError)
		if r.plant_count < 0:
			frappe.throw(_("{0} cannot have fewer than no plants.").format(r.unit_name), frappe.ValidationError)
	area = sum(r.area_ha for r in results)
	if abs(area - flt(src.area_ha)) > area_tolerance(src.area_ha):
		frappe.throw(_("The new units' areas add up to {0} ha, but {1} is {2} ha. A split divides the land; it does not "
			"add or lose any.").format(round(area, 4), src.name, round(flt(src.area_ha), 4)), frappe.ValidationError)
	plants = sum(r.plant_count for r in results)
	if cint(src.plant_count) and abs(plants - cint(src.plant_count)) > plant_tolerance(src.plant_count):
		frappe.throw(_("The new units' plants add up to {0}, but {1} has {2}.").format(plants, src.name,
			cint(src.plant_count)), frappe.ValidationError)
	if cycles not in SPLIT_MODES:
		frappe.throw(_("Choose what happens to the running cycles: {0}.").format(", ".join(SPLIT_MODES)), frappe.ValidationError)
	names = [r.unit_name for r in results]
	if cycles == "move" and move_to not in names:
		frappe.throw(_("Choose the new unit the running cycles move to."), frappe.ValidationError)
	kids = [c.name for c in _children(src.name)]
	children = dict(children or {})
	missing = [k for k in kids if children.get(k) not in names]
	if missing:
		frappe.throw(_("Choose the new unit for {0}.").format(", ".join(missing)), frappe.ValidationError)
	return frappe._dict(source=src, sources=[src], results=results, date=d, cycles=cycles,
		move_to=move_to if cycles == "move" else None, children={k: children[k] for k in kids})


def check_merge(units, unit_name, effective_date, cycles="reopen", ignore=None) -> dict:
	"""Check a merge of `units` into one unit called `unit_name`; raises when it cannot be done. Returns the plan."""
	names = list(dict.fromkeys(u for u in (units or []) if u))
	if len(names) < 2:
		frappe.throw(_("Choose at least two units to merge."), frappe.ValidationError)
	srcs = [_unit(n) for n in names]
	d = _date(effective_date)
	first = srcs[0]
	for key, what in (("crop", _("crop group")), ("farm", _("farm")), ("unit_type", _("unit type")),
			("parent_production_unit", _("parent unit"))):
		if len({cstr(s.get(key)) for s in srcs}) > 1:
			frappe.throw(_("Only units of one {0} can be merged.").format(what), frappe.ValidationError)
	_no_pending(names, ignore)
	if cycles not in MERGE_MODES:
		frappe.throw(_("Choose what happens to the running cycles: {0}.").format(", ".join(MERGE_MODES)), frappe.ValidationError)
	name = _name_free(unit_name, set())
	result = frappe._dict(unit_name=name, area_ha=sum(flt(s.area_ha) for s in srcs),
		plant_count=sum(cint(s.plant_count) for s in srcs))
	kids = [c.name for s in srcs for c in _children(s.name)]
	return frappe._dict(source=first, sources=srcs, results=[result], date=d, cycles=cycles,
		move_to=name if cycles == "move" else None, children={k: name for k in kids})


def check_request(r, ignore=None) -> dict:
	"""The plan of a saved request, checked again against the units as they are now."""
	p = frappe.parse_json(r.payload) or {}
	srcs = [x.unit for x in r.units if x.role == "Source"]
	res = [{"unit_name": x.unit_name, "area_ha": x.area_ha, "plant_count": x.plant_count} for x in r.units if x.role == "Result"]
	if r.action == SPLIT:
		return check_split(srcs[0] if srcs else None, res, r.effective_date, p.get("cycles") or "reopen",
			p.get("move_to"), p.get("children"), ignore=ignore)
	return check_merge(srcs, res[0]["unit_name"] if res else None, r.effective_date, p.get("cycles") or "reopen", ignore=ignore)


# -- the request -----------------------------------------------------------------------------------------


def _fill(doc, action, plan, reason):
	doc.action, doc.reason, doc.effective_date = action, reason, plan.date
	doc.unit, doc.cycle = plan.source.name, None
	doc.set("units", [])
	for s in plan.sources:
		doc.append("units", {"role": "Source", "unit": s.name, "unit_name": s.name, "area_ha": flt(s.area_ha),
			"plant_count": cint(s.plant_count)})
	for r in plan.results:
		doc.append("units", {"role": "Result", "unit_name": r.unit_name, "area_ha": r.area_ha, "plant_count": r.plant_count})
	doc.payload = {"cycles": plan.cycles, "move_to": plan.move_to, "children": plan.children}
	doc.changes = {}


def _save(doc):
	from upande_production.production.logic.cycle_requests import _logic

	doc.flags.ignore_links = True
	with _logic():
		if doc.is_new():
			doc.insert(ignore_permissions=True)
		else:
			doc.save(ignore_permissions=True)


def _request(action, plan, reason) -> dict:
	"""Save the request; a manager's applies at once (and is kept, approved)."""
	from upande_production.production.logic.settings import is_manager

	doc = frappe.new_doc(DT)
	_fill(doc, action, plan, reason)
	doc.status, doc.requested_by = "Pending", frappe.session.user
	_save(doc)
	if is_manager():
		return {"request": doc.name, **apply(doc)}
	return {"request": doc.name, "pending": True}


def split(unit, data) -> dict:
	"""data: results [{unit_name, area_ha, plant_count}], effective_date, cycles, move_to, children {child: new unit},
	reason."""
	data = frappe._dict(data or {})
	reason = _reason(data.reason)
	plan = check_split(unit, data.results, data.effective_date, data.cycles or "reopen", data.move_to, data.children)
	return _request(SPLIT, plan, reason)


def merge(units, data) -> dict:
	"""data: unit_name, effective_date, cycles, reason."""
	data = frappe._dict(data or {})
	reason = _reason(data.reason)
	plan = check_merge(units, data.unit_name, data.effective_date, data.cycles or "reopen")
	return _request(MERGE, plan, reason)


def resubmit(r, data, reason=None) -> None:
	"""A sent-back split or merge, changed (any of the request's fields in `data`) and checked again; the caller saves."""
	data = frappe._dict(data or {})
	p = frappe.parse_json(r.payload) or {}
	srcs = [x.unit for x in r.units if x.role == "Source"]
	res = [{"unit_name": x.unit_name, "area_ha": x.area_ha, "plant_count": x.plant_count} for x in r.units if x.role == "Result"]
	date = data.get("effective_date") or r.effective_date
	mode = data.get("cycles") or p.get("cycles") or "reopen"
	if r.action == SPLIT:
		plan = check_split(srcs[0], data.get("results") or res, date, mode,
			data.get("move_to") if "move_to" in data else p.get("move_to"), data.get("children") or p.get("children"), ignore=r.name)
	else:
		plan = check_merge(data.get("units") or srcs, data.get("unit_name") or res[0]["unit_name"], date, mode, ignore=r.name)
	_fill(r, r.action, plan, _reason(reason) if reason is not None else r.reason)


# -- applying --------------------------------------------------------------------------------------------


def _make_unit(plan, res, request, is_group):
	src = plan.source
	came = (_("Split from {0}").format(src.name) if len(plan.sources) == 1
		else _("Merged from {0}").format(", ".join(s.name for s in plan.sources)))
	doc = frappe.get_doc({"doctype": UNIT_DT, "unit_name": res.unit_name, "crop": src.crop, "farm": src.farm,
		"unit_type": src.unit_type, "parent_production_unit": src.parent_production_unit, "is_group": 1 if is_group else 0,
		"area_ha": res.area_ha, "plant_count": res.plant_count, "company": src.company, "status": "Active",
		"origin_change": request, "derived_from": f"{came} on {plan.date} ({request})"})
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc


def _move_child(child, parent):
	doc = frappe.get_doc(UNIT_DT, child)
	doc.parent_production_unit = parent.name
	doc.flags.ignore_permissions = True
	doc.save()
	if doc.cost_center and parent.cost_center and frappe.db.exists("Cost Center", doc.cost_center):
		cc = frappe.get_doc("Cost Center", doc.cost_center)
		if cc.parent_cost_center != parent.cost_center:
			cc.parent_cost_center = parent.cost_center
			cc.flags.ignore_permissions = True
			cc.save()


def _close(cycle, d, note):
	vals = {"status": "Closed", "current_stage": None, "protocol_flags": "", "flag_count": 0, "closed_on": d,
		"close_reason": "Unit changed", "close_note": note}
	frappe.db.set_value(CYCLE_DT, cycle, vals, update_modified=False)


def _copy(old, unit, area, plants, note):
	"""A copy of the cycle `old` on `unit`: same variety, protocol, start and stage actuals, so the same stage."""
	from upande_production.production.logic.cycle_setup import _keep_area

	src = frappe.get_doc(CYCLE_DT, old)
	new = frappe.copy_doc(src)
	new.update({"unit": unit, "area_ha": area, "plant_count": plants, "proposed_next_cycle": None, "carried_from": src.name,
		"closed_on": None, "close_reason": None, "close_note": None, "due_for_uprooting": 0,
		"notes": "\n".join(x for x in (src.notes, note) if x)})
	new.flags.ignore_permissions = True
	frappe.flags[FLAG] = True
	try:
		new.insert()
	finally:
		frappe.flags[FLAG] = False
	_keep_area(new, area)
	return new.name


def _move(cycle, unit, area=None, plants=None):
	vals = {"unit": unit, "title": f"{unit} · {cycle.item or frappe.db.get_value(CYCLE_DT, cycle.name, 'crop')}"}
	if area is not None:
		vals["area_ha"] = area
	if plants is not None:
		vals["plant_count"] = plants
	frappe.db.set_value(CYCLE_DT, cycle.name, vals, update_modified=False)
	for t in frappe.get_all(TASK_DT, filters={"cycle": cycle.name, "status": ("in", OPEN_TASKS)}, pluck="name"):
		frappe.db.set_value(TASK_DT, t, "unit", unit, update_modified=False)


def _recorded(cycle) -> bool:
	from upande_production.production.doctype.production_crop_cycle.production_crop_cycle import recorded_in

	return bool(recorded_in(cycle))


def _carry(plan, made, request) -> dict:
	"""Take the sources' open cycles across; returns {closed, opened, moved, dropped}."""
	cycles = _cycles([s.name for s in plan.sources])
	by_unit = {s.name: s for s in plan.sources}
	carried = {c.name for c in cycles}
	out = {"closed": [], "opened": [], "moved": [], "dropped": []}
	verb = _("split") if len(plan.sources) == 1 else _("merged")
	for c in cycles:
		# a planned cycle proposed by a running one comes again from its copy (or moves with it)
		if c.status == "Planned" and c.previous_cycle in carried and plan.cycles != "move":
			if _recorded(c.name):
				_close(c.name, plan.date, _("{0} {1} ({2})").format(c.unit, verb, request))
				out["closed"].append(c.name)
			else:
				frappe.db.set_value(CYCLE_DT, c.previous_cycle, "proposed_next_cycle", None, update_modified=False)
				frappe.delete_doc(CYCLE_DT, c.name, ignore_permissions=True, force=True)
				out["dropped"].append(c.name)
			continue
		src = by_unit[c.unit]
		if plan.cycles == "move":
			target = made[plan.move_to]
			if len(plan.sources) == 1:
				_move(c, target.name, min(flt(c.area_ha) or flt(target.area_ha), flt(target.area_ha)),
					min(cint(c.plant_count), cint(target.plant_count)) if cint(target.plant_count) else None)
			else:
				_move(c, target.name)
			out["moved"].append(c.name)
			continue
		note = _("Carried from {0} on {1} ({2})").format(c.name, c.unit, request)
		for res in plan.results:
			target = made[res.unit_name]
			if len(plan.sources) > 1:
				area, plants = flt(c.area_ha), cint(c.plant_count)
			elif plan.cycles == "proportional":
				share = flt(res.area_ha) / flt(src.area_ha)
				pshare = cint(res.plant_count) / cint(src.plant_count) if cint(src.plant_count) else share
				area, plants = round(flt(c.area_ha) * share, 4), int(round(cint(c.plant_count) * pshare))
			else:
				area, plants = flt(res.area_ha), cint(res.plant_count)
			out["opened"].append(_copy(c.name, target.name, area, plants, note))
		_close(c.name, plan.date, _("{0} {1} into {2} ({3})").format(c.unit, verb,
			", ".join(r.unit_name for r in plan.results), request))
		out["closed"].append(c.name)
	return out


def _reject_open(cycles, request, note):
	names = frappe.get_all(DT, filters={"cycle": ("in", cycles or [""]), "status": ("in", ("Pending", "Sent Back")),
		"name": ("!=", request)}, pluck="name")
	for n in names:
		frappe.db.set_value(DT, n, {"status": "Rejected", "review_note": note, "reviewed_by": frappe.session.user,
			"reviewed_at": now_datetime()})
	return len(names)


def apply(r) -> dict:
	"""Carry out the split or merge of request `r` (checked again first) and mark it Approved. One transaction."""
	plan = check_request(r, ignore=r.name)
	made = {}
	for res in plan.results:
		gets_children = any(v == res.unit_name for v in plan.children.values())
		made[res.unit_name] = _make_unit(plan, res, r.name, gets_children)
	for child, target in plan.children.items():
		_move_child(child, made[target])
	moved = _carry(plan, made, r.name)
	src_cycles = frappe.get_all(CYCLE_DT, filters={"unit": ("in", [s.name for s in plan.sources])}, pluck="name")
	rejected = _reject_open(src_cycles, r.name,
		_("Unit split") if r.action == SPLIT else _("Units merged"))
	for s in plan.sources:
		frappe.db.set_value(UNIT_DT, s.name, "retired_by_change", r.name, update_modified=False)
		unit_logic.retire(s.name)
	for row in r.units:
		if row.role == "Result" and row.unit_name in made:
			row.unit = made[row.unit_name].name
	r.status, r.reviewed_by, r.reviewed_at = "Approved", frappe.session.user, now_datetime()
	_save(r)
	return {"units": [made[x.unit_name].name for x in plan.results], "retired": [s.name for s in plan.sources],
		"cycles_closed": len(moved["closed"]), "cycles_opened": moved["opened"], "cycles_moved": moved["moved"],
		"requests_rejected": rejected}
