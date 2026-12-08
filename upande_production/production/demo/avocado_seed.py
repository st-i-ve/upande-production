"""Idempotent demo data for the avocado forecast pages (Mutara, 2026 season).

bench --site mutara.local execute upande_production.production.demo.avocado_seed.run

Fills the generic records the tree-model pages read so every section of the five pages has
content: dry matter visits rising through the 24% export floor (Dry Matter Tests), the
delivered early crop's picks and grade split (Production Harvest, Harvest Grading Log), the
seasons before it (Production Harvest period totals), typed forecasts (Manual Crop Forecasts),
a season budget (ERPNext Budget), fruit counts (Yield Samples), sick trees and gaps (on the
Production Units) and the picker crew. The blocks are the real surveyed units.

Every invented figure is in DEMO below. Dates are relative to today so the data
never goes stale: dry matter visits are the last eight weeks, the early crop is
fixed to May-June of the season.
"""

import random

import frappe
from frappe.utils import add_days, flt, getdate, nowdate

DEMO = {
	"seed": 20261028,
	"farm": "Mutara",
	"season": 2026,
	"price_per_kg": 95,
	"crew_available": 14,  # pickers on the avocado harvest teams (the crew now comes from the teams)
	# The blocks are the surveyed Phase 1 / Phase 2 units (see real_blocks); their master data, dry matter
	# visits, fruit counts, delivered history, typed forecasts and bad harvest row are derived from them by
	# _load() with the figures in BASE["avocado"]. Filled in at the start of run():
	"blocks": {}, "dry_matter": {}, "fruit_counts": {}, "history": {}, "early_estimates": {}, "typed_forecasts": {},
	"bad_harvest": {},
	"dm_visits": 8,
	"size_offsets": {14: -0.5, 16: -0.2, 18: 0.2, 20: 0.5},
	# Delivered history windows: the late crop of the year before and this year's early crop, with a per-block
	# shift in days so the blocks do not all pick on the same Monday.
	"windows": {"late_2025": ("2025-09-01", "2025-10-20"), "early_2026": ("2026-05-11", "2026-06-20")},
	"window_shift_days": (0, 8),
	# Harvest logs for the early crop: picks per block, packed grade split, pickers.
	"harvest": {"picks": 8, "grade_1": 0.72, "grade_2": 0.20, "kg_per_picker_day": (470, 610),
				"fruit_weight_g": (205, 235), "dm_pct": (24.4, 26.8)},
	# Season budget (whole season): price per kg and each month's share of the season's target kg
	# (the target is a multiple of what the early crop delivered).
	"budget": {"price_per_kg": 105, "target_x_early": 2.3,
			   "months": [("May", 0.17), ("June", 0.21), ("August", 0.07), ("September", 0.17),
						  ("October", 0.24), ("November", 0.14)]},
}

from upande_production.production.demo import protocol_seed, real_blocks  # noqa: E402
from upande_production.production.demo.config import DEMO as BASE  # noqa: E402


