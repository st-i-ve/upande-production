"""A crop group's season production budget, kept on ERPNext's Budget.

ERPNext's Budget is money against a cost centre and an account for a fiscal year, spread over periods. A production
budget is a quantity (kilograms) by month at a price. So one season's budget of a crop group (Production Section)
is one Budget:

* against the crop group's cost centre ("<crop group> - <company abbr>", the parent of its blocks' cost centres),
  on the company's default income account, over the fiscal year(s) the budgeted months fall in;
* budget_amount = the target quantity x the price, distributed monthly (Budget Distribution, one row a month, the
  months with no target at zero);
* the quantity on the custom fields setup/budget_fields.py makes: production_crop, production_qty, production_uom,
  production_price_per_uom, production_notes on the Budget and production_qty on each distribution row.

It stays a draft: a draft budget is a target to read against, it stops no purchase or expense (ERPNext checks only
submitted budgets). A Budget needs money, so a budget with no price cannot be kept here (the caller is told).
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from upande_production.production.logic.settings import get_company

BUDGET = "Budget"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
	"November", "December"]


# -- pure ----------------------------------------------------------------------------------------------


def month_dates(season, months):
	"""[(first day of the month, month name, qty)] for `months` [{month, qty}] of `season`, in calendar order; a
	month named twice adds up, an unknown month name is an error. Pure."""
	out = {}
	for m in months or []:
		name = str(m.get("month") or "").strip().title()
		if name not in MONTHS:
			raise ValueError(f"{m.get('month')!r} is not a month")
		out[name] = out.get(name, 0.0) + flt(m.get("qty"))
	return [(getdate(f"{cint(season)}-{MONTHS.index(n) + 1:02d}-01"), n, q)
		for n, q in sorted(out.items(), key=lambda kv: MONTHS.index(kv[0]))]


def distribution(rows, by_month, price):
	"""Fill Budget Distribution `rows` (dicts with start_date) from {(year, month no): qty} at `price`: amount, percent
	and production_qty of each row; a row with no target is zero. Returns the budget amount. Pure."""
	total = sum(flt(q) for q in by_month.values()) * flt(price)
	for r in rows:
		d = getdate(r["start_date"])
		qty = flt(by_month.get((d.year, d.month)))
		r["production_qty"] = qty
		r["amount"] = round(qty * flt(price), 3)
		r["percent"] = round(r["amount"] / total * 100, 6) if total else 0
	if rows and total:  # rounding lands on the largest row so the rows add up to the amount exactly
		big = max(rows, key=lambda r: r["amount"])
		big["amount"] = round(big["amount"] + total - sum(r["amount"] for r in rows), 3)
		big["percent"] = round(big["percent"] + 100 - sum(r["percent"] for r in rows), 6)
	return round(total, 3)


# -- site ----------------------------------------------------------------------------------------------


def installed() -> bool:
	return bool(frappe.db.table_exists(BUDGET) and frappe.db.has_column(BUDGET, "production_crop"))


def cost_center(section, company):
	"""The crop group's cost centre ("<crop group> - <abbr>"), else the common parent of its blocks' cost centres."""
	name = frappe.db.get_value("Production Section", section, "crop_name") or section
	abbr = frappe.db.get_value("Company", company, "abbr")
	cc = frappe.db.get_value("Cost Center", {"name": f"{name} - {abbr}", "company": company})
	if cc:
		return cc
	parents = {frappe.db.get_value("Cost Center", c, "parent_cost_center") for c in frappe.get_all(
		"Production Unit", filters={"crop": section, "parent_production_unit": ("is", "not set"),
		"cost_center": ("is", "set")}, pluck="cost_center")}
	parents.discard(None)
	return parents.pop() if len(parents) == 1 else None


def fiscal_year(date, company):
	from erpnext.accounts.utils import get_fiscal_year

	try:
		return get_fiscal_year(date, company=company)[0]
	except Exception:
		frappe.local.message_log = []
		return None


def _find(section, season):
	"""The draft or submitted Budget holding `section`'s target for `season` (a distribution row with a target in it)."""
	if not installed():
		return None
	for name in frappe.get_all(BUDGET, filters={"production_crop": section, "docstatus": ("<", 2)}, pluck="name",
			order_by="modified desc"):
		if frappe.db.sql("""select 1 from `tabBudget Distribution` where parent = %s and parenttype = 'Budget'
				and year(start_date) = %s and ifnull(production_qty, 0) > 0 limit 1""", (name, cint(season))):
			return name
	return None


