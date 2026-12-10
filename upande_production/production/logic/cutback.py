"""Cutback: the key activity that ends a repeat-harvest cycle and starts the next one.

Summer flowers (Astrantia, Eryngium, Hypericum) are harvested, cut back, and grow a new flush from the same plants;
each flush is a cycle (cycle_no 1, 2 ...). A Field Operation with role Cutback in a protocol's key activities marks
the end of the cycle in its week (in later cycles its later-cycle week when set).

When a cycle advances by itself:
* a Work Plan Task becomes Done (desk, Plan page, phone app: every path saves its Production Work Plan, whose
  on_update calls `on_plan_update`), its operation has role Cutback, and the task names a cycle;
* that cycle is Active or Harvesting, and its variety's harvest pattern is Interval.
Then, as of the day the cutback was done (the latest labour work date recorded on the task, else the day it was
marked done): the cycle closes (Closed, actual harvest end = that day; no close_reason / closed_on, which mean a
cleared block) and the next cycle starts Active that day, cycle_no + 1, same unit and variety, on the cycle's
protocol (its Active version), so the next "Generate from protocols" plans it. A Planned next cycle already proposed
is activated and moved to that day instead of making a second; a next cycle already running means the cutback was
handled before (idempotent: doing it twice, or reopening and redoing the task, changes nothing). The block's
lifespan reached marks the cycle due for uprooting instead, and nothing follows.

Continuous varieties (roses) are one cycle until removal: a cutback or pruning task there never ends the cycle.
Once varieties neither. A manager can do the same by hand (`cut_back(..., manual=True)`) for a block whose protocol
has no cutback row.

Production Crop Cycle and Production Work Plan are production's own doctypes, not shared with the old apps, so this
runs the same while production coexists with upande_agriculture / upande_summer_flowers.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, today

from upande_production.production.logic import schedule

CYCLE_DT = "Production Crop Cycle"
TASK_DT = "Work Plan Task"
ROLE = "Cutback"
RUNNING = ("Active", "Harvesting")
FLAG = "cycle_cutback"  # set while this module writes cycles (cycle_requests.GUARD_FLAGS lets it through)


# -- protocol ---------------------------------------------------------------------------------------------


def cutback_operations() -> set:
	return set(frappe.get_all("Field Operation", filters={"role": ROLE}, pluck="name"))


def cutback_rows(protocol_doc, ops=None) -> list:
	ops = cutback_operations() if ops is None else ops
	return [r for r in protocol_doc.get("key_activities") or [] if schedule._g(r, "operation") in ops]


def cutback_week(protocol_doc, cycle_no=1, ops=None):
	"""The week the protocol cuts a cycle back in, or None without a cutback row."""
	rows = cutback_rows(protocol_doc, ops)
	return schedule.key_week(rows[0], cycle_no) if rows else None


def harvest_pattern(variety) -> str:
	return (frappe.db.get_value("Production Variety", variety, "harvest_pattern") if variety else None) or "Once"


def protocol_warnings(proto) -> list:
	"""Rule-check rows (the shape of rules.rule_check) for a protocol's cutback: more than one, not every cycle,
	on a cultural row, every-cycle key rows after it (they would never be planned: the cycle has ended), or a variety
	whose cycles a cutback does not end."""
	ops = cutback_operations()
	if not ops:
		return []
	names = dict(frappe.get_all("Field Operation", filters={"name": ("in", list(ops) + [
		r.operation for r in proto.get("key_activities") or []] or [""])}, fields=["name", "operation_name"], as_list=True))
	label = lambda op: names.get(op) or op  # noqa: E731
	out = []

	def warn(op, week, message):
		out.append({"operation": op, "operation_name": label(op), "repeat": 1, "day": (cint(week) - 1) * 7, "stage": None,
			"rule_status": "Warn", "breaches": [{"rule": "protocol:cutback", "rule_type": "Cutback", "enforcement": "Warn",
				"message": message}]})

	cuts = cutback_rows(proto, ops)
	for r in proto.get("cultural_activities") or []:
		if r.operation in ops:
			warn(r.operation, 1, _("{0} is a cutback: put it in the key activities, in the week it ends the cycle.")
				.format(label(r.operation)))
	if not cuts:
		return out
	cut = cuts[0]
	if len(cuts) > 1:
		warn(cut.operation, cut.week, _("The protocol has {0} cutback rows; the first (week {1}) ends the cycle.")
			.format(len(cuts), cut.week))
	if (cut.get("repeats") or "Every cycle") != "Every cycle":
		warn(cut.operation, cut.week, _("The cutback ends every cycle, so it should repeat Every cycle."))
	variety = proto.get("variety")
	if variety and harvest_pattern(variety) != "Interval":
		warn(cut.operation, cut.week, _("{0} is harvested {1}: a cutback does not end its cycle or start a next one.")
			.format(variety, harvest_pattern(variety).lower()))
	for cycle_no, when in ((1, _("in the first cycle")), (2, _("in later cycles"))):
		end = schedule.key_week(cut, cycle_no)
		if end is None:
			continue
		for r in proto.get("key_activities") or []:
			if r is cut or r.operation in ops or (r.get("repeats") or "Every cycle") != "Every cycle":
				continue
			w = schedule.key_week(r, cycle_no)
			if w is not None and w > end:
				warn(r.operation, w, _("{0} is in week {1} {2}, after the cutback in week {3}: the cycle has ended by "
					"then, so it is never planned.").format(label(r.operation), w, when, end))
	return out


# -- cutting back ------------------------------------------------------------------------------------------


def _successor(doc):
	"""The cycle that follows `doc` (its proposed next cycle, else one naming it as previous), or None."""
	name = doc.get("proposed_next_cycle")
	if not (name and frappe.db.exists(CYCLE_DT, name)):
		name = frappe.db.get_value(CYCLE_DT, {"previous_cycle": doc.name}, "name", order_by="creation asc")
	return frappe.db.get_value(CYCLE_DT, name, ["name", "status", "start_date"], as_dict=True) if name else None


def _protocol_for_next(doc):
	"""The cycle's protocol when still Active, else the Active version of its family, else the variety's."""
	from upande_production.production.logic import stages

	if doc.get("protocol"):
		row = frappe.db.get_value("Production Protocol", doc.protocol, ["version_status", "protocol_family"], as_dict=True)
		if row and row.version_status == "Active":
			return doc.protocol
		if row and row.protocol_family:
			active = frappe.db.get_value("Production Protocol", {"protocol_family": row.protocol_family,
				"version_status": "Active"}, "name", order_by="version desc")
			if active:
				return active
	return stages.variety_protocol(doc.variety) if doc.get("variety") else None


def lifespan_reached(doc, on) -> bool:
	from upande_production.production.logic import cycle_chain

	years = flt(frappe.db.get_value("Production Variety", doc.variety, "lifespan_years")) if doc.get("variety") else 0
	first = cycle_chain.planted_on(doc)
	return bool(years and first and add_days(first, int(years * 365)) <= getdate(on))


def _restart_expected(doc):
	"""Expected flowering and harvest of a next cycle moved to a new start (a hand-set value would be stale)."""
	from upande_production.production.logic import cycle_chain, stages

	v = cycle_chain._variety(doc)
	doc.expected_harvest_start = doc.expected_harvest_end = None
	if not v or not cint(v.is_flowering):
		return
	ef = cycle_chain.expected_flowering(doc, v)
	if not ef and cint(v.weeks_to_reflower_after_harvest):
		ef = add_days(doc.start_date, cint(v.weeks_to_reflower_after_harvest) * 7)
	if not ef:
		return
	doc.expected_flowering_date = ef
	weeks = cycle_chain._weeks_f2h(doc, v)
	if weeks:
		doc.expected_harvest_start = add_days(getdate(ef), weeks * 7)
		doc.expected_harvest_end = stages.expected_harvest_end(v, doc.expected_harvest_start, doc.start_date)


def cut_back(cycle, on_date=None, source=None, manual=False) -> dict:
	"""Close a running Interval cycle as cut back on `on_date` and start its next cycle that day (see the module
	doc). Returns {cycle, advanced, next, created, activated, due_for_uprooting, reason}. `manual` refuses what the
	automatic path quietly skips."""
	frappe.db.get_value(CYCLE_DT, cycle, "name", for_update=True)  # one cutback at a time per cycle
	doc = frappe.get_doc(CYCLE_DT, cycle)
	on = getdate(on_date or today())
	out = {"cycle": doc.name, "advanced": False, "next": None, "created": False, "activated": False,
		"due_for_uprooting": False, "reason": None, "on_date": str(on)}

	def skip(reason, message):
		if manual:
			frappe.throw(message, frappe.ValidationError)
		out["reason"] = reason
		return out

	pattern = harvest_pattern(doc.variety)
	if pattern != "Interval":
		return skip("pattern", _("{0} is harvested {1}: only a repeat-harvest (Interval) cycle is cut back into a next "
			"cycle.").format(doc.variety or doc.name, pattern.lower()))
	if doc.status not in RUNNING:
		nxt = _successor(doc)
		out["next"] = nxt.name if nxt else None
		return skip("not running", _("{0} is {1}; only an Active or Harvesting cycle can be cut back.")
			.format(doc.name, doc.status))
	if doc.start_date and on < getdate(doc.start_date):
		return skip("date", _("The cutback date {0} is before the cycle started ({1}).").format(on, doc.start_date))
	if on > getdate(today()):
		return skip("date", _("The cutback date is in the future."))

	flags_before = frappe.flags.get(FLAG)
	frappe.flags[FLAG] = True
	try:
		doc.flags.cutback = True  # cycle_chain.propose_next leaves it alone: the next cycle is made here
		doc.status = "Closed"
		doc.actual_harvest_end = on
		doc.save(ignore_permissions=True)
		frappe.db.set_value(CYCLE_DT, doc.name, {"current_stage": None, "protocol_flags": "", "flag_count": 0},
			update_modified=False)
		out["advanced"] = True
		via = f" ({source})" if source else ""
		if lifespan_reached(doc, on):
			frappe.db.set_value(CYCLE_DT, doc.name, "due_for_uprooting", 1, update_modified=False)
			out["due_for_uprooting"] = True
			doc.add_comment("Info", _("Cut back on {0}{1}: the cycle closed. The block has reached its lifespan, so no "
				"next cycle was started; it is due for uprooting.").format(on, via))
			return out
		nxt = _successor(doc)
		if nxt and nxt.status != "Planned":
			out["next"] = nxt.name  # already started (or ended): nothing more to make
		elif nxt:
			s = frappe.get_doc(CYCLE_DT, nxt.name)
			s.status = "Active"
			s.start_date = on
			_restart_expected(s)
			s.save(ignore_permissions=True)
			out.update(next=s.name, activated=True)
			s.add_comment("Info", _("Started {0} at the cutback of {1}.").format(on, doc.name))
		else:
			vals = {"doctype": CYCLE_DT, "unit": doc.unit, "crop": doc.crop, "field_crop": doc.field_crop,
				"sub_crop": doc.sub_crop, "variety": doc.variety, "item": doc.item, "cycle_type": doc.cycle_type,
				"area_ha": doc.area_ha, "plant_count": doc.plant_count, "status": "Active", "previous_cycle": doc.name,
				"start_date": on, "protocol": _protocol_for_next(doc), "planting_date": doc.planting_date}
			s = frappe.get_doc(vals)
			s.insert(ignore_permissions=True)
			out.update(next=s.name, created=True)
			s.add_comment("Info", _("Started {0} at the cutback of {1}.").format(on, doc.name))
		frappe.db.set_value(CYCLE_DT, doc.name, "proposed_next_cycle", out["next"], update_modified=False)
		doc.add_comment("Info", _("Cut back on {0}{1}: the cycle closed and cycle {2} started that day.")
			.format(on, via, out["next"]))
		return out
	finally:
		frappe.flags[FLAG] = flags_before


def done_on(plan, task_row):
	"""The day a task's work was done: the latest labour work date recorded on it, else the day it was marked done."""
	d = frappe.db.sql("""select max(work_date) from `tabCasual Labour Work`
		where plan=%s and plan_task=%s and docstatus < 2""", (plan, task_row.name))
	if d and d[0][0]:
		return getdate(d[0][0])
	return getdate(task_row.get("completed_at") or today())


