"""getWeekForecast: one week's expected harvest from production's Crop Forecast, in the shape the roses app reads.

The roses app calls upande_agriculture.mobile.api.getWeekForecast (hooks.py maps it here). Its request and response
are kept: a JSON body {greenhouses[], year, week, current_week, search, off_budget, start, page_length} and
frappe.response["message"] = {status, total, start, filled, editable, rows[{greenhouse, variety, projection_name,
flagged, week{name, week_no, projected_qty, actual_harvest, revised_forecast, custom_comment, editable}}]}.

Read from production's own records, per unit (block or greenhouse, the `greenhouse` key) x cycle (its variety):

* projected_qty    the week's effective expected quantity of the cycle's Crop Forecast (Crop Forecast Week
                   expected_qty: the override when the week is overridden, else the generated figure);
* actual_harvest   Production Harvest of the cycle in that week, in the same unit;
* revised_forecast the week's override (0 when not overridden); custom_comment its note;
* uom              the crop's harvest unit (the forecast's unit), on every row: quantities are never converted.

Narrowed by `greenhouses` / `blocks` / `block` (units), `farm`, and `crop` (a section or a crop); a user limited to
some sections sees only those. Nothing is created and nothing is editable here (`editable` false): a forecast is
changed on the desk Forecast page. Rows that need a comment (last week, off by 10% or more) come first, like the
agriculture endpoint.
"""

from datetime import date, timedelta

import frappe
from frappe import _
from frappe.utils import cint, flt

from upande_production.production.doctype.crop_forecast.crop_forecast import effective_qty
from upande_production.production.logic import field_crops
from upande_production.production.logic.settings import limited_sections

FORECAST, WEEK = "Crop Forecast", "Crop Forecast Week"


# ---------------------------------------------------------------- pure

def flagged(projected: float, harvested: float, comment_week: bool) -> bool:
	"""Last week's figure is off by 10% or more of the forecast: the app asks for a comment. Pure."""
	return bool(comment_week and projected > 0 and abs(harvested - projected) * 10 >= projected)


def build_rows(lines: list[dict], week: int, current_week: int, search: str = "", off_budget: bool = False) -> list[dict]:
	"""The app's rows from plain lines {unit, variety, forecast, week_row, projected, actual, revised, note, uom,
	crop, field_crop, sub_crop, cycle, farm}: searched, the off-forecast filter applied, flagged rows first. Pure."""
	search = (search or "").strip().lower()
	comment_week = week == cint(current_week) - 1
	rows = []
	for ln in lines:
		if search and search not in f"{ln.get('unit') or ''} {ln.get('variety') or ''}".lower():
			continue
		projected, harvested = flt(ln.get("projected")), flt(ln.get("actual"))
		if off_budget and not (week <= cint(current_week) and harvested != projected):
			continue
		rows.append({
			"greenhouse": ln.get("unit"), "variety": ln.get("variety"), "projection_name": ln.get("forecast"),
			"flagged": flagged(projected, harvested, comment_week),
			"uom": ln.get("uom"), "crop": ln.get("crop"), "field_crop": ln.get("field_crop"),
			"sub_crop": ln.get("sub_crop"), "cycle": ln.get("cycle"), "farm": ln.get("farm"),
			"week": {
				"name": ln.get("week_row") or f"week-{week}", "week_no": week,
				"projected_qty": round(projected, 3), "actual_harvest": round(harvested, 3),
				"revised_forecast": round(flt(ln.get("revised")), 3), "custom_comment": ln.get("note") or "",
				"editable": False,
			},
		})
	rows.sort(key=lambda r: 0 if r["flagged"] else 1)
	return rows


def page(rows: list[dict], start: int, page_length: int, week: int) -> dict:
	"""The response message for one page of rows. Pure."""
	start = max(cint(start), 0)
	page_length = min(max(cint(page_length) or 50, 1), 200)
	return {"status": "success", "total": len(rows), "start": start, "week": week,
		"filled": sum(1 for r in rows if r["week"]["revised_forecast"] > 0), "editable": False,
		"rows": rows[start: start + page_length]}


# ---------------------------------------------------------------- reading