def _load():
	"""Derive the per-block figures from the real blocks and BASE["avocado"] (deterministic per block)."""
	cfg = BASE["avocado"]
	every = real_blocks.avocado_blocks()
	# the blocks the pages show: those the tree model sizes from their cycles or plant counts
	blocks = {b["code"]: b for b in ([b for b in every if b["sized"]] or every)}
	active = [b for b in blocks.values() if b["active"]]
	DEMO["blocks"] = {c: {"variety": b["variety"], "area_ha": b["area"], "planting_year": b["planting_year"],
		"total_trees": b["trees"], "live_trees": b["live"], "sick_trees": b["sick"], "to_infill": b["infill"],
		"bearing_trees": b["bearing"], "item": b["item"]} for c, b in blocks.items()}
	sampled = real_blocks.chosen(cfg["sampled"], active)
	DEMO["dry_matter"], DEMO["fruit_counts"] = {}, {}
	for b in sampled:
		r = _rng(f"load:{b['code']}")
		DEMO["dry_matter"][b["code"]] = (round(r.uniform(*cfg["dm_start"]), 1), round(r.uniform(*cfg["dm_gain"]), 2))
		fc = cfg["fruit_count"]
		DEMO["fruit_counts"][b["code"]] = (round(r.uniform(*fc["per_tree"])), round(r.uniform(*fc["weight_g"])), fc["drop_pct"])
	DEMO["history"], DEMO["early_estimates"], DEMO["typed_forecasts"] = {}, {}, {}
	w = DEMO["windows"]
	for b in active:
		r = _rng(f"history:{b['code']}")
		kpt = cfg["kg_per_tree"]
		shift = r.randint(*DEMO["window_shift_days"])
		# a block whose flowering is deliberately late (protocol_seed) starts picking that many weeks later
		# and finishes with the rest, so the estate's monthly totals stay inside the budget months
		start_lag = 7 * protocol_seed.DEMO["avocado_flowering_late"].get(real_blocks.avocado_unit(b["code"]), 0)
		bearing = b["bearing"]
		late_s, late_e = (str(add_days(getdate(d), shift)) for d in w["late_2025"])
		early_s, early_e = (str(add_days(getdate(d), shift + lag)) for d, lag in zip(w["early_2026"], (start_lag, 0)))
		early_kg = round(bearing * r.uniform(*kpt["early_2026"]), -2)
		DEMO["history"][b["code"]] = {
			(2024, "Year"): (round(bearing * r.uniform(*kpt["year_2024"]), -2), None, None),
			(2025, "Late"): (round(bearing * r.uniform(*kpt["late_2025"]), -2), late_s, late_e),
			(2026, "Early"): (early_kg, early_s, early_e),
		}
		DEMO["early_estimates"][b["code"]] = round(early_kg * cfg["early_estimate_share"], -2)
		DEMO["typed_forecasts"][b["code"]] = round(early_kg * cfg["typed_forecast_share"] * r.uniform(0.95, 1.05), -2)
	first = next(iter(DEMO["history"]), None)
	DEMO["bad_harvest"] = {"block": list(DEMO["history"])[1] if len(DEMO["history"]) > 1 else first,
						   "days_ago": 150, "kg": 9000, "pickers": 6}


from upande_production.api.avocado_model import load_model, scope as with_scope  # noqa: E402

SEED_TAG = "Demo (avocado_seed)"  # in the notes of every record this seed makes, so a rerun finds its own


def _rng(key):
	return random.Random(f"{DEMO['seed']}:{key}")


def _unit(code):
	return real_blocks.avocado_unit(code)


def _tag(key):
	return f"{SEED_TAG} {key}"


def _mine(doctype, key):
	return frappe.db.get_value(doctype, {"notes": _tag(key)}, "name")


def seed_blocks():
	"""Sick trees, gaps and the planting date of each block: on its Production Unit and running cycle."""
	for code, spec in DEMO["blocks"].items():
		unit = _unit(code)
		if not unit:
			continue
		frappe.db.set_value("Production Unit", unit, {"sick_plants": spec["sick_trees"], "gaps_to_infill": spec["to_infill"]},
			update_modified=False)
		planted = f"{spec['planting_year']}-01-01"
		for cyc in frappe.get_all("Production Crop Cycle", filters={"unit": unit, "status": ("in", ["Active", "Harvesting"]),
				"planting_date": ("is", "not set")}, pluck="name"):
			frappe.db.set_value("Production Crop Cycle", cyc, "planting_date", planted, update_modified=False)


def _dm(start, gain, i, size):
	return round(start + gain * i + DEMO["size_offsets"][size], 2)


def seed_dry_matter():
	"""Eight weekly visits per sampled block ending a week ago, a Dry Matter Test each with four fruit sizes. Dates
	are relative to today, so the seed's own tests that no longer fall on a wanted date are dropped and the missing
	ones written; a second run on the same day changes nothing."""
	today = getdate(nowdate())
	n = DEMO["dm_visits"]
	wanted = {}
	for k, (block, (start, gain)) in enumerate(DEMO["dry_matter"].items()):
		unit = _unit(block)
		if not unit:
			continue
		later = 4 if k % 2 else 0  # every other block was visited again a few days ago, so not all are due
		for i in range(n):
			date = str(add_days(today, -7 * (n - i) + later))
			wanted[(unit, date)] = [(size, _dm(start, gain, i, size)) for size in DEMO["size_offsets"]]
	for t in frappe.get_all("Dry Matter Test", filters={"notes": ("like", f"{SEED_TAG}%")},
			fields=["name", "unit", "test_date"], limit_page_length=0):
		if (t.unit, str(t.test_date)) not in wanted:
			frappe.delete_doc("Dry Matter Test", t.name, force=True, ignore_permissions=True)
	made = 0
	for (unit, date), sizes in wanted.items():
		if frappe.db.exists("Dry Matter Test", {"unit": unit, "test_date": date, "notes": ("like", f"{SEED_TAG}%")}):
			continue
		frappe.get_doc({
			"doctype": "Dry Matter Test", "unit": unit, "test_date": date, "notes": _tag(f"dm {unit} {date}"),
			"samples": [{"sample_no": i, "count_size": size, "dry_matter_pct": dm}
				for i, (size, dm) in enumerate(sizes, start=1)],
		}).insert(ignore_permissions=True)
		made += 1
	return made


