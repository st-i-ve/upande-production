"""Key events: where a cycle's protocol key activities fall, for the Cycles page and the Plan calendar.

Dates use the scheduling engine (schedule.key_week / week_start: later cycles take a row's later-cycle week, a
"First cycle only" row is skipped there). Each event:

    {cycle, unit, cycle_no, week, operation, operation_name, date, kind, status, row, task_status, projected,
     from_cycle}

kind    "cutback" for an operation with role Cutback (it ends an Interval cycle), else "key".
status  "actual"   a cycle that has started (Active, Harvesting, Closed) on or after the date data starts for it;
        "assumed"  before the cycle's schedule_from (an existing cycle taken on mid-way) with no plan task: the
                   protocol says it happened, nobody tracked it;
        "proposed" a Planned cycle, or the next cycle projected from this one's cutback (`projected`: no such
                   cycle has started yet; its cycle_no is this one's + 1, it starts on the cutback date, `from_cycle` is this
                   cycle and `cycle` the Planned next cycle when one is proposed, else None).

Only Interval varieties get a projected next cycle, and not once the block is due for uprooting or its next cycle
has started (that cycle has its own events).
"""

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from upande_production.production.logic import schedule

CYCLE_DT = "Production Crop Cycle"
TASK_DT = "Work Plan Task"
RUNNING = ("Active", "Harvesting")
FIELDS = ["name", "unit", "crop", "start_date", "cycle_no", "protocol", "status", "variety", "proposed_next_cycle",
	"due_for_uprooting", "schedule_from", "actual_harvest_end", "expected_harvest_end"]


class _Ctx:
	"""Lookups shared by a batch of cycles (protocols, operations, patterns, plan tasks, next cycles)."""

	def __init__(self, cycles):
		self.protos = {}
		for p in {c.protocol for c in cycles if c.get("protocol")}:
			if frappe.db.exists("Production Protocol", p):
				self.protos[p] = frappe.get_doc("Production Protocol", p)
		ops = {r.operation for p in self.protos.values() for r in p.get("key_activities") or [] if r.operation}
		self.ops = {r.name: r for r in frappe.get_all("Field Operation", filters={"name": ("in", list(ops) or [""])},
			fields=["name", "operation_name", "role"])}
		self.patterns = dict(frappe.get_all("Production Variety", filters={"name": ("in", list({c.variety for c in cycles
			if c.get("variety")}) or [""])}, fields=["name", "harvest_pattern"], as_list=True))
		self.tasks = {t.protocol_ref: t.status for t in frappe.get_all(TASK_DT, filters={
			"cycle": ("in", [c.name for c in cycles] or [""]), "protocol_ref": ("like", "%:k")},
			fields=["protocol_ref", "status"])}
		nxt = [c.proposed_next_cycle for c in cycles if c.get("proposed_next_cycle")]
		self.next = {s.name: s for s in frappe.get_all(CYCLE_DT, filters={"name": ("in", nxt or [""])},
			fields=["name", "status", "start_date"])}

	def pattern(self, c):
		return self.patterns.get(c.get("variety")) or "Once"


def _rows(ctx, c, cycle_no, start, status_of, projected=False):
	proto = ctx.protos.get(c.get("protocol"))
	out = []
	for r in (proto.get("key_activities") if proto else None) or []:
		week = schedule.key_week(r, cycle_no)
		if week is None or not r.operation:
			continue
		op = ctx.ops.get(r.operation) or frappe._dict()
		d = schedule.week_start(start, week)
		task = None if projected else ctx.tasks.get(f"{c.name}:{r.name}:k")
		out.append({"cycle": c.name, "unit": c.get("unit"), "cycle_no": cycle_no, "week": week, "operation": r.operation,
			"operation_name": op.get("operation_name") or r.operation, "date": str(d),
			"kind": "cutback" if op.get("role") == "Cutback" else "key", "status": status_of(d, task), "row": r.name,
			"task_status": task, "projected": projected, "from_cycle": None})
	out.sort(key=lambda e: (e["date"], e["week"]))
	return out


def _events(ctx, c) -> list:
	c = frappe._dict(c)
	if not c.get("start_date"):
		return []
	cycle_no = cint(c.get("cycle_no")) or 1
	sf = getdate(c.schedule_from) if c.get("schedule_from") else None

	def status_of(d, task):
		if c.status == "Planned":
			return "proposed"
		return "assumed" if (sf and d < sf and not task) else "actual"

	events = _rows(ctx, c, cycle_no, getdate(c.start_date), status_of)
	cut = next((e for e in events if e["kind"] == "cutback"), None)
	nxt = ctx.next.get(c.get("proposed_next_cycle"))
	if (cut and c.status in ("Planned",) + RUNNING and ctx.pattern(c) == "Interval" and not cint(c.get("due_for_uprooting"))
			and not (nxt and nxt.status != "Planned")):
		ahead = _rows(ctx, c, cycle_no + 1, getdate(cut["date"]), lambda d, t: "proposed", projected=True)
		for e in ahead:  # the Planned next cycle when one is proposed, else none yet
			e["cycle"], e["from_cycle"] = (nxt.name if nxt else None), c.name
		events += ahead
	return events