def _units(data) -> list[str] | None:
	"""The units asked for (greenhouses / blocks / block), or None for no unit filter."""
	names = []
	for key in ("greenhouses", "blocks"):
		v = data.get(key)
		if isinstance(v, str):
			v = frappe.parse_json(v) if v.strip().startswith("[") else [x.strip() for x in v.split(",")]
		names += [x for x in (v or []) if x]
	if data.get("block"):
		names.append(data["block"])
	return list(dict.fromkeys(names)) if names else None


def _crop_filter(crop) -> dict:
	if not crop:
		return {}
	if frappe.db.exists("Production Section", crop):
		return {"crop": crop}
	return {"field_crop": crop}


def week_lines(year: int, week: int, units=None, farm=None, crop=None) -> list[dict]:
	"""One line per forecast (unit x cycle) with a figure or a harvest in the ISO week."""
	monday = date.fromisocalendar(int(year), int(week), 1)
	sunday = monday + timedelta(days=6)
	filters = {**_crop_filter(crop)}
	if units is not None:
		filters["unit"] = ("in", units or [""])
	if farm:
		filters["farm"] = farm
	only = limited_sections()
	if only is not None:
		filters.setdefault("crop", ("in", list(only) or [""]))
	forecasts = frappe.get_all(FORECAST, filters=filters, fields=["name", "unit", "crop", "field_crop", "sub_crop", "cycle",
		"farm", "uom", "source"], order_by="unit asc, creation asc", limit_page_length=0)
	if not forecasts:
		return []
	weeks = {}
	for w in frappe.get_all(WEEK, filters={"parent": ("in", [f.name for f in forecasts]), "parenttype": FORECAST,
			"week_start": ("between", [monday, sunday])},
			fields=["name", "parent", "expected_qty", "generated_qty", "overridden", "override_qty", "note"]):
		weeks.setdefault(w.parent, w)
	cycles = {c.name: c for c in frappe.get_all("Production Crop Cycle",
		filters={"name": ("in", list({f.cycle for f in forecasts if f.cycle}) or [""])},
		fields=["name", "variety", "item"])}
	actual = {}
	for unit, cycle, uom, q in frappe.db.sql(
		"""select unit, ifnull(cycle, ''), ifnull(uom, ''), sum(qty) from `tabProduction Harvest`
		where harvest_date between %s and %s and unit in %s group by 1, 2, 3""",
		(monday, sunday, tuple({f.unit for f in forecasts}))):
		actual[(unit, cycle, uom)] = flt(q)
	lines = []
	for f in forecasts:
		w = weeks.get(f.name)
		uom = f.uom or field_crops.harvest_uom(f.field_crop, None, f.sub_crop)
		got = actual.get((f.unit, f.cycle or "", uom or ""), 0.0)
		if not w and not got:
			continue
		cyc = cycles.get(f.cycle) or frappe._dict()
		lines.append({
			"unit": f.unit, "variety": cyc.variety or f.field_crop or cyc.item, "forecast": f.name,
			"week_row": w.name if w else None, "projected": effective_qty(w, f.source) if w else 0.0,
			"actual": got, "revised": flt(w.override_qty) if w and cint(w.overridden) else 0.0,
			"note": (w.note or "") if w else "", "uom": uom, "crop": f.crop, "field_crop": f.field_crop,
			"sub_crop": f.sub_crop, "cycle": f.cycle, "farm": f.farm,
		})
	return lines


@frappe.whitelist()
def getWeekForecast():
	"""The week's expected figures per unit x variety (see the module). Body: {year, week, current_week, greenhouses |
	blocks | block, farm, crop, search, off_budget, start, page_length}."""
	try:
		data = frappe.request.get_json(silent=True) or {}
	except Exception:
		data = {}
	data = {**frappe.form_dict, **data}
	year, week = cint(data.get("year")), cint(data.get("week"))
	if not year or not week:
		frappe.throw(_("Missing required fields: year, week"))
	frappe.has_permission(FORECAST, "read", throw=True)
	lines = week_lines(year, week, _units(data), data.get("farm") or None, data.get("crop") or None)
	off = data.get("off_budget") in (True, 1, "1", "true", "True")
	rows = build_rows(lines, week, cint(data.get("current_week")), data.get("search") or "", off)
	frappe.response["message"] = page(rows, data.get("start"), data.get("page_length"), week)
