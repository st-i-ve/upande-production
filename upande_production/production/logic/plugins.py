"""Production's contract with plug-in apps (UpandeCNP, upande_scp, ...): what it offers them and what it reads.

Offers (a plug-in calls these; they never write):
	units_context(names)  -> {unit: {...}}  where each unit stands today: its farm and section, variety, area,
	                                        plants, the open cycle's stage and week, and the labour on it.

Reads (through hooks.py, from installed apps only, each call guarded so a failing plug-in costs only its rows):
	production_unit_activity = "app.module.fn"   fn(unit, limit) -> [{date, title, detail, source, url}]
		What a plug-in recorded on a block (a fertiliser application, a leaf analysis, a spray): shown on the
		block in production's app, newest first. Nothing is shown when no plug-in is installed.

The other hooks production reads (production_nav, production_record_doctypes, production_protocol_feeding) are
read where they are used: api/production.py, api/record.py, production/logic/protocols.py.
"""

import frappe
from frappe.utils import add_days, cint, flt, getdate, today

UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"
LABOUR = "Casual Labour Work"
LABOUR_DAYS = 30
OPEN = ("Active", "Harvesting")


def _labour(names, since):
	"""{unit: {entries, workers, person_days}} of submitted casual labour on the units since a date."""
	if not names or not frappe.db.table_exists(LABOUR):
		return {}
	rows = frappe.db.sql(
		f"""select unit, count(*), count(distinct employee), count(distinct concat(employee, '|', work_date))
		from `tab{LABOUR}` where unit in %(u)s and docstatus = 1 and work_date >= %(d)s group by unit""",
		{"u": tuple(names), "d": since},
	)
	out = {r[0]: {"entries": cint(r[1]), "workers": cint(r[2]), "person_days": cint(r[3])} for r in rows}
	# labour recorded in Work Management: the person-days it confirmed on the units' plan tasks
	from upande_production.production.logic import wm_bridge

	for unit, days in wm_bridge.person_days_by(names, since, today(), lambda r: r.unit).items():
		out.setdefault(unit, {"entries": 0, "workers": 0, "person_days": 0})["person_days"] += days
	return out


def _stage(cycle):
	"""(stage, week of the cycle, days to harvest) from production's stage timeline; Nones when unknown."""
	from upande_production.production.logic import stages
	try:
		st = stages.stage_on(cycle)
		hs = stages.harvest_start(cycle)
	except Exception:
		return None, None, None
	day = st.get("day")
	week = day // 7 + 1 if day is not None and day >= 0 else None
	return st.get("stage"), week, (getdate(hs) - getdate(today())).days if hs else None


def units_context(names):
	"""Where each unit stands today, for a plug-in's pages: {unit: {unit_name, farm, section, section_name,
	production_section, variety, area_ha, plant_count, cycle, cycle_status, current_stage, cycle_week,
	days_to_harvest, labour: {entries, workers, person_days, days}}}. Units that do not exist are left out."""
	names = [n for n in dict.fromkeys(names or []) if n]
	if not names:
		return {}
	units = frappe.get_all(UNIT, filters={"name": ("in", names)},
		fields=["name", "unit_name", "farm", "parent_production_unit", "crop", "area_ha", "plant_count", "is_group"])
	parents = {u.parent_production_unit for u in units if u.parent_production_unit}
	parent_names = dict(frappe.get_all(UNIT, filters={"name": ("in", list(parents) or [""])},
		fields=["name", "unit_name"], as_list=True))
	cycles = {}
	for c in frappe.get_all(CYCLE, filters={"unit": ("in", names), "status": ("in", OPEN)},
			fields=["name", "unit", "variety", "status", "plant_count", "area_ha"], order_by="start_date desc"):
		cycles.setdefault(c.unit, c)
	labour = _labour(names, add_days(today(), -LABOUR_DAYS))
	out = {}
	for u in units:
		c = cycles.get(u.name)
		stage, week, to_harvest = _stage(c.name) if c and c.variety else (None, None, None)
		out[u.name] = {
			"unit_name": u.unit_name, "farm": u.farm, "is_group": cint(u.is_group),
			"section": u.parent_production_unit, "section_name": parent_names.get(u.parent_production_unit),
			"production_section": u.crop,
			"variety": c.variety if c else None,
			"area_ha": flt(u.area_ha) or flt(c.area_ha if c else 0),
			"plant_count": cint(u.plant_count) or cint(c.plant_count if c else 0),
			"cycle": c.name if c else None, "cycle_status": c.status if c else None,
			"current_stage": stage, "cycle_week": week, "days_to_harvest": to_harvest,
			"labour": dict(labour.get(u.name) or {"entries": 0, "workers": 0, "person_days": 0}, days=LABOUR_DAYS),
		}
	return out


def unit_activity(unit, limit=20):
	"""What installed plug-ins recorded on a unit, newest first: [{date, title, detail, source, url}]."""
	rows = []
	for path in frappe.get_hooks("production_unit_activity") or []:
		try:
			got = frappe.get_attr(path)(unit=unit, limit=limit) or []
		except Exception:
			frappe.log_error(title=f"production_unit_activity: {path}")
			continue
		for r in got:
			if isinstance(r, dict) and r.get("date") and r.get("title"):
				rows.append({k: r.get(k) for k in ("date", "title", "detail", "source", "url")})
	rows.sort(key=lambda r: str(r["date"]), reverse=True)
	return rows[: cint(limit) or 20]
