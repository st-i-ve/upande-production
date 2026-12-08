"""The forecast generator: one weekly Crop Forecast per (unit, cycle, season), worked out by the crop's method.

Methods are named by their arithmetic, never by a crop:

* Tree model   the tree model's estimate for the season the cycle harvests (api/avocadoapi season_estimate): a
               fruit count or yield sample made for that harvest, else the cycle's trees x kg per tree at their age
               in that season, swung for the on/off year. Without the model: plants x the yield-by-age table at
               the trees' age, swung the same way.
* Per hectare  cycle area x the variety's expected yield per ha
* Per plant    plants x the variety's expected yield per plant
* Per cut      plants x yield per cut, at the variety's cut weeks (its flush table, else flushes x weeks between cuts)
* Manual       typed in by hand: never generated

A crop picks its method (Production Field Crop forecast_method, blank = picked from its data, see default_method);
a variety may override it. The crop's forecast_losses_pct comes off the total, and with forecast_samples_correct
the newest yield sample of the cycle replaces the norm. The total is spread over weeks by the variety's harvest
pattern: Once (1-2 weeks at the expected harvest), Continuous (flat over the harvest window), Interval (each
interval week), and Per cut at each cut week.

A locked forecast is left alone, and so is an overridden week (only its generated figure is refreshed). The week's
expected_qty, which every report reads, is the override when set, else the generated figure. Retired units, group
units and closed cycles are skipped.

The pure functions at the top take plain dicts and are tested without a site.
"""

import math
from datetime import date, timedelta

import frappe
from frappe.utils import cint, flt, getdate, now_datetime, today

TREE, PER_HA, PER_PLANT, PER_CUT, MANUAL = "Tree model", "Per hectare", "Per plant", "Per cut", "Manual"
METHODS = (TREE, PER_HA, PER_PLANT, PER_CUT, MANUAL)
ONCE, CONTINUOUS, INTERVAL = "Once", "Continuous", "Interval"
SOURCE = "Model"
RUNNING = ("Active", "Harvesting")
PLANNED_HORIZON_WEEKS = 52  # a Planned cycle is forecast once its harvest is this close
FIELD_CROP = "Production Field Crop"
VARIETY = "Production Variety"
FORECAST = "Crop Forecast"


# ---------------------------------------------------------------- pure: weeks and spreads

def monday(d) -> date:
	d = getdate(d)
	return d - timedelta(days=d.weekday())


def spread(total: float, pattern: str, start, window_weeks: int = 1, interval_weeks: int = 0) -> dict:
	"""{monday: qty} laying `total` out by the harvest pattern from `start`. Pure.

	Once: one week, or two halves when the window is two weeks or more. Continuous: flat over the window.
	Interval: one pick at each interval within the window (the start week when the interval is longer)."""
	total = flt(total)
	if total <= 0 or not start:
		return {}
	m = monday(start)
	window_weeks = max(cint(window_weeks), 1)
	if pattern == CONTINUOUS:
		weeks = [m + timedelta(weeks=i) for i in range(window_weeks)]
	elif pattern == INTERVAL and cint(interval_weeks) > 0:
		weeks = [m + timedelta(weeks=i) for i in range(0, window_weeks, cint(interval_weeks))]
	else:  # Once (and an Interval with no interval)
		weeks = [m, m + timedelta(weeks=1)] if window_weeks >= 2 else [m]
	share = total / len(weeks)
	out = {}
	for w in weeks:
		out[w] = out.get(w, 0.0) + share
	return out


def cut_weeks(start, flushes=None, n_cuts=0, weeks_between=0) -> list[tuple[date, float]]:
	"""[(monday, per-plant yield)] of each cut. From the flush table ([{weeks_after_first_flush, stems_per_plant}])
	when there is one, else `n_cuts` cuts `weeks_between` apart (per-plant yield None: the caller's per-cut figure). Pure."""
	m = monday(start)
	rows = [r for r in (flushes or []) if flt(r.get("stems_per_plant")) > 0]
	if rows:
		return sorted(((m + timedelta(weeks=cint(r.get("weeks_after_first_flush"))), flt(r.get("stems_per_plant")))
			for r in rows), key=lambda x: x[0])
	n = max(cint(n_cuts), 0)
	step = max(cint(weeks_between), 1)
	return [(m + timedelta(weeks=i * step), None) for i in range(n)]