def seed_fruit_counts():
	"""A fruit count a week ago on each sampled block: a Yield Sample on 40 trees with the fruit per tree and weight."""
	today = getdate(nowdate())
	made = 0
	for block, (fpt, grams, drop) in DEMO["fruit_counts"].items():
		unit, key = _unit(block), f"count {block}"
		if not unit or _mine("Yield Sample", key):
			continue
		frappe.get_doc({
			"doctype": "Yield Sample", "sample_date": add_days(today, -7), "unit": unit, "sample_basis": "Trees",
			"sample_size": 40, "sampled_yield": round(40 * fpt * grams / 1000.0, 1), "uom": "Kg",
			"count_per_plant": fpt, "avg_piece_weight_g": grams, "expected_loss_pct": drop, "notes": _tag(key),
		}).insert(ignore_permissions=True)
		made += 1
	return made


def seed_history():
	"""Delivered seasons before the picks: 2024 as one year, the 2025 late crop. Each one Production Harvest for its
	period (harvest_date .. harvest_to); the 2026 early crop is its picks (seed_harvest_logs)."""
	made = 0
	for block, parts in DEMO["history"].items():
		unit = _unit(block)
		if not unit:
			continue
		trees = DEMO["blocks"][block]["bearing_trees"]
		for (year, part), (kg, start, end) in parts.items():
			if (year, part) == (DEMO["season"], "Early"):
				continue
			key = f"history {block} {year} {part}"
			vals = {"harvest_date": start or f"{year}-01-01", "harvest_to": end or f"{year}-12-31", "qty": kg}
			name = _mine("Production Harvest", key)
			if name:
				frappe.db.set_value("Production Harvest", name, vals, update_modified=False)
				continue
			frappe.get_doc({
				"doctype": "Production Harvest", "unit": unit, "item": DEMO["blocks"][block]["item"], "uom": "Kg",
				"plants_harvested": trees, "flowering_season": "" if part == "Year" else part,
				"price_per_uom": DEMO["price_per_kg"], "notes": _tag(key), **vals,
			}).insert(ignore_permissions=True)
			made += 1
	return made


def _ensure_grades():
	from upande_production.patches.retire_avocado_doctypes import ensure_grades

	ensure_grades(load_model()["crop"])