def on_plan_update(plan, method=None):
	"""Production Work Plan on_update: a cutback task that has just become Done advances its cycle. A failure is
	logged and shown, and leaves the task saved (the manager can use Cut back now on the cycle)."""
	before = plan.get_doc_before_save()
	was = {r.name: r.status for r in (before.tasks if before else [])}
	rows = [r for r in plan.tasks if r.status == "Done" and r.cycle and r.operation and was.get(r.name) != "Done"]
	if not rows:
		return
	ops = cutback_operations()
	for r in rows:
		if r.operation not in ops:
			continue
		on = min(done_on(plan.name, r), getdate(today()))
		sp = f"cutback_{frappe.generate_hash(length=8)}"
		frappe.db.savepoint(sp)
		try:
			res = cut_back(r.cycle, on, source=_("plan task {0} on {1}").format(r.name, plan.name))
			if res.get("next") and (res.get("created") or res.get("activated")):
				frappe.msgprint(_("{0} was cut back: cycle {1} starts {2}.").format(r.cycle, res["next"], on),
					alert=True, indicator="green")
		except Exception as e:
			frappe.db.rollback(save_point=sp)
			frappe.log_error(title="upande_production: cutback did not advance the cycle")
			frappe.msgprint(_("The cutback of {0} is done, but the next cycle could not be started: {1}. Use Cut back "
				"now on the cycle.").format(r.cycle, e), indicator="orange", alert=True)