def apply_losses(total: float, losses_pct: float) -> float:
	return max(flt(total) * (1 - min(max(flt(losses_pct), 0), 100) / 100.0), 0.0)


def kg_per_plant_at(yield_by_age, age_years: float) -> float:
	"""The yield-by-age band the age falls in (the highest age_years not above the age). Pure."""
	rows = sorted(((flt(r.get("age_years")), flt(r.get("kg_per_plant"))) for r in yield_by_age or []), key=lambda r: r[0])
	kg = 0.0
	for age, v in rows:
		if age <= age_years:
			kg = v
	return kg


def scale(weeks: dict, factor: float) -> dict:
	return {w: q * factor for w, q in weeks.items()}


# ---------------------------------------------------------------- pure: what a method needs

def flush_data(v: dict) -> bool:
	"""The variety has the numbers to forecast per cut."""
	v = v or {}
	if any(flt(r.get("stems_per_plant")) > 0 for r in v.get("flushes") or []):
		return True
	return (flt(v.get("stems_per_cut")) > 0 or flt(v.get("stems_per_plant_life")) > 0) and cint(v.get("total_flushes")) > 0


def missing_inputs(method: str, crop: dict, varieties: list[dict]) -> str | None:
	"""What a method lacks for a crop (with its varieties), or None when it can run. Pure.

	`crop`: {tree_yield_model, flushes_per_planting}; each variety: {expected_yield_per_ha, expected_yield_per_plant,
	yield_by_age, flushes, stems_per_cut, stems_per_plant_life, total_flushes}."""
	crop = crop or {}
	vs = varieties or []
	if method == MANUAL:
		return None
	if method == TREE:
		if not cint(crop.get("tree_yield_model")):
			return "The crop does not have the tree yield model property."
		if not any(v.get("yield_by_age") for v in vs):
			return "No variety has a yield-by-age table."
		return None
	if method == PER_HA:
		return None if any(flt(v.get("expected_yield_per_ha")) > 0 for v in vs) else "No variety has an expected yield per ha."
	if method == PER_PLANT:
		return None if any(flt(v.get("expected_yield_per_plant")) > 0 for v in vs) else \
			"No variety has an expected yield per plant."
	if method == PER_CUT:
		ok = any(flush_data({**v, "total_flushes": cint(v.get("total_flushes")) or cint(crop.get("flushes_per_planting"))})
			for v in vs)
		return None if ok else "No variety has a flush table or stems per cut with a number of flushes."
	return "Unknown method."


def default_method(crop: dict, varieties: list[dict]) -> str:
	"""The method the crop's own data points to. Pure."""
	crop = crop or {}
	vs = varieties or []
	if cint(crop.get("tree_yield_model")):
		return TREE
	if cint(crop.get("has_flushes")) or any(flush_data(v) for v in vs):
		return PER_CUT
	if any(flt(v.get("expected_yield_per_ha")) > 0 for v in vs):
		return PER_HA
	if any(flt(v.get("expected_yield_per_plant")) > 0 for v in vs):
		return PER_PLANT
	return MANUAL


# ---------------------------------------------------------------- reading crops and varieties

def _has(doctype, field) -> bool:
	return frappe.get_meta(doctype).has_field(field)


