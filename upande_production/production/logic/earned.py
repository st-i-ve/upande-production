"""Earned by the work against what was paid, per casual worker: a view only, it never posts or changes pay.

Pay for casual workers is made in HR / Work Management (WM). Production keeps one yardstick per operation, its
rate per unit of the work UOM (Field Operation.default_rate), so the farm can see "we paid this person X; the
work they did warrants Y".

    earned      sum(qty x the operation's rate) over the person's approved work (Casual Labour Work, docstatus 1)
                done in the range on the units in view. Work whose operation has no rate, or that was counted in
                another unit than the rate's work UOM, is not priced: it is listed as "no rate", never as 0.
    paid        what WM paid that person for work on the same units done in the same range (wm_pay.by_employee:
                WM's paid person-days, by work date). None when WM is not installed.
    difference  earned - paid, for the whole period per person (positive: the work warrants more than was paid).
                None unless both sides are known.

Paid and earned are matched per person over the whole period, both by the date the work was done; a single day
is not matched (WM prices person-days its own way). People WM paid with no work recorded in production (work
keyed straight into WM) show with paid only.
"""

from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate

from upande_production.production.logic import unit_groups, wm_pay

CLW = "Casual Labour Work"


# -- pure ---------------------------------------------------------------------------------------------------


def rate_for(op, uom):
	"""The rate per unit for work counted in `uom` on an operation ({rate, work_uom}); None when it has no rate
	or the work is in another unit than the rate's (a rate per kg never prices crates)."""
	if not op or flt(op.get("rate")) <= 0:
		return None
	work_uom = op.get("work_uom")
	if uom and work_uom and uom != work_uom:
		return None
	return flt(op["rate"])


def earned_by_person(rows, ops) -> dict:
	"""{employee: {employee, employee_name, days, entries, qty_by_uom, earned, priced_entries, unpriced_entries,
	unpriced, operations}} from work rows (dicts with employee, employee_name, operation, qty, uom, work_date) and
	ops ({operation: {name, rate, work_uom}}).

	earned is None when none of the person's work could be priced. unpriced lists the operation names (sorted)
	whose work had no rate. operations: [{operation, operation_name, qty, uom, rate, earned}] per operation and
	unit, earned None where there is no rate."""
	people = {}
	for r in rows:
		emp = r["employee"]
		p = people.setdefault(emp, {"employee": emp, "employee_name": r.get("employee_name") or emp, "dates": set(),
			"entries": 0, "qty": defaultdict(float), "earned": None, "priced_entries": 0, "unpriced_entries": 0,
			"unpriced": set(), "ops": {}})
		op = ops.get(r.get("operation")) or {}
		qty, uom = flt(r.get("qty")), r.get("uom") or op.get("work_uom") or ""
		rate = rate_for(op, r.get("uom"))
		p["dates"].add(str(getdate(r["work_date"])))
		p["entries"] += 1
		p["qty"][uom] += qty
		o = p["ops"].setdefault((r.get("operation"), uom), {"operation": r.get("operation"),
			"operation_name": op.get("name") or r.get("operation"), "qty": 0.0, "uom": uom, "rate": rate, "earned": None})
		o["qty"] += qty
		if rate is None:
			p["unpriced_entries"] += 1
			p["unpriced"].add(o["operation_name"] or "")
			continue
		p["priced_entries"] += 1
		p["earned"] = (p["earned"] or 0.0) + qty * rate
		o["earned"] = (o["earned"] or 0.0) + qty * rate
	out = {}
	for emp, p in people.items():
		out[emp] = {
			"employee": emp, "employee_name": p["employee_name"], "days": len(p["dates"]), "entries": p["entries"],
			"qty_by_uom": [{"uom": u, "qty": round(q, 3)} for u, q in sorted(p["qty"].items())],
			"earned": None if p["earned"] is None else round(p["earned"], 2),
			"priced_entries": p["priced_entries"], "unpriced_entries": p["unpriced_entries"],
			"unpriced": sorted(x for x in p["unpriced"] if x),
			"operations": [{**o, "qty": round(o["qty"], 3), "earned": None if o["earned"] is None else round(o["earned"], 2)}
				for o in sorted(p["ops"].values(), key=lambda o: (str(o["operation_name"]), o["uom"]))],
		}
	return out


