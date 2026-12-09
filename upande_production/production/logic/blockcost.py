"""What is happening on a block, in money: links check, ERP budget and the cost breakdown.

Everything done on a block is charged to its cost centre. SCP's chemical plan issues stock against the
cost centre whose name equals the *block warehouse* name, so the block's warehouse and cost centre must
carry the same name (`links` checks it). Labour is shown as work (quantities, workers, person-days) and, money,
only as what Work Management actually paid for that work (`wm_pay`, read live, shown to pay viewers): production
sets no rate and computes no pay. ERPNext v16 keeps one account and one amount on a Budget (no Budget Account table), with a
fiscal year range, so a block's ERP budget is the sum of its submitted Budgets overlapping the fiscal year.
"""

import frappe
from frappe import _
from frappe.utils import flt, getdate, today

from upande_production.production.logic import analytics, wm_bridge, wm_pay
from upande_production.production.logic.analytics import merge_uoms


# -- links check -------------------------------------------------------------


def links(crop: str) -> list[dict]:
	"""[{unit, cost_center, warehouse, ok, problems}] for every leaf block of the crop."""
	rows = frappe.get_all("Production Unit", filters={"crop": crop, "is_group": 0, "status": ("!=", "Retired")},
		fields=["name", "cost_center", "warehouse"], order_by="lft asc")
	out = []
	for r in rows:
		problems = []
		if not r.cost_center:
			problems.append(_("No cost centre"))
		if not r.warehouse:
			problems.append(_("No warehouse"))
		if r.cost_center and r.warehouse and r.cost_center != r.warehouse:
			problems.append(_("Warehouse '{0}' and cost centre '{1}' differ — chemicals issued to this unit are charged elsewhere")
				.format(r.warehouse, r.cost_center))
		out.append({"unit": r.name, "cost_center": r.cost_center, "warehouse": r.warehouse,
			"ok": not problems, "problems": problems})
	return out


# -- ERP budget --------------------------------------------------------------


def fiscal_year_range(company: str | None = None, fiscal_year: str | None = None):
	"""(name, start, end) of the given fiscal year, else the one holding today. None when there is none."""
	if fiscal_year:
		row = frappe.db.get_value("Fiscal Year", fiscal_year, ["name", "year_start_date", "year_end_date"])
	else:
		row = frappe.db.sql("""select name, year_start_date, year_end_date from `tabFiscal Year`
			where disabled = 0 and %s between year_start_date and year_end_date
			order by year_start_date desc limit 1""", (today(),))
		row = row[0] if row else None
	return (row[0], getdate(row[1]), getdate(row[2])) if row else None


def erp_budget(cost_center: str | None, fiscal_year: str | None = None) -> float:
	"""Sum of the submitted ERPNext Budgets (budget_against Cost Center) on `cost_center` whose period
	overlaps the fiscal year (default: the current one). 0 when there is none."""
	if not cost_center:
		return 0.0
	fy = fiscal_year_range(None, fiscal_year)
	if not fy:
		return 0.0
	row = frappe.db.sql("""select sum(budget_amount) from `tabBudget` where docstatus = 1
		and budget_against = 'Cost Center' and cost_center = %s
		and budget_start_date <= %s and budget_end_date >= %s""", (cost_center, fy[2], fy[1]))
	return flt(row[0][0]) if row and row[0][0] else 0.0


def _capital_accounts():
	"""The capital accounts in Upande Production Settings, with every account under a group one."""
	accounts = [r.account for r in frappe.get_all("Production Capital Account", filters={"parent": "Upande Production Settings"},
		fields=["account"]) if r.account]
	out = set(accounts)
	for a in accounts:
		lr = frappe.db.get_value("Account", a, ["lft", "rgt", "is_group"], as_dict=True)
		if lr and lr.is_group:
			out.update(frappe.get_all("Account", filters={"lft": (">", lr.lft), "rgt": ("<", lr.rgt)}, pluck="name"))
	return out


def _gl_events(cost_center, capital):
	"""[(posting_date, amount)] of running expense on a cost centre: no capital accounts, no Harvesting receipt."""
	if not cost_center:
		return []
	extra, args = "", {"cc": cost_center}
	if capital:
		extra = "and gle.account not in %(cap)s"
		args["cap"] = tuple(capital)
	rows = frappe.db.sql(
		f"""select gle.posting_date, sum(gle.debit - gle.credit)
		from `tabGL Entry` gle join `tabAccount` a on a.name = gle.account
		left join `tabStock Entry` se on gle.voucher_type = 'Stock Entry' and se.name = gle.voucher_no
		where gle.is_cancelled = 0 and a.root_type = 'Expense' and gle.cost_center = %(cc)s
		and (se.name is null or se.stock_entry_type != 'Harvesting') {extra}
		group by gle.posting_date""", args)
	return [(r[0], float(r[1] or 0)) for r in rows]