def crop_config(field_crop: str) -> dict:
	"""The crop's forecast settings and the properties the methods read."""
	from upande_production.production.logic import crop_properties as cp

	fields = [f for f in ("forecast_method", "forecast_losses_pct", "forecast_samples_correct", "flushes_per_planting",
		"weeks_between_cuts", "harvest_uom", "crop_name") if _has(FIELD_CROP, f)]
	row = frappe.db.get_value(FIELD_CROP, field_crop, fields, as_dict=True) or {}
	props = cp.properties_of(field_crop)
	return {**row, "name": field_crop, "tree_yield_model": props.get("tree_yield_model"), "has_flushes": props.get("has_flushes")}


VARIETY_FIELDS = ("name", "variety_name", "crop", "field_crop", "item", "enabled", "forecast_method", "expected_yield_per_ha",
	"expected_yield_per_plant", "plants_per_ha", "plants_per_m2", "harvest_pattern", "harvest_interval_weeks",
	"harvest_window_weeks", "harvest_window_days", "weeks_to_first_harvest", "days_to_first_harvest",
	"stems_per_cut", "stems_per_plant_life", "total_flushes", "field_losses_pct", "growing_cycle_type",
	"biennial_off_factor", "on_years")


def variety_data(name: str) -> dict:
	fields = [f for f in VARIETY_FIELDS if f == "name" or _has(VARIETY, f)]
	v = dict(frappe.db.get_value(VARIETY, name, fields, as_dict=True) or {})
	if not v:
		return {}
	v["flushes"] = frappe.get_all("Production Variety Flush", filters={"parent": name, "parenttype": VARIETY},
		fields=["flush_number", "weeks_after_first_flush", "stems_per_plant"], order_by="flush_number asc")
	v["yield_by_age"] = frappe.get_all("Production Variety Yield Age", filters={"parent": name, "parenttype": VARIETY},
		fields=["age_years", "kg_per_plant"], order_by="age_years asc")
	return v


def crop_varieties(field_crop: str) -> list[dict]:
	names = frappe.get_all(VARIETY, filters={"field_crop": field_crop, "enabled": 1}, pluck="name", order_by="variety_name asc")
	return [variety_data(n) for n in names]


def variety_for(cyc, varieties: list[dict]) -> dict:
	"""The cycle's variety: by name, else by item, else the crop's only variety."""
	if cyc.get("variety"):
		hit = next((v for v in varieties if v.get("name") == cyc.variety), None)
		return hit or variety_data(cyc.variety)
	if cyc.get("item"):
		hit = next((v for v in varieties if v.get("item") == cyc.item), None)
		if hit:
			return hit
	return varieties[0] if len(varieties) == 1 else {}


def method_for(crop: dict, variety: dict | None, varieties: list[dict]) -> str:
	"""The variety's override, else the crop's method, else what its data points to."""
	return (variety or {}).get("forecast_method") or crop.get("forecast_method") or default_method(crop, varieties)


# ---------------------------------------------------------------- one cycle

