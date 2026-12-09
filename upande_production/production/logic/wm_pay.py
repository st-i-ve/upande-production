"""What Work Management actually paid casual workers, read back onto production's units and operations (read-only).

Production computes no pay (an operation's rate per unit is only a yardstick: logic/earned.py). Work Management (WM) prices each person-day on its actuals and pays
it through a payment run: the run's Additional Salary goes onto a Salary Slip, and when payroll submits that slip
WM stamps each person-day row it carried as paid (Work Actuals Employee.paid = 1, .payment_ref = the run, .amount =
what that person-day earned). That stamped amount is the only labour money production shows, labelled as paid by
Work Management. Work approved but not paid yet (no slip submitted, or a slip that did not agree with the run)
counts as person-days only.

A paid person-day (actuals, employee, work_date) is placed on a unit, operation and date in one of two ways:

  linked   production recorded the work and its Casual Labour Work rows carry the actuals (wm_actuals): the
           amount goes to those rows (one row per person-day; a person-day keyed twice is split by quantity).
  unlinked WM's own users recorded the actuals: the actuals' planner is a production plan task's wm_planner
           (that task's unit and operation), else its block warehouse is one production unit's warehouse and its
           activity (Task) is a Field Operation's wm_task.

Everything here is a live read of WM's tables (nothing is copied into production), so a payment WM later
reverses drops out on its own. Nothing imports work_management, and every reader returns nothing when WM is not
installed.
"""

from collections import defaultdict

import frappe
from frappe.utils import flt, getdate

from upande_production.production.logic import labour

CLW = "Casual Labour Work"
ACTUALS = "Work Management Actuals"
ROWS = "Work Actuals Employee"
LABEL = "Paid by Work Management"


def available() -> bool:
	"""WM is installed and its person-day rows exist on this site."""
	try:
		return labour.wm_installed() and bool(frappe.db.exists("DocType", ROWS))
	except Exception:
		return False


# -- pure ---------------------------------------------------------------------------------------------------


def cell_key(actuals, employee, work_date) -> tuple:
	return (actuals, employee, str(getdate(work_date)) if work_date else None)


def allocate(work_rows, paid_cells) -> dict:
	"""{work row name: amount} from {(actuals, employee, work_date): paid amount}.

	work_rows: dicts with name, wm_actuals, employee, work_date, qty, every production row on those actuals (not
	just the ones in view), so a cell is split over all the rows it pays. A cell's amount is shared by quantity;
	equally when its rows carry no quantity. A paid cell with no production row is left out here (see place)."""
	by_cell = defaultdict(list)
	for r in work_rows:
		by_cell[cell_key(r["wm_actuals"], r["employee"], r["work_date"])].append(r)
	out = {}
	for key, amount in paid_cells.items():
		rows = by_cell.get(cell_key(*key))
		if not rows or not flt(amount):
			continue
		total = sum(max(flt(r.get("qty")), 0) for r in rows)
		for r in rows:
			share = max(flt(r.get("qty")), 0) / total if total else 1 / len(rows)
			out[r["name"]] = out.get(r["name"], 0.0) + flt(amount) * share
	return out


def place(paid, planner_tasks, unit_of_wh, op_of_task) -> list:
	"""Unlinked paid person-days -> [{unit, operation, work_date, amount, employee}].

	paid: dicts with planner, block, task, work_date, amount and (when grouped per person) employee. planner_tasks: {planner: (unit, operation)} from
	production plan tasks. unit_of_wh: {warehouse: unit} (only warehouses one unit owns). op_of_task: {WM Task:
	operation}. A person-day that maps to no production unit is left out: it is not production's work."""
	out = []
	for p in paid:
		if not flt(p.get("amount")):
			continue
		unit, op = planner_tasks.get(p.get("planner")) or (unit_of_wh.get(p.get("block")), None)
		if not unit:
			continue
		out.append({"unit": unit, "operation": op or op_of_task.get(p.get("task")),
			"work_date": getdate(p["work_date"]), "amount": flt(p["amount"]), "employee": p.get("employee")})
	return out


def sum_by(items, key) -> dict:
	out = defaultdict(float)
	for it in items:
		out[key(it)] += flt(it["amount"])
	return {k: round(v, 2) for k, v in out.items() if v}


# -- live read ----------------------------------------------------------------------------------------------