def seed_harvest_logs():
	"""The 2026 early crop, picked: eight Production Harvests per block (pickers, trees, crates, fruit weight, dry
	matter) and the packed grade split of each (a Harvest Grading Log), plus one bad row (several days keyed as one)."""
	h = DEMO["harvest"]
	season = DEMO["season"]
	_ensure_grades()
	made = 0
	for block, parts in DEMO["history"].items():
		unit = _unit(block)
		if not unit or (season, "Early") not in parts:
			continue
		kg_total, start, end = parts[(season, "Early")]
		spec = DEMO["blocks"][block]
		d0, d1 = getdate(start), getdate(end)
		span = (d1 - d0).days
		r = _rng(f"harvest:{block}")
		# Even-ish picks, heavier in the middle, scaled to the delivered total.
		weights = [1 + 0.6 * (1 - abs(i - (h["picks"] - 1) / 2) / ((h["picks"] - 1) / 2))
				   for i in range(h["picks"])]
		scale = kg_total / sum(weights)
		for i in range(h["picks"]):
			day = add_days(d0, round(span * i / (h["picks"] - 1)))
			key = f"harvest {block} {i}"
			kg = round(weights[i] * scale, 0)
			rate = r.uniform(*h["kg_per_picker_day"])
			grams, dm = round(r.uniform(*h["fruit_weight_g"])), round(r.uniform(*h["dm_pct"]), 1)
			g1 = round(kg * h["grade_1"] * r.uniform(0.96, 1.04), 0)
			g2 = round(kg * h["grade_2"] * r.uniform(0.95, 1.05), 0)
			have = _mine("Production Harvest", key)
			if have:
				if getdate(frappe.db.get_value("Production Harvest", have, "harvest_date")) != getdate(day):
					frappe.db.set_value("Production Harvest", have, "harvest_date", day, update_modified=False)
				continue
			frappe.get_doc({
				"doctype": "Production Harvest", "harvest_date": day, "unit": unit, "item": spec["item"], "qty": kg,
				"uom": "Kg", "flowering_season": "Early", "plants_harvested": round(spec["bearing_trees"] / h["picks"]),
				"pickers": max(round(kg / rate), 1), "containers": round(kg / 380), "avg_piece_weight_g": grams,
				"dry_matter_pct": dm, "price_per_uom": DEMO["price_per_kg"], "notes": _tag(key),
			}).insert(ignore_permissions=True)
			frappe.get_doc({
				"doctype": "Harvest Grading Log", "unit": unit, "item": spec["item"], "grading_date": day,
				"received_kg": kg, "lines": [{"grade": "Grade 1", "kg": g1}, {"grade": "Grade 2", "kg": g2}],
				"rejects_kg": max(kg - g1 - g2, 0), "reject_reason": "Undersize", "notes": _tag(key),
			}).insert(ignore_permissions=True)
			made += 1
	bad = DEMO["bad_harvest"]
	unit, key = _unit(bad["block"]), f"harvest bad {bad['block']}"
	if bad.get("block") in DEMO["blocks"] and unit and not _mine("Production Harvest", key):
		frappe.get_doc({
			"doctype": "Production Harvest", "harvest_date": add_days(getdate(nowdate()), -bad["days_ago"]),
			"unit": unit, "item": DEMO["blocks"][bad["block"]]["item"], "qty": bad["kg"], "uom": "Kg",
			"pickers": bad["pickers"], "notes": _tag(key),  # several days keyed as one row
		}).insert(ignore_permissions=True)
		made += 1
	return made


def seed_manual():
	"""Typed forecasts (Manual Crop Forecasts: the early crop's estimate and the whole season) and the season's
	budget (an ERPNext Budget on the crop group's cost centre, with its kilograms)."""
	from upande_production.api import avocadoapi
	from upande_production.production.logic import production_budget

	season = DEMO["season"]
	made = 0
	section = load_model()["crop"]
	with with_scope(section):
		for crop, per_block in (("Early", DEMO["early_estimates"]), ("Whole Season", DEMO["typed_forecasts"])):
			for block, kg in per_block.items():
				if not avocadoapi.block_row(block):
					continue
				_doc, created = avocadoapi.save_manual_entry(block, kg, season, crop, price_per_kg=DEMO["price_per_kg"])
				made += 1 if created else 0
	b = DEMO["budget"]
	early = sum(p[(season, "Early")][0] for p in DEMO["history"].values() if (season, "Early") in p)
	months = [{"month": month, "qty": round(early * b["target_x_early"] * share, -2)} for month, share in b["months"]]
	existed = production_budget._find(section, season)
	try:
		production_budget.save(section, season, months, b["price_per_kg"],
			notes="Season target agreed ahead of the early crop.")
		made += 0 if existed else 1
	except frappe.ValidationError as e:  # no fiscal year, cost centre or income account on this site
		frappe.local.message_log = []
		print(f"avocado_seed: no season budget ({e})")
	return made


# -- the generic forecast the pages and the overview read -------------------------------------------

BUYER = "Kakuzi Export"
COVER = (0.70, 0.90)  # buyer commitments cover this share of the forecast week


def mirror_forecast():
	"""The avocado forecast is the real generator's (logic/forecast.py, the crops' forecast methods: the avocado crop's
	Tree model). Returns the avocado section's {week: kg} over the unlocked generated forecasts."""
	from upande_production.api.avocado_model import load_model
	from upande_production.production.logic import forecast

	section = load_model()["crop"]
	forecast.generate(crop=section)
	total = {}
	for ws, q in frappe.db.sql("""select w.week_start, sum(w.expected_qty) from `tabCrop Forecast Week` w
			join `tabCrop Forecast` f on f.name = w.parent where f.crop = %s and f.source = 'Model' group by w.week_start""",
			section):
		total[str(ws)] = round(flt(q), 1)
	return total