def save(section, season, months, price, notes=None, uom=None, company=None):
	"""Create or update `section`'s budget for `season`. `months` [{month, qty}]. Returns the Budget."""
	if not installed():
		frappe.throw(_("Budgets are not set up on this site: migrate to add the production target fields."))
	company = company or get_company()
	price = flt(price) or flt(frappe.db.get_value("Production Section", section, "price_per_kg"))
	if price <= 0:
		frappe.throw(_("A budget is kept as money on an ERPNext Budget: give a price per kg (or set the crop's price)."),
			frappe.ValidationError)
	try:
		dated = month_dates(season, [m for m in months if flt(m.get("qty")) > 0])
	except ValueError as e:
		frappe.throw(str(e), frappe.ValidationError)
	if not dated:
		frappe.throw(_("A budget is built month by month: give at least one month with a quantity."), frappe.ValidationError)
	cc = cost_center(section, company)
	if not cc:
		frappe.throw(_("{0} has no cost centre to hold its budget (a cost centre named after it).").format(section),
			frappe.ValidationError)
	account = frappe.db.get_value("Company", company, "default_income_account")
	if not account:
		frappe.throw(_("Set the default income account of {0}: a production budget sits on it.").format(company),
			frappe.ValidationError)
	fy_from, fy_to = fiscal_year(dated[0][0], company), fiscal_year(dated[-1][0], company)
	if not (fy_from and fy_to):
		frappe.throw(_("There is no fiscal year for {0}.").format(season), frappe.ValidationError)
	by_month = {(d.year, d.month): q for d, _n, q in dated}
	name = _find(section, season)
	doc = frappe.get_doc(BUDGET, name) if name else frappe.new_doc(BUDGET)
	if doc.docstatus == 1:
		frappe.throw(_("The {0} budget {1} is submitted: cancel and amend it to change it.").format(season, doc.name),
			frappe.ValidationError)
	doc.update({
		"budget_against": "Cost Center", "company": company, "cost_center": cc, "account": account,
		"from_fiscal_year": fy_from, "to_fiscal_year": fy_to, "distribution_frequency": "Monthly",
		"distribute_equally": 0, "budget_amount": round(sum(by_month.values()) * price, 3),
		"production_crop": section, "production_qty": sum(by_month.values()),
		"production_uom": uom or frappe.db.get_value("Production Section", section, "yield_uom") or "Kg",
		"production_price_per_uom": price, "production_notes": notes,
	})
	doc.flags.ignore_permissions = True
	doc.save()  # a new budget, or a changed amount or year, has its monthly rows made by ERPNext
	rows = [r.as_dict() for r in doc.budget_distribution]
	doc.budget_amount = distribution(rows, by_month, price)
	for row, vals in zip(doc.budget_distribution, rows):
		row.update({k: vals[k] for k in ("amount", "percent", "production_qty")})
	doc.save()  # the same amount, years and frequency: ERPNext keeps these rows
	return doc


def read(section, season):
	"""The page's budget: {set, season, crop, budget_kg, budget_price_per_kg, budget_value, set_by, entry_date, notes,
	months: [{month, budget_kg, budget_value}]}, or None when `section` has no budget for `season`."""
	name = _find(section, season)
	if not name:
		return None
	b = frappe.get_doc(BUDGET, name)
	months = [{"month": MONTHS[getdate(r.start_date).month - 1], "budget_kg": flt(r.production_qty),
		"budget_value": flt(r.amount) or None}
		for r in sorted(b.budget_distribution, key=lambda r: getdate(r.start_date))
		if getdate(r.start_date).year == cint(season) and flt(r.production_qty) > 0]
	return {
		"set": True, "name": b.name, "season": cint(season), "crop": "Whole Season",
		"budget_kg": sum(m["budget_kg"] for m in months),
		"budget_price_per_kg": flt(b.production_price_per_uom) or None,
		"budget_value": sum(flt(m["budget_value"]) for m in months) or None,
		"set_by": b.owner, "entry_date": str(getdate(b.modified)), "notes": b.production_notes,
		"months": months,
	}


def season_rows(section):
	"""[{season, crop, budget_kg}] of every season `section` has a budget for (for the estimate-vs-delivered score)."""
	if not installed():
		return []
	rows = frappe.db.sql("""select year(d.start_date) as season, sum(d.production_qty) as qty
		from `tabBudget Distribution` d join `tabBudget` b on b.name = d.parent and d.parenttype = 'Budget'
		where b.production_crop = %s and b.docstatus < 2 and ifnull(d.production_qty, 0) > 0
		group by year(d.start_date)""", section, as_dict=True)
	return [{"season": cint(r.season), "crop": "Whole Season", "budget_kg": flt(r.qty)} for r in rows]