def _linked(units, frm, to) -> list:
	"""Paid person-days on production's own recorded work, per Casual Labour Work row in view."""
	rows = frappe.db.sql(f"""select name, unit, operation, work_date, employee, qty, wm_actuals from `tab{CLW}`
		where docstatus < 2 and ifnull(wm_actuals, '') != '' and unit in %(u)s and work_date between %(f)s and %(t)s""",
		{"u": tuple(units), "f": frm, "t": to}, as_dict=True)
	actuals = sorted({r.wm_actuals for r in rows})
	if not actuals:
		return []
	cells = {cell_key(a, e, d): flt(amt) for a, e, d, amt in frappe.db.sql(f"""select parent, employee, work_date,
		sum(amount) from `tab{ROWS}` where parenttype = %(p)s and parent in %(a)s and ifnull(paid, 0) = 1
		group by parent, employee, work_date""", {"p": ACTUALS, "a": tuple(actuals)})}
	if not cells:
		return []
	# every production row on those actuals, so a cell is split over all its rows, in view or not
	everyone = frappe.db.sql(f"""select name, wm_actuals, employee, work_date, qty from `tab{CLW}`
		where docstatus < 2 and wm_actuals in %(a)s""", {"a": tuple(actuals)}, as_dict=True)
	paid = allocate(everyone, cells)
	return [{"unit": r.unit, "operation": r.operation, "work_date": getdate(r.work_date), "amount": paid[r.name],
		"employee": r.employee} for r in rows if paid.get(r.name)]


def _unlinked(units, frm, to) -> list:
	"""Paid person-days on WM actuals no production row carries, on these units' blocks or plan tasks."""
	uw = frappe.get_all("Production Unit", filters={"name": ("in", units), "warehouse": ("is", "set")},
		fields=["name", "warehouse"])
	planner_tasks = {r.wm_planner: (r.unit, r.operation) for r in frappe.get_all("Work Plan Task",
		filters={"unit": ("in", units), "wm_planner": ("is", "set")}, fields=["wm_planner", "unit", "operation"])}
	owners = defaultdict(set)
	# (an "in" list holding "" also matches unset values in frappe's filters: only ask with something to ask for)
	for r in frappe.get_all("Production Unit", filters={"warehouse": ("in", [u.warehouse for u in uw])},
			fields=["name", "warehouse"]) if uw else []:
		owners[r.warehouse].add(r.name)
	unit_of_wh = {u.warehouse: u.name for u in uw if owners[u.warehouse] == {u.name}}
	if not unit_of_wh and not planner_tasks:
		return []
	paid = frappe.db.sql(f"""select a.planner_request planner, a.block_section block, a.task, e.work_date,
		e.employee, sum(e.amount) amount from `tab{ROWS}` e join `tab{ACTUALS}` a on a.name = e.parent
		where e.parenttype = %(p)s and ifnull(e.paid, 0) = 1 and e.work_date between %(f)s and %(t)s
		and (a.block_section in %(wh)s or a.planner_request in %(pl)s)
		and not exists (select 1 from `tab{CLW}` w where w.wm_actuals = a.name and w.docstatus < 2)
		group by a.planner_request, a.block_section, a.task, e.work_date, e.employee""",
		{"p": ACTUALS, "f": frm, "t": to, "wh": tuple(unit_of_wh) or ("",), "pl": tuple(planner_tasks) or ("",)},
		as_dict=True)
	if not paid:
		return []
	tasks = sorted({p.task for p in paid if p.task})
	op_of_task = {r.wm_task: r.name for r in frappe.get_all("Field Operation",
		filters={"wm_task": ("in", tasks)}, fields=["name", "wm_task"])} if tasks else {}
	return place(paid, planner_tasks, unit_of_wh, op_of_task)


def paid_items(units, frm, to) -> list:
	"""[{unit, operation, work_date, amount, employee}]: what WM paid for work on these units in the range (by work date)."""
	if not available() or not units:
		return []
	frm, to = getdate(frm), getdate(to)
	return _linked(list(units), frm, to) + _unlinked(list(units), frm, to)


def by_unit(units, frm, to) -> dict:
	"""unit -> amount WM paid for work on it in the range."""
	return sum_by(paid_items(units, frm, to), lambda i: i["unit"])


def by_operation(units, frm, to) -> dict:
	return sum_by(paid_items(units, frm, to), lambda i: i["operation"])


def by_week(units, frm, to) -> dict:
	"""Monday (date) -> amount WM paid for work done that week."""
	from upande_production.production.logic.analytics import _monday

	return sum_by(paid_items(units, frm, to), lambda i: _monday(i["work_date"]))


def by_employee(units, frm, to) -> dict:
	"""employee -> amount WM paid that person for work on these units done in the range (by work date)."""
	return sum_by(paid_items(units, frm, to), lambda i: i["employee"])


def total(units, frm, to) -> float:
	return round(sum(i["amount"] for i in paid_items(units, frm, to)), 2)