def _window(cyc, v) -> tuple[date | None, int]:
	"""(expected harvest start, window in weeks) of a cycle."""
	start = getdate(cyc.expected_harvest_start) if cyc.get("expected_harvest_start") else None
	if not start and cyc.get("start_date"):
		wk = cint(v.get("weeks_to_first_harvest")) or (cint(v.get("days_to_first_harvest")) // 7)
		start = getdate(cyc.start_date) + timedelta(weeks=wk) if wk else None
	weeks = cint(v.get("harvest_window_weeks")) or int(math.ceil(cint(v.get("harvest_window_days")) / 7.0))
	if cyc.get("expected_harvest_start") and cyc.get("expected_harvest_end"):
		span = (getdate(cyc.expected_harvest_end) - getdate(cyc.expected_harvest_start)).days
		weeks = max(int(math.ceil((span + 1) / 7.0)), 1)
	return start, max(weeks, 1)


def _roll_forward(start: date, window: int, pattern: str, on: date) -> date:
	"""A perennial cycle harvested year after year: its next harvest window that has not ended by `on`."""
	if pattern == ONCE or not start:
		return start
	while start + timedelta(weeks=window) <= on:
		start = start + timedelta(weeks=52)
	return start


def _plants(cyc, unit, v) -> float:
	n = cint(cyc.get("plant_count")) or cint(unit.get("plant_count"))
	if n:
		return float(n)
	area = flt(cyc.get("area_ha")) or flt(unit.get("area_ha"))
	if area and flt(v.get("plants_per_ha")):
		return area * flt(v["plants_per_ha"])
	if area and flt(v.get("plants_per_m2")):
		return area * 10000 * flt(v["plants_per_m2"])
	return 0.0


def biennial(v: dict, year: int) -> float:
	"""The variety's on/off-year factor for a harvest year: 1 in an on year, biennial_off_factor in an off year,
	1 when the variety does not alternate (no factor or no on years)."""
	off, on = flt(v.get("biennial_off_factor")), str(v.get("on_years") or "")
	if not (off > 0 and on in ("Even", "Odd")):
		return 1.0
	return 1.0 if (cint(year) % 2 == 0) == (on == "Even") else off


def _tree_estimate(tree, cyc, unit, v, start, window):
	"""(estimate | None, why) of the tree model for one cycle's harvest season (see avocadoapi.season_estimate).
	`tree` is the section's context from tree_context()."""
	from upande_production.api import avocadoapi

	blk = tree["blocks"].get(cyc.get("unit"))
	if not blk:
		why = tree["unsized"].get(cyc.get("unit"))
		return None, f"the tree model has no block for unit {cyc.get('unit')}" + (f" ({why})" if why else "")
	part = next((p for p in blk.get("cycles") or [] if p["cycle"] == cyc.get("name")), None)
	trees = (part or {}).get("plants") or cint(cyc.get("plant_count")) or _plants(cyc, unit, v)
	year = (part or {}).get("planting_year") or (getdate(cyc["planting_date"]).year if cyc.get("planting_date") else None) \
		or blk.get("planting_year")
	end = start + timedelta(weeks=window) - timedelta(days=1)
	est = avocadoapi.season_estimate(tree["model"], tree["curves"], cyc.get("variety") or blk.get("variety"), trees,
		year, start.year, start, end, count=tree["counts"].get(blk["name"]), on_date=tree.get("on"),
		cal=tree.get("cal", 1.0), keep=tree.get("keep", 1.0))
	if est is None:
		return None, f"the tree model cannot size block {blk['name']} (no planting year or yield-by-age table)"
	return est, None


def _age_years(cyc, on: date) -> float:
	planted = cyc.get("planting_date") or cyc.get("start_date")
	return max((on - getdate(planted)).days / 365.25, 0.0) if planted else 0.0


def plan_cycle(cyc, unit, crop: dict, v: dict, varieties: list[dict], on=None, tree=None, sample=None) -> dict:
	"""{method, total, weeks {monday: qty}, uom, season, basis} for one cycle, or {method, skip: reason}.

	`tree` the section's tree model context (tree_context) for the Tree model; `sample` the newest yield sample
	({est_unit_yield, sample_date}) when the crop lets samples correct the forecast."""
	on = getdate(on or today())
	method = method_for(crop, v, varieties)
	if method == MANUAL:
		return {"method": method, "skip": "The method is Manual: typed in by hand."}
	missing = missing_inputs(method, crop, [v] if v else [])
	if missing:
		return {"method": method, "skip": missing}
	pattern = cyc.get("harvest_pattern") if cyc.get("harvest_pattern") in (ONCE, CONTINUOUS, INTERVAL) else \
		(v.get("harvest_pattern") or ONCE)
	start, window = _window(cyc, v)
	if not start:
		return {"method": method, "skip": "The cycle has no expected harvest date."}
	start = _roll_forward(start, window, pattern, on)
	uom = "Kg"
	basis = []
	weeks: dict = {}
	tree_fallback = None
	if method == PER_CUT:
		plants = _plants(cyc, unit, v)
		if not plants:
			return {"method": method, "skip": "The cycle has no plant count, area x plants per ha or plants per m2."}
		n = cint(v.get("total_flushes")) or cint(crop.get("flushes_per_planting"))
		between = cint(crop.get("weeks_between_cuts")) or cint(v.get("harvest_interval_weeks"))
		per_cut = flt(v.get("stems_per_cut")) or (flt(v.get("stems_per_plant_life")) / n if n else 0)
		for wk, per_plant in cut_weeks(start, v.get("flushes"), n, between):
			if wk + timedelta(weeks=1) <= monday(on):
				continue  # a cut already past
			weeks[wk] = weeks.get(wk, 0.0) + plants * flt(per_plant if per_plant is not None else per_cut)
		total = sum(weeks.values())
		uom = crop.get("harvest_uom") or "Stems"
		basis.append(f"{plants:g} plants x yield per cut over {len(weeks)} cut(s)")
	else:
		if method == TREE:
			est, why = _tree_estimate(tree, cyc, unit, v, start, window) if tree else (None, "the tree model did not run")
			if est is not None:
				total = flt(est["kg"])
				basis.append(f"tree model, {est['evidence']}: {est['basis']}")
				if est["evidence"] == "yield sample":
					sample = None  # already the evidence: not applied twice
				if total <= 0:
					return {"method": method, "skip": f"The tree model sizes it at 0 kg: {est['basis']}."}
			else:
				tree_fallback = why
				basis.append(why)
				plants = _plants(cyc, unit, v)
				age = _age_years(cyc, start)
				kg = kg_per_plant_at(v.get("yield_by_age"), age)
				swing = biennial(v, start.year)
				total = plants * kg * swing
				basis.append(f"season {start.year}: {plants:g} trees x {kg:g} kg per tree at {age:.1f} years"
					+ (f" x{swing:g} ({start.year} is an off year)" if swing != 1 else ""))
		elif method == PER_HA:
			area = flt(cyc.get("area_ha")) or flt(unit.get("area_ha"))
			if not area:
				return {"method": method, "skip": "The cycle and its unit have no area."}
			total = area * flt(v.get("expected_yield_per_ha"))
			basis.append(f"{area:g} ha x {flt(v.get('expected_yield_per_ha')):g} per ha")
		else:  # PER_PLANT
			plants = _plants(cyc, unit, v)
			if not plants:
				return {"method": method, "skip": "The cycle has no plant count, area x plants per ha or plants per m2."}
			total = plants * flt(v.get("expected_yield_per_plant"))
			basis.append(f"{plants:g} plants x {flt(v.get('expected_yield_per_plant')):g} per plant")
		if sample and flt(sample.get("est_unit_yield")) > 0 and getdate(sample.get("sample_date")) >= getdate(cyc.get("start_date") or "1900-01-01"):
			if total:
				weeks = scale(weeks, flt(sample["est_unit_yield"]) / total) if weeks else weeks
			total = flt(sample["est_unit_yield"])
			basis.append(f"replaced by the yield sample of {sample.get('sample_date')} ({total:g})")
		if not weeks:
			weeks = spread(total, pattern, start, window, cint(v.get("harvest_interval_weeks")))
			basis.append(f"{pattern} from {monday(start)} over {window} week(s)")
	losses = flt(crop.get("forecast_losses_pct")) or flt(v.get("field_losses_pct"))
	if losses:
		weeks = scale(weeks, (100 - min(losses, 100)) / 100.0)
		basis.append(f"less {losses:g}% losses")
	weeks = {w: round(q, 2) for w, q in weeks.items() if q > 0}
	if not weeks:
		return {"method": method, "skip": "The method gives nothing to harvest (zero yield or no cut ahead)."}
	season = min(weeks).isocalendar()[0]
	out = {"method": method, "total": round(sum(weeks.values()), 2), "weeks": weeks, "uom": uom, "season": season,
		"basis": "; ".join(basis)}
	if tree_fallback:
		out["tree_fallback"] = tree_fallback
	return out


# ---------------------------------------------------------------- writing

def merge_weeks(existing: list[dict], generated: dict) -> list[dict]:
	"""The forecast's new week rows: overridden weeks kept (their generated figure refreshed), every other week the
	generated figure. Pure over dicts with week_start, overridden, override_qty, note, generated_qty."""
	kept = {}
	for r in existing or []:
		if cint(r.get("overridden")):
			kept[getdate(r["week_start"])] = dict(r)
	out = []
	for w in sorted(set(generated) | set(kept)):
		if w in kept:
			row = kept[w]
			row["generated_qty"] = flt(generated.get(w))
			out.append(row)
		else:
			out.append({"week_start": w, "generated_qty": flt(generated[w]), "overridden": 0, "override_qty": 0, "note": None})
	return out


def _write(cyc, unit, plan) -> tuple[str, str]:
	"""(name, "written" | "locked") of the cycle's forecast for the plan's season."""
	name = frappe.db.get_value(FORECAST, {"unit": cyc.unit, "cycle": cyc.name, "season": plan["season"]})
	doc = frappe.get_doc(FORECAST, name) if name else frappe.new_doc(FORECAST)
	if name and cint(doc.locked):
		return name, "locked"
	rows = merge_weeks([r.as_dict() for r in doc.get("weeks") or []], plan["weeks"])
	doc.update({"unit": cyc.unit, "crop": cyc.crop or unit.get("crop"), "field_crop": cyc.field_crop, "sub_crop": cyc.get("sub_crop"),
		"cycle": cyc.name, "season": plan["season"], "farm": unit.get("farm"), "source": SOURCE, "method": plan["method"],
		"uom": plan["uom"], "generated_on": now_datetime(), "basis": plan["basis"]})
	doc.set("weeks", [])
	for r in rows:
		doc.append("weeks", {k: r.get(k) for k in ("week_start", "generated_qty", "overridden", "override_qty", "note",
			"expected_qty") if k in r})
	doc.flags.ignore_permissions = True
	doc.flags.forecast_generator = True
	doc.save()
	return doc.name, "written"


# ---------------------------------------------------------------- reading the cycles and their evidence

def _cycles(crop=None, farm=None, unit=None):
	"""Cycles to forecast: running ones, and Planned ones whose harvest is near; on units that are not retired."""
	filters = {"status": ("in", [*RUNNING, "Planned"]), "field_crop": ("is", "set")}
	if crop:
		if frappe.db.exists(FIELD_CROP, crop) and not frappe.db.exists("Production Section", crop):
			filters["field_crop"] = crop
		elif frappe.db.exists("Production Section", crop):
			filters["crop"] = crop
		else:
			filters["field_crop"] = crop
	if unit:
		filters["unit"] = unit
	fields = ["name", "unit", "crop", "field_crop", "sub_crop", "variety", "item", "status", "start_date", "planting_date",
		"expected_harvest_start", "expected_harvest_end", "area_ha", "plant_count", "harvest_pattern"]
	rows = frappe.get_all("Production Crop Cycle", filters=filters, fields=fields, order_by="unit asc, start_date asc",
		limit_page_length=0)
	units = {u.name: u for u in frappe.get_all("Production Unit", filters={"name": ("in", list({r.unit for r in rows}) or [""])},
		fields=["name", "crop", "farm", "status", "is_group", "area_ha", "plant_count", "avocado_block_code"], limit_page_length=0)}
	horizon = getdate(today()) + timedelta(weeks=PLANNED_HORIZON_WEEKS)
	out = []
	for r in rows:
		u = units.get(r.unit)
		if not u or u.status == "Retired" or cint(u.is_group):
			continue
		if farm and u.farm != farm:
			continue
		if r.status == "Planned" and not (r.expected_harvest_start and getdate(r.expected_harvest_start) <= horizon):
			continue
		out.append((r, u))
	return out


def tree_context(section, on=None) -> dict | None:
	"""The tree model's inputs for one section, read once per run: model, blocks by unit (from the Production Units
	and their cycles), curves, per-tree evidence, calibration; None when the model cannot run (logged)."""
	try:
		from upande_production.api import avocado_model, avocadoapi

		with avocado_model.scope(section):
			model = avocado_model.load_model(section)
			blocks, _source, unsized = avocadoapi._read_blocks(["to_infill"], with_unsized=True)
			names = {b["name"] for b in blocks}
			history = avocadoapi._history()
			return {
				"model": model,
				"blocks": {b.get("unit") or b["name"]: b for b in blocks},
				"unsized": {u["unit"]: u["issue"] for u in unsized if u.get("unit")},
				"curves": avocadoapi.yield_curve(avocadoapi._harvest_rows(names), blocks, model),
				"counts": avocadoapi._latest_counts(),
				"cal": avocadoapi.season_calibration(avocadoapi._calibration_seasons(history))["factor"],
				"keep": avocadoapi._keep(avocadoapi.DEFAULT_DROP_PCT),
				"on": on,
			}
	except Exception as e:
		frappe.local.message_log = []  # no model settings: the trees' own curve is used
		frappe.logger("upande_production").warning(f"forecast: the tree model for {section} did not run: {e}")
		return None


def _newest_sample(cyc):
	return frappe.db.get_value("Yield Sample", {"cycle": cyc.name, "est_unit_yield": (">", 0)},
		["est_unit_yield", "sample_date"], order_by="sample_date desc, creation desc", as_dict=True)


def generate(crop=None, farm=None, unit=None, on=None) -> dict:
	"""Write the forecasts of the cycles in scope (a section or field crop, a farm, a unit). Returns a summary:
	{written, locked, skipped: [{cycle, unit, method, reason}], by_method: {method: total}}."""
	summary = {"written": [], "locked": [], "skipped": [], "by_method": {}, "by_crop": {}, "tree_fallback": []}
	crops, varieties, trees = {}, {}, {}
	pairs = _cycles(crop, farm, unit)
	for cyc, u in pairs:
		if cyc.field_crop not in crops:
			crops[cyc.field_crop] = crop_config(cyc.field_crop)
			varieties[cyc.field_crop] = crop_varieties(cyc.field_crop)
		c = crops[cyc.field_crop]
		v = variety_for(cyc, varieties[cyc.field_crop])
		tree = None
		if method_for(c, v, varieties[cyc.field_crop]) == TREE:
			if cyc.crop not in trees:
				trees[cyc.crop] = tree_context(cyc.crop, on)
			tree = trees[cyc.crop]
		sample = _newest_sample(cyc) if cint(c.get("forecast_samples_correct")) else None
		plan = plan_cycle(cyc, u, c, v, varieties[cyc.field_crop], on=on, tree=tree, sample=sample)
		if plan.get("skip"):
			summary["skipped"].append({"cycle": cyc.name, "unit": cyc.unit, "method": plan["method"], "reason": plan["skip"]})
			continue
		if plan.get("tree_fallback"):
			summary["tree_fallback"].append({"cycle": cyc.name, "unit": cyc.unit, "reason": plan["tree_fallback"]})
		name, what = _write(cyc, u, plan)
		summary[what].append(name)
		if what == "written":
			summary["by_method"][plan["method"]] = round(summary["by_method"].get(plan["method"], 0) + plan["total"], 2)
			key = f"{cyc.field_crop} ({plan['method']}, {plan['uom']})"
			summary["by_crop"][key] = round(summary["by_crop"].get(key, 0) + plan["total"], 2)
	return summary


def weekly_regenerate():
	"""Scheduler (Mondays): regenerate every unlocked forecast. Logged, never raised."""
	try:
		s = generate()
		frappe.db.commit()
		frappe.logger("upande_production").info(
			f"forecast regenerate: {len(s['written'])} written, {len(s['locked'])} locked, {len(s['skipped'])} skipped")
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="Forecast regenerate", message=frappe.get_traceback())