def actual_this_fy(units, ccs, fy=None, with_wm_pay=True) -> float:
	"""What a block (or group) has cost in the current fiscal year, to compare with its ERP budget: running
	GL expense (no Harvesting receipt, no capital accounts) + what Work Management paid for the work on it (when
	installed). Raw number: callers that gate money hide it with `_pay`, or pass with_wm_pay=False for a viewer
	who may not see pay."""
	fy = fy or fiscal_year_range()
	if not fy:
		return 0.0
	total = 0.0
	capital = _capital_accounts()
	for cc in ccs:
		total += sum(v for d, v in _gl_events(cc, capital) if fy[1] <= getdate(d) <= fy[2])
	if units and with_wm_pay:
		total += wm_pay.total(list(units), fy[1], fy[2])
	return total


# -- breakdown ---------------------------------------------------------------


def _scope(unit: str):
	"""(units, cost centres, area_ha): the block, or a group and every unit below it."""
	row = frappe.db.get_value("Production Unit", unit, ["name", "lft", "rgt", "is_group", "area_ha", "cost_center"], as_dict=True)
	if not row:
		frappe.throw(_("Unit {0} not found").format(unit), frappe.ValidationError)
	if row.is_group and row.lft:
		subs = frappe.get_all("Production Unit", filters={"lft": (">=", row.lft), "rgt": ("<=", row.rgt)},
			fields=["name", "cost_center", "area_ha", "is_group"])
	else:
		subs = [frappe._dict(name=row.name, cost_center=row.cost_center, area_ha=row.area_ha, is_group=0)]
	area = flt(row.area_ha) or sum(flt(s.area_ha) for s in subs if not s.is_group)
	ccs = list(dict.fromkeys(s.cost_center for s in subs if s.cost_center))  # blocks may share a cost centre
	return [s.name for s in subs], ccs, area


def _labour(units, frm, to, paid=None):
	"""Approved work per operation: quantity per UOM, distinct workers, person-days and (`paid`: operation ->
	amount, or None to leave it out) what Work Management paid for it; most person-days first."""
	rows = frappe.db.sql("""select w.operation, o.operation_name, w.uom, sum(w.qty)
		from `tabCasual Labour Work` w left join `tabField Operation` o on o.name = w.operation
		where w.docstatus = 1 and w.unit in %(u)s and w.work_date between %(f)s and %(t)s
		group by w.operation, o.operation_name, w.uom""", {"u": tuple(units), "f": frm, "t": to})
	ops: dict = {}
	for op, label, uom, qty in rows:
		ops.setdefault(op, {"operation": op, "operation_name": label or op, "parts": []})
		ops[op]["parts"].append((uom, qty))
	counts = {r[0]: (r[1], r[2]) for r in frappe.db.sql("""select operation, count(distinct employee),
		count(distinct employee, work_date) from `tabCasual Labour Work`
		where docstatus = 1 and unit in %(u)s and work_date between %(f)s and %(t)s group by operation""",
		{"u": tuple(units), "f": frm, "t": to})}
	wm_days = wm_bridge.person_days_by(units, frm, to, lambda r: r.operation)
	out = [{"operation": o["operation"], "operation_name": o["operation_name"], "qty_by_uom": merge_uoms(o["parts"]),
		"workers": counts.get(o["operation"], (0, 0))[0],
		"person_days": counts.get(o["operation"], (0, 0))[1] + wm_days.get(o["operation"], 0),
		"paid": round(paid.get(o["operation"], 0), 2) if paid is not None else None}
		for o in ops.values()]
	# work recorded in WM (no production rows): its confirmed person-days and paid amount still show, under its
	# operation (or activity)
	for op in dict.fromkeys([*wm_days, *(paid or {})]):
		amount = (paid or {}).get(op, 0)
		if op not in ops and (amount or wm_days.get(op)):
			label = frappe.db.get_value("Field Operation", op, "operation_name") if op else None
			out.append({"operation": op, "operation_name": label or op or _("Other work (Work Management)"),
				"qty_by_uom": [], "workers": 0, "person_days": wm_days.get(op, 0),
				"paid": round(amount, 2) if paid is not None else None})
	return sorted(out, key=lambda r: (-r["person_days"], -(r["paid"] or 0), r["operation_name"]))