def _cycle_row(cycle):
	row = frappe.db.get_value(CYCLE_DT, cycle, FIELDS, as_dict=True)
	if not row:
		frappe.throw(_("Cycle {0} not found").format(cycle), frappe.DoesNotExistError)
	return row


def key_events(cycle, frm=None, to=None) -> list:
	"""Key events of one cycle (a name or a row with FIELDS), and of its projected next cycle, within [frm, to]."""
	row = _cycle_row(cycle) if isinstance(cycle, str) else frappe._dict(cycle)
	return _within(_events(_Ctx([row]), row), frm, to)


def _within(events, frm, to):
	frm = getdate(frm) if frm else None
	to = getdate(to) if to else None
	return [e for e in events if (not frm or getdate(e["date"]) >= frm) and (not to or getdate(e["date"]) <= to)]


def events_for_cycles(rows, frm=None, to=None) -> dict:
	"""{cycle name: events} for many cycle rows (dicts with FIELDS) in one pass."""
	rows = [frappe._dict(r) for r in rows or []]
	if not rows:
		return {}
	ctx = _Ctx(rows)
	return {r.name: _within(_events(ctx, r), frm, to) for r in rows}


def crop_events(crop, farm=None, frm=None, to=None) -> list:
	"""Key events of every cycle of a section (optionally one farm) between two dates, sorted by date. Closed
	cycles that ended before `frm` are left out."""
	from upande_production.production.logic.units import unit_filter

	filters = unit_filter({"crop": crop, "protocol": ("is", "set"), "status": ("in", ["Planned", "Active", "Harvesting", "Closed"])})
	if to:
		filters["start_date"] = ("<=", getdate(to))
	rows = frappe.get_all(CYCLE_DT, filters=filters, fields=FIELDS)
	if farm:
		units = set(frappe.get_all("Production Unit", filters={"farm": farm}, pluck="name"))
		rows = [r for r in rows if r.unit in units]
	if frm:
		rows = [r for r in rows if r.status != "Closed" or not r.actual_harvest_end or getdate(r.actual_harvest_end) >= getdate(frm)]
	out = [e for evs in events_for_cycles(rows, frm, to).values() for e in evs]
	out.sort(key=lambda e: (e["date"], e["unit"] or "", e["week"]))
	return out


def outlook(cycle, on=None) -> dict:
	"""For the cycle dialog: where the cycle is, what is next, when the next cycle starts.
	{cycle, week_now, pattern, events (this cycle's), next_events (the projected next cycle's), next_event (first
	event on or after today not done), cutback (event or None), next_cycle {date, source, name, status} | None,
	auto_advance (the protocol's cutback will start the next cycle), can_cut_back (a running Interval cycle)}."""
	row = _cycle_row(cycle)
	ctx = _Ctx([row])
	on = getdate(on or today())
	evs = _events(ctx, row)
	own = [e for e in evs if not e["projected"]]
	ahead = [e for e in evs if e["projected"]]
	pattern = ctx.pattern(row)
	cut = next((e for e in own if e["kind"] == "cutback"), None)
	nxt = ctx.next.get(row.proposed_next_cycle)
	next_cycle = None
	if nxt and nxt.status != "Planned":
		next_cycle = {"date": str(nxt.start_date) if nxt.start_date else None, "source": "started", "name": nxt.name,
			"status": nxt.status}
	elif pattern == "Interval" and row.status != "Closed" and not cint(row.due_for_uprooting):
		if cut:
			next_cycle = {"date": cut["date"], "source": "cutback", "name": nxt.name if nxt else None,
				"status": nxt.status if nxt else None}
		elif nxt:
			next_cycle = {"date": str(nxt.start_date) if nxt.start_date else None, "source": "proposed", "name": nxt.name,
				"status": nxt.status}
		elif row.expected_harvest_end:
			next_cycle = {"date": str(getdate(row.expected_harvest_end)), "source": "harvest end", "name": None, "status": None}
	upcoming = [e for e in own if getdate(e["date"]) >= on and e["task_status"] not in ("Done", "Skipped")]
	return {"cycle": row.name, "status": row.status, "week_now": (on - getdate(row.start_date)).days // 7 + 1 if row.start_date else None,
		"pattern": pattern, "events": own, "next_events": ahead, "next_event": upcoming[0] if upcoming else None,
		"cutback": cut, "next_cycle": next_cycle, "auto_advance": bool(cut and pattern == "Interval"),
		"can_cut_back": row.status in RUNNING and pattern == "Interval"}