def mirror_commitments(week_totals):
	"""Kakuzi Export commits 70-90% of each coming forecast week; replaces older avocado offers."""
	cust = frappe.db.get_value("Customer", {"customer_name": BUYER})
	if not cust:
		return 0
	monday = add_days(getdate(nowdate()), -getdate(nowdate()).weekday())
	keep, made = set(), 0
	for i, ws in enumerate(sorted(w for w in week_totals if getdate(w) > monday)[:6]):
		kg = week_totals[ws]
		cover = _rng(f"commit:{ws}").uniform(*COVER)
		vals = {"customer": cust, "crop": "Avocado", "item": "Hass Avocado", "week_start": ws,
				"committed_qty": round(kg * cover, -1), "uom": "Kg", "price_per_uom": DEMO["price_per_kg"],
				"status": "Confirmed" if i < 3 else "Open"}
		name = frappe.db.exists("Buyer Commitment", {"customer": cust, "item": "Hass Avocado", "week_start": ws})
		if name:
			frappe.db.set_value("Buyer Commitment", name, vals)
		else:
			name = frappe.get_doc({"doctype": "Buyer Commitment", **vals}).insert(ignore_permissions=True).name
			made += 1
		keep.add(name)
	for n in frappe.get_all("Buyer Commitment", filters={"crop": "Avocado"}, pluck="name"):
		if n not in keep:
			frappe.delete_doc("Buyer Commitment", n, force=True, ignore_permissions=True)
	return made


def seed_generic_mirror():
	totals = mirror_forecast()
	commitments = mirror_commitments(totals)
	return {"forecast_weeks": len(totals), "commitments_new": commitments}


def seed_prefs():
	frappe.defaults.set_user_default("avocado_forecast_mode", "automatic", user="Administrator")


def seed_crew():
	"""The crew is the active members of the avocado harvest teams. The main seed makes one team of six;
	a second team on another block tops the crew up to DEMO["crew_available"] distinct active pickers."""
	from upande_production.api import avocado
	from upande_production.api.avocado_model import load_model

	crop = load_model()["crop"]
	have = avocado.harvest_crew({"crop": crop})
	need = int(DEMO["crew_available"] - have)
	active = [b["name"] for b in real_blocks.active_avocado()]
	second = frappe.db.get_value("Harvest Team", {"team_number": "A2"})
	if second:  # an earlier run's team that still points at a retired block
		if frappe.db.get_value("Production Unit", frappe.db.get_value("Harvest Team", second, "unit"), "status") == "Retired" and len(active) > 1:
			frappe.db.set_value("Harvest Team", second, "unit", active[1], update_modified=False)
		return 0
	if need <= 0:
		return 0
	unit = active[1] if len(active) > 1 else (active[0] if active else None)
	on_teams = set(frappe.get_all("Harvest Team Member", pluck="employee"))
	pickers = [e for e in frappe.get_all("Employee", filters={"designation": "Casual Labourer", "status": "Active"},
		pluck="name", order_by="first_name, last_name") if e not in on_teams][:need]
	leader = frappe.db.get_value("Harvest Team", {"team_number": "1"}, "team_leader")
	if not (leader and pickers and unit):
		return 0
	frappe.get_doc({"doctype": "Harvest Team", "team_number": "A2", "team_leader": leader, "farm": DEMO["farm"],
		"unit": unit, "harvestors": [{"employee": e} for e in pickers]}).insert(ignore_permissions=True)
	return len(pickers)


def run(commit=True):
	frappe.flags.in_seed = True
	_load()
	out = {}
	seed_blocks()
	out["dry_matter_tests_created"] = seed_dry_matter()
	out["fruit_counts_created"] = seed_fruit_counts()
	out["history_totals_created"] = seed_history()
	out["harvests_created"] = seed_harvest_logs()
	out["manual_or_budget_created"] = seed_manual()
	out.update(seed_generic_mirror())
	seed_prefs()
	out["crew_added"] = seed_crew()
	if commit:
		frappe.db.commit()
	print(out)
	return out