def _person_days(units, frm, to) -> int:
	"""Approved person-days on the units: one per worker per day, whatever they did, plus the person-days Work
	Management confirmed on their plan tasks."""
	own = int(frappe.db.sql("""select count(distinct employee, work_date) from `tabCasual Labour Work`
		where docstatus = 1 and unit in %(u)s and work_date between %(f)s and %(t)s""",
		{"u": tuple(units), "f": frm, "t": to})[0][0] or 0)
	return own + sum(wm_bridge.person_days_by(units, frm, to, lambda r: 1).values())


def _inputs(ccs, frm, to, area):
	if not ccs:
		return []
	rows = frappe.db.sql("""select d.item_code, i.item_name, i.item_group, d.stock_uom, sum(d.transfer_qty), sum(d.amount)
		from `tabStock Entry Detail` d join `tabStock Entry` se on se.name = d.parent
		left join `tabItem` i on i.name = d.item_code
		where se.docstatus = 1 and se.purpose = 'Material Issue' and se.stock_entry_type != 'Harvesting' and d.cost_center in %(c)s
		and ifnull(d.s_warehouse, '') != '' and ifnull(d.t_warehouse, '') = ''
		and se.posting_date between %(f)s and %(t)s
		group by d.item_code, i.item_name, i.item_group, d.stock_uom order by sum(d.amount) desc""",
		{"c": tuple(ccs), "f": frm, "t": to})
	return [{"item_code": code, "item_name": name or code, "item_group": grp, "qty": round(flt(qty), 3), "uom": uom,
		"amount": round(flt(amt), 2), "per_ha": round(flt(qty) / area, 3) if area else None,
		"planned_qty": None} for code, name, grp, uom, qty, amt in rows]


def _other(ccs, frm, to):
	if not ccs:
		return []
	capital = _capital_accounts()
	extra, args = "", {"c": tuple(ccs), "f": frm, "t": to}
	if capital:
		extra = "and gle.account not in %(cap)s"
		args["cap"] = tuple(capital)
	rows = frappe.db.sql(f"""select gle.account, sum(gle.debit - gle.credit)
		from `tabGL Entry` gle join `tabAccount` a on a.name = gle.account
		where gle.is_cancelled = 0 and a.root_type = 'Expense' and gle.cost_center in %(c)s
		and gle.voucher_type != 'Stock Entry' and gle.posting_date between %(f)s and %(t)s {extra}
		group by gle.account order by sum(gle.debit - gle.credit) desc""", args)
	return [{"account": acc, "amount": round(flt(amt), 2)} for acc, amt in rows if flt(amt)]


def breakdown(unit: str, from_date, to_date, can_see_pay=None) -> dict:
	"""Labour (person-days, and what Work Management paid: None when WM is not installed or the viewer may not see
	pay), inputs and other costs on a block or group. The total is WM-paid labour + inputs + other."""
	frm, to = analytics._range(from_date, to_date)
	units, ccs, area = _scope(unit)
	pay = analytics._see_pay(can_see_pay)
	paid = wm_pay.by_operation(units, frm, to) if pay and wm_pay.available() else None
	labour = _labour(units, frm, to, paid)
	inputs = _inputs(ccs, frm, to, area)
	other = _other(ccs, frm, to)
	lab_total = round(sum(paid.values()), 2) if paid is not None else None
	inp_total = round(sum(r["amount"] for r in inputs), 2)
	oth_total = round(sum(r["amount"] for r in other), 2)
	total = round((lab_total or 0) + inp_total + oth_total, 2)
	actual = actual_this_fy(units, ccs, with_wm_pay=pay)
	return {"unit": unit, "area_ha": area, "cost_center": frappe.db.get_value("Production Unit", unit, "cost_center"),
		"labour": labour, "inputs": inputs, "other": other,
		"totals": {"person_days": _person_days(units, frm, to), "labour_paid": lab_total, "inputs": inp_total,
			"other": oth_total, "total": total, "per_ha": round(total / area, 2) if area else 0},
		"budget": {"erp_budget": round(sum(erp_budget(cc) for cc in ccs), 2), "actual_this_fy": round(actual, 2)}}