def compare(earned, paid, names=None) -> dict:
	"""{rows, totals}: each person's earned beside paid. earned: earned_by_person's output; paid: {employee:
	amount}, or None when what was paid cannot be read (no Work Management). names: {employee: name} for people
	who were paid but have no work here.

	A row's difference is earned - paid when both are known (an unpaid person with priced work is paid 0). The
	totals add up what is known: earned over rows with a rate, paid over everyone, difference over rows that have
	one; unpriced_entries counts the work left out of earned."""
	names = names or {}
	people = set(earned) | set(paid or {})
	rows = []
	for emp in people:
		e = earned.get(emp) or {"employee": emp, "employee_name": names.get(emp) or emp, "days": 0, "entries": 0,
			"qty_by_uom": [], "earned": None, "priced_entries": 0, "unpriced_entries": 0, "unpriced": [], "operations": []}
		p = None if paid is None else round(flt(paid.get(emp)), 2)
		diff = None if e["earned"] is None or p is None else round(e["earned"] - p, 2)
		status = "no_work" if not e["entries"] else "no_rate" if e["earned"] is None else (
			"partly_priced" if e["unpriced_entries"] else "priced")
		rows.append({**e, "paid": p, "difference": diff, "status": status})
	rows.sort(key=lambda r: (str(r["employee_name"]).lower(), r["employee"]))
	known = [r["difference"] for r in rows if r["difference"] is not None]
	totals = {
		"people": len(rows),
		"earned": round(sum(r["earned"] for r in rows if r["earned"] is not None), 2),
		"paid": None if paid is None else round(sum(r["paid"] for r in rows), 2),
		"difference": round(sum(known), 2) if known else None,
		"entries": sum(r["entries"] for r in rows),
		"unpriced_entries": sum(r["unpriced_entries"] for r in rows),
	}
	return {"rows": rows, "totals": totals}


def units_in_scope(units, farm=None, unit=None) -> list:
	"""Names of the leaf units (not groups) in view: units are dicts with name, farm, is_group, lft, rgt. `unit` may
	be a group (its units below it count); `farm` narrows to one farm."""
	pick = None
	if unit:
		pick = next((u for u in units if u["name"] == unit), None)
		if not pick:
			return []
	out = []
	for u in units:
		if u.get("is_group"):
			continue
		if farm and u.get("farm") != farm:
			continue
		if pick and not (u["name"] == pick["name"] or (pick.get("is_group") and pick["lft"] < u["lft"] and u["rgt"] < pick["rgt"])):
			continue
		out.append(u["name"])
	return out


# -- live read ----------------------------------------------------------------------------------------------


def _range(from_date, to_date):
	from upande_production.production.logic.analytics import _range

	return _range(from_date, to_date)


def pay_vs_work(crop, from_date=None, to_date=None, farm=None, unit=None) -> dict:
	"""Per person over the range: work done, earned by the work (qty x operation rate), paid by Work Management
	and the difference, on the crop group's units (one farm or one unit when asked). Read only."""
	frm, to = _range(from_date, to_date)
	if frm > to:
		frm, to = to, frm
	names = unit_groups.names_in_group(crop, include_retired=True)
	units = frappe.get_all("Production Unit", filters={"name": ("in", list(names) or [""])},
		fields=["name", "unit_name", "farm", "is_group", "lft", "rgt", "status"], order_by="lft asc")
	scope = units_in_scope(units, farm or None, unit or None)
	rows = frappe.db.sql(f"""select employee, employee_name, operation, qty, uom, work_date from `tab{CLW}`
		where docstatus = 1 and unit in %(u)s and work_date between %(f)s and %(t)s""",
		{"u": tuple(scope) or ("",), "f": frm, "t": to}, as_dict=True) if scope else []
	op_names = sorted({r.operation for r in rows if r.operation})
	ops = {o.name: {"name": o.operation_name, "rate": flt(o.default_rate), "work_uom": o.work_uom}
		for o in frappe.get_all("Field Operation", filters={"name": ("in", op_names)},
			fields=["name", "operation_name", "default_rate", "work_uom"])} if op_names else {}
	available = wm_pay.available()
	paid = (wm_pay.by_employee(scope, frm, to) if scope else {}) if available else None
	earned = earned_by_person(rows, ops)
	missing = [e for e in (paid or {}) if e and e not in earned]
	who = dict(frappe.get_all("Employee", filters={"name": ("in", missing)}, fields=["name", "employee_name"],
		as_list=True)) if missing else {}
	out = compare(earned, {k: v for k, v in (paid or {}).items() if k} if paid is not None else None, who)
	return {
		"from_date": str(frm), "to_date": str(to), "paid_available": available,
		"paid_note": None if available else _("What was paid is not available: Work Management is not installed."),
		"units": [{"name": u.name, "label": u.unit_name or u.name, "farm": u.farm, "is_group": u.is_group,
			"retired": u.status == "Retired"} for u in units],
		"farms": sorted({u.farm for u in units if u.farm}),
		**out,
	}
