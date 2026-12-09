"""Retire the avocado-only doctypes of the "Avocado Yield" module: their rows are copied into the generic doctypes
every crop uses, then the doctypes (and the module, when nothing else is in it) are deleted.

    Avocado Yield Block         -> Production Unit (block code / name): area, trees, outline, farm where the unit
                                   has none; sick trees, gaps, spacing; a unit (and its running cycle) when the block
                                   has none
    Avocado Harvest Log         -> Production Harvest (one a pick) + Harvest Grading Log (its grade split)
    Avocado Yield History       -> the picks it sums are labelled with its crop (flowering_season Early / Late);
                                   a season with no picks becomes one Production Harvest for the period
                                   (harvest_date .. harvest_to)
    Avocado Fruit Count         -> Yield Sample counted on trees (count per plant, fruit weight, expected drop)
    Avocado Maturity Test       -> Dry Matter Test: one a visit (block or planting, date), a sample row a fruit size
    Avocado Ripening Test       -> Sampling Record of the crop's ripening sampling type (one sample row a fruit)
    Avocado Production Forecast -> Crop Forecast, source Manual, locked (flowering_season = its crop)
    Avocado Production Budget   -> ERPNext Budget on the crop group's cost centre, with its kilograms (budget_fields)

Each copy carries `source_record` ("<old doctype>: <name>") and is skipped when it is there already, so a second run
copies nothing. A harvest log a Harvest Batch wrote is not copied (the batch posted its own Production Harvest), nor
one the demo seed already mirrored (same block, date and kilograms: it only gets the log's extra fields). The old
tables are left in the database (the DocType records go): nothing is dropped. Counts are printed. A no-op on a site
that never had the module.
"""

import frappe
from frappe.utils import add_days, cint, flt, getdate

MODULE = "Avocado Yield"
OLD = {
	"block": "Avocado Yield Block",
	"harvest": "Avocado Harvest Log",
	"history": "Avocado Yield History",
	"count": "Avocado Fruit Count",
	"maturity": "Avocado Maturity Test",
	"ripening": "Avocado Ripening Test",
	"forecast": "Avocado Production Forecast",
	"budget": "Avocado Production Budget",
	"budget_month": "Avocado Production Budget Month",
}
BATCH_PREFIX = "harvest-batch:"
UNIT_STATUS = {"Active": "Active", "Fallow": "Fallow", "Replanting": "Fallow", "Decommissioned": "Retired"}


# -- pure ------------------------------------------------------------------------------------------


def ref(doctype, name) -> str:
	return f"{doctype}: {name}"[:140]


def keep_share(drop_pct) -> float:
	"""Share of counted fruit left after an expected drop % (as the old fruit count clamped it, at most 90%)."""
	return 1.0 - min(max(flt(drop_pct), 0.0), 90.0) / 100.0


def count_sample(c) -> dict | None:
	"""Yield Sample values of an old fruit count: kilograms on the counted trees BEFORE the drop (the old record took
	its drop % off its estimate; the forecast decides the drop itself now). None when it carries no estimate."""
	trees = cint(c.get("trees_counted")) or 1
	per_tree = flt(c.get("est_kg_per_tree")) / keep_share(c.get("drop_pct"))
	grams = flt(c.get("avg_fruit_weight_g"))
	if not per_tree and flt(c.get("fruit_per_tree")) and grams:
		per_tree = flt(c["fruit_per_tree"]) * grams / 1000.0
	if per_tree <= 0:
		return None
	if not grams and flt(c.get("fruit_per_tree")):
		grams = per_tree * 1000.0 / flt(c["fruit_per_tree"])
	return {"sample_basis": "Trees", "sample_size": trees, "sampled_yield": round(per_tree * trees, 3),
		"uom": "Kg", "count_per_plant": flt(c.get("fruit_per_tree")) or None, "avg_piece_weight_g": round(grams, 1) or None,
		"expected_loss_pct": flt(c.get("drop_pct")) or None}


def dry_matter(t) -> float:
	"""An old maturity test's dry matter %: its own figure, else 100 - moisture (moisture as a fraction or a %)."""
	if flt(t.get("dry_matter_pct")):
		return round(flt(t["dry_matter_pct"]), 2)
	m = flt(t.get("moisture_pct"))
	if m <= 0:
		return 0.0
	return round((1 - m) * 100 if m <= 1 else (100 - m if m >= 50 else m), 2)


def test_date(t):
	"""The test's date, else the Monday of its week number in the year it was entered."""
	if t.get("test_date"):
		return getdate(t["test_date"])
	week = cint(t.get("week_number"))
	year = getdate(t.get("creation")).year if t.get("creation") else getdate().year
	if not week:
		return None
	from datetime import date

	return date.fromisocalendar(year, min(week, 52), 1)


def visits(tests, unit_of):
	"""{(unit, date): [tests]} — one visit a block (or planting area) and day; tests with no unit or date go under
	None. `unit_of(test)` gives the unit. Ordered by name inside a visit."""
	out = {}
	for t in sorted(tests, key=lambda t: t["name"]):
		u, d = unit_of(t), test_date(t)
		out.setdefault((u, d) if u and d else None, []).append(t)
	return out


def monday(d):
	d = getdate(d)
	return add_days(d, -d.weekday())


# -- site ------------------------------------------------------------------------------------------


def _have(key) -> bool:
	return bool(frappe.db.table_exists(OLD[key]))


def _rows(key):
	return frappe.db.sql(f"select * from `tab{OLD[key]}` order by creation, name", as_dict=True) if _have(key) else []


def _copied(doctype, key, name) -> str | None:
	return frappe.db.get_value(doctype, {"source_record": ref(OLD[key], name)}, "name")


def _insert(doc, forced):
	"""Insert; a record the generic validation refuses (a reject with no reason, a crop with no dry matter testing
	switched on ...) is kept as it was recorded, without the check, and counted in `forced`."""
	try:
		doc.insert(ignore_permissions=True, ignore_links=True)
	except frappe.ValidationError as e:
		frappe.local.message_log = []
		doc.flags.ignore_validate = doc.flags.ignore_mandatory = True
		doc.insert(ignore_permissions=True, ignore_links=True)
		forced.append(f"{doc.doctype} {doc.name} ({doc.get('source_record')}): {e}")
	return doc


class Units:
	"""Block code -> Production Unit: the unit carrying the code, else the unit of that name."""

	def __init__(self):
		self.by_code, self.by_name = {}, {}
		for u in frappe.get_all("Production Unit", fields=["name", "avocado_block_code", "crop", "farm", "status"],
				limit_page_length=0):
			self.by_name[u.name] = u
			if u.avocado_block_code:
				self.by_code.setdefault(u.avocado_block_code, u)

	def get(self, code):
		return self.by_code.get(code) or self.by_name.get(code) if code else None

	def add(self, u):
		self.by_name[u.name] = u
		if u.get("avocado_block_code"):
			self.by_code[u.avocado_block_code] = u


def _section():
	from upande_production.api import avocado_model

	try:
		return avocado_model.crop_name()
	except Exception:
		frappe.local.message_log = []
		return None


def _field_crop(section):
	from upande_production.production.logic import crop_properties

	crops = crop_properties.crops_in_section(section) if section else []
	with_model = [c for c in crops if crop_properties.has_property(section, "tree_yield_model", c)]
	return (with_model or crops or [None])[0]


def _variety(text):
	"""The Production Variety a block's variety text names (the first one that exists)."""
	for v in str(text or "").split(","):
		if v.strip() and frappe.db.exists("Production Variety", v.strip()):
			return v.strip()
	return None


def _unit_type(section):
	rows = frappe.db.sql("""select unit_type, count(*) from `tabProduction Unit` where crop = %s and is_group = 0
		group by unit_type order by count(*) desc limit 1""", section)
	return rows[0][0] if rows else frappe.db.get_value("Production Unit Type", {}, "name")


def copy_blocks(units, section, out, forced):
	for b in _rows("block"):
		u = units.get(b.block_code)
		if not u:
			if not section:
				out["blocks_without_unit"].append(b.block_code)
				continue
			doc = frappe.get_doc({
				"doctype": "Production Unit", "unit_name": b.block_code, "crop": section,
				"unit_type": _unit_type(section), "farm": b.farm if b.farm and frappe.db.exists("Farm", b.farm) else None,
				"area_ha": flt(b.area_ha), "plant_count": cint(b.live_trees) or cint(b.total_trees),
				"geojson": b.geojson, "avocado_block_code": b.block_code,
				"status": UNIT_STATUS.get(b.status or "Active", "Active"), "sick_plants": cint(b.sick_trees),
				"gaps_to_infill": cint(b.to_infill), "plant_spacing": b.spacing, "description": b.notes,
			})
			_insert(doc, forced)
			u = frappe._dict(name=doc.name, avocado_block_code=b.block_code, crop=section, farm=doc.farm,
				status=doc.status)
			units.add(u)
			out["units_made"] += 1
		else:
			have = frappe.db.get_value("Production Unit", u.name, ["area_ha", "plant_count", "geojson", "farm",
				"sick_plants", "gaps_to_infill", "plant_spacing"], as_dict=True)
			vals = {}
			for field, value in (("area_ha", flt(b.area_ha)), ("plant_count", cint(b.live_trees) or cint(b.total_trees)),
					("geojson", b.geojson), ("sick_plants", cint(b.sick_trees)), ("gaps_to_infill", cint(b.to_infill)),
					("plant_spacing", b.spacing),
					("farm", b.farm if b.farm and frappe.db.exists("Farm", b.farm) else None)):
				if value and not have.get(field):
					vals[field] = value
			if vals:
				frappe.db.set_value("Production Unit", u.name, vals, update_modified=False)
				out["units_filled"] += 1
		_cycle_for(b, u, out, forced)


def _cycle_for(b, u, out, forced):
	"""A running cycle for a live block that has no cycle at all: its trees, variety and planting date."""
	if u.get("status") == "Retired" or not cint(b.planting_year) or (b.status or "Active") != "Active":
		return
	if frappe.db.exists("Production Crop Cycle", {"unit": u.name}):
		return
	planted = getdate(b.planting_date) if b.planting_date else getdate(f"{cint(b.planting_year)}-01-01")
	doc = frappe.get_doc({
		"doctype": "Production Crop Cycle", "unit": u.name, "variety": _variety(b.variety), "status": "Active",
		"start_date": planted, "planting_date": planted, "existing_cycle": 1,
		"plant_count": cint(b.live_trees) or cint(b.total_trees),
		"notes": f"Made from {ref(OLD['block'], b.name)}.",
	})
	try:
		_insert(doc, forced)
		out["cycles_made"] += 1
	except Exception as e:
		frappe.local.message_log = []
		out["not_copied"].append(f"{ref(OLD['block'], b.name)}: no cycle made ({e})")


def copy_harvests(units, out, forced):
	graded = False
	for h in _rows("harvest"):
		if str(h.client_ref or "").startswith(BATCH_PREFIX):
			out["harvests_from_batches"] += 1  # the batch posted its own Production Harvest
			continue
		if _copied("Production Harvest", "harvest", h.name):
			out["already"] += 1
			continue
		u = units.get(h.orchard_block)
		if not (u and h.harvest_date and flt(h.total_kg) > 0):
			out["not_copied"].append(f"{ref(OLD['harvest'], h.name)}: no unit for block {h.orchard_block}"
				if not u else f"{ref(OLD['harvest'], h.name)}: no date or kilograms")
			continue
		extra = {"plants_harvested": cint(h.trees_harvested) or None, "pickers": cint(h.pickers_count) or None,
			"containers": flt(h.bins_harvested) or None, "avg_piece_weight_g": flt(h.avg_fruit_weight_g) or None,
			"dry_matter_pct": flt(h.dry_matter_pct) or None,
			"notes": "\n".join(x for x in (h.notes, f"Status: {h.status}" if h.status else None) if x) or None,
			"source_record": ref(OLD["harvest"], h.name)}
		mirrored = frappe.db.get_value("Production Harvest", {"unit": u.name, "harvest_date": h.harvest_date,
			"qty": flt(h.total_kg), "harvest_batch": ("is", "not set"), "source_record": ("is", "not set")}, "name")
		if mirrored:  # the demo seed mirrored this log already
			frappe.db.set_value("Production Harvest", mirrored, extra, update_modified=False)
			out["harvests_matched"] += 1
		else:
			variety = _variety(h.variety)
			_insert(frappe.get_doc({
				"doctype": "Production Harvest", "harvest_date": h.harvest_date, "unit": u.name, "crop": u.crop,
				"qty": flt(h.total_kg), "uom": "Kg",
				"item": frappe.db.get_value("Production Variety", variety, "item") if variety else None, **extra,
			}), forced)
			out["harvests"] += 1
		if flt(h.grade_1_kg) or flt(h.grade_2_kg) or flt(h.reject_kg):
			if not _copied("Harvest Grading Log", "harvest", h.name):
				lines = [{"grade": g, "kg": flt(kg)} for g, kg in (("Grade 1", h.grade_1_kg), ("Grade 2", h.grade_2_kg))
					if flt(kg) > 0]
				graded_kg = sum(ln["kg"] for ln in lines)
				_insert(frappe.get_doc({
					"doctype": "Harvest Grading Log", "unit": u.name, "crop": u.crop, "grading_date": h.harvest_date,
					"received_kg": max(flt(h.total_kg), graded_kg + flt(h.reject_kg)), "lines": lines,
					"graded_kg": graded_kg, "rejects_kg": flt(h.reject_kg) or None,
					"notes": f"Grade split of {h.name}.", "source_record": ref(OLD["harvest"], h.name),
				}), forced)
				out["grading_logs"] += 1
				graded = True
	return graded


def ensure_grades(section):
	"""The tree-model crop grades the old logs used (Grade 1, the top grade, and Grade 2), where it has no grades."""
	fc = _field_crop(section)
	if not fc or frappe.db.exists("Production Grade", {"parenttype": "Production Field Crop", "parent": fc}):
		return None
	for idx, (grade, rank, top) in enumerate((("Grade 1", 2, 1), ("Grade 2", 1, 0)), start=1):
		frappe.get_doc({"doctype": "Production Grade", "parenttype": "Production Field Crop", "parentfield": "grades",
			"parent": fc, "idx": idx, "grade": grade, "rank": rank, "is_top_grade": top}).db_insert()
	return fc


def copy_history(units, out, forced):
	for h in _rows("history"):
		if _copied("Production Harvest", "history", h.name):
			out["already"] += 1
			continue
		u = units.get(h.block_code)
		kg, year, part = flt(h.kg_harvested), cint(h.year), h.season_part or "Year"
		if not (u and year and kg > 0):
			out["not_copied"].append(f"{ref(OLD['history'], h.name)}: no unit for block {h.block_code}"
				if not u else f"{ref(OLD['history'], h.name)}: no year or kilograms")
			continue
		start = getdate(h.harvest_start) if h.harvest_start else getdate(f"{year}-01-01")
		end = getdate(h.harvest_end) if h.harvest_end else getdate(f"{year}-12-31")
		picks = frappe.get_all("Production Harvest", filters={"unit": u.name, "harvest_date": ("between", [start, end]),
			"harvest_to": ("is", "not set")}, fields=["name", "qty", "flowering_season"], limit_page_length=0)
		if picks:
			# the season is in the picks already: they carry its crop, the total is not added a second time
			if part != "Year":
				for p in picks:
					if not p.flowering_season:
						frappe.db.set_value("Production Harvest", p.name, "flowering_season", part, update_modified=False)
			got = sum(flt(p.qty) for p in picks)
			if abs(got - kg) > 1:
				out["history_differs"].append(f"{h.name}: {kg:,.0f} kg in the history, {got:,.0f} kg in its picks (kept)")
			out["history_in_picks"] += 1
			continue
		_insert(frappe.get_doc({
			"doctype": "Production Harvest", "harvest_date": start, "harvest_to": end, "unit": u.name, "crop": u.crop,
			"qty": kg, "uom": "Kg", "plants_harvested": cint(h.trees) or None,
			"flowering_season": "" if part == "Year" else part,
			"notes": f"Season total, {year} {part.lower()} crop" + (f" ({h.window_basis})" if h.window_basis else "") + ".",
			"source_record": ref(OLD["history"], h.name),
		}), forced)
		out["history_totals"] += 1


def typed_history_left() -> list[dict]:
	"""The old yield-history season totals copy_history did not copy because their season had picks: typed entries
	{unit, year, part, kg, source, record} for logic/season_totals (the picks are what the numbers use; the typed
	total is shown beside them). [] when the old table is not in the database."""
	if not _have("history"):
		return []
	copied = set(frappe.get_all("Production Harvest", filters={"source_record": ("like", f"{OLD['history']}: %")},
		pluck="source_record", limit_page_length=0))
	units, out = None, []
	for h in _rows("history"):
		if ref(OLD["history"], h.name) in copied or flt(h.kg_harvested) <= 0 or not cint(h.year):
			continue
		units = units or Units()
		u = units.get(h.block_code)
		if u:
			out.append({"unit": u.name, "year": cint(h.year), "part": h.season_part or "Year",
				"kg": flt(h.kg_harvested), "source": "Old yield history", "record": h.name})
	return out


def copy_counts(units, out, forced):
	for c in _rows("count"):
		if _copied("Yield Sample", "count", c.name):
			out["already"] += 1
			continue
		u, vals = units.get(c.orchard_block), count_sample(c)
		if not (u and vals and c.count_date):
			out["not_copied"].append(f"{ref(OLD['count'], c.name)}: " + ("no unit for block " + str(c.orchard_block)
				if not u else "no estimate or date"))
			continue
		notes = "\n".join(x for x in (c.notes, f"Fruit weight: {c.weight_basis}" if c.weight_basis else None) if x)
		_insert(frappe.get_doc({
			"doctype": "Yield Sample", "sample_date": c.count_date, "unit": u.name, "crop": u.crop, **vals,
			"sampled_by": c.counted_by, "latitude": flt(c.gps_lat) or None, "longitude": flt(c.gps_lon) or None,
			"photo": c.photo, "notes": notes or None, "source_record": ref(OLD["count"], c.name),
		}), forced)
		out["yield_samples"] += 1


def copy_maturity(units, out, forced):
	tests = _rows("maturity")

	def unit_of(t):
		u = units.get(t.get("orchard_block")) or units.get(t.get("planting_area"))
		return u.name if u else None

	for key, group in visits(tests, unit_of).items():
		if key is None:
			out["not_copied"] += [f"{ref(OLD['maturity'], t.name)}: no block or planting unit, or no date" for t in group]
			continue
		unit, day = key
		src = ref(OLD["maturity"], group[0].name + (f"..{group[-1].name} ({len(group)})" if len(group) > 1 else ""))
		if frappe.db.exists("Dry Matter Test", {"source_record": src}):
			out["already"] += len(group)
			continue
		samples = [{"sample_no": i, "count_size": cint(t.fruit_count_size) or None, "dry_matter_pct": dry_matter(t)}
			for i, t in enumerate(group, start=1) if dry_matter(t)]
		if not samples:
			out["not_copied"] += [f"{ref(OLD['maturity'], t.name)}: no reading" for t in group]
			continue
		avg = round(sum(s["dry_matter_pct"] for s in samples) / len(samples), 2)
		crop = units.by_name[unit].crop if unit in units.by_name else None
		_insert(frappe.get_doc({
			"doctype": "Dry Matter Test", "unit": unit, "crop": crop, "test_date": day, "samples": samples,
			"avg_pct": avg, "stage": group[0].get("cycle_stage"), "tested_by": group[0].get("owner"),
			"notes": "\n".join(t.notes for t in group if t.notes) or None, "source_record": src,
		}), forced)
		out["dry_matter_tests"] += 1


def _ripening_type(section):
	"""The ripening sampling type (made when missing) and its days method; set on the tree-model crop."""
	name = frappe.db.get_value("Sampling Type", {"sampling_type_name": "Ripening"}) or frappe.get_doc({
		"doctype": "Sampling Type", "sampling_type_name": "Ripening", "enabled": 1, "sampled_item": "Fruit",
		"measures": "Days to ripen off the tree", "records_in": "Sampling Record",
		"description": "Shelf ripening trial: one sample row a fruit, its value the days it took to ripen (0: not yet).",
	}).insert(ignore_permissions=True).name
	method = frappe.db.get_value("Sampling Method", {"sampling_type": name, "calculation": "Measurement"}) or frappe.get_doc({
		"doctype": "Sampling Method", "method_name": "Days to ripen", "sampling_type": name, "enabled": 1,
		"calculation": "Measurement", "result_uom": "days",
	}).insert(ignore_permissions=True).name
	if not frappe.db.get_value("Sampling Type", name, "default_method"):
		frappe.db.set_value("Sampling Type", name, "default_method", method, update_modified=False)
	fc = _field_crop(section)
	if fc and not frappe.db.get_value("Production Field Crop", fc, "ripening_sampling_type"):
		frappe.db.set_value("Production Field Crop", fc, "ripening_sampling_type", name, update_modified=False)
	return name, method, fc


def copy_ripening(section, out, forced):
	trials = _rows("ripening")
	if not trials:
		return
	stype, method, fc = _ripening_type(section)
	for t in trials:
		if _copied("Sampling Record", "ripening", t.name):
			out["already"] += 1
			continue
		n, ripe, days = cint(t.fruit_harvested) or 1, cint(t.fruit_ripe), flt(t.avg_days_to_ripen)
		if days and not ripe:
			ripe = n
		rows = [{"sample_no": i, "label": t.size_class, "value": days if i <= ripe else 0} for i in range(1, n + 1)]
		notes = "\n".join(x for x in (f"Last observed {t.last_observed}." if t.last_observed else None, t.notes) if x)
		_insert(frappe.get_doc({
			"doctype": "Sampling Record", "sampling_type": stype, "sampling_method": method,
			"sample_date": t.harvest_date, "crop": section, "field_crop": fc, "samples": rows,
			"notes": notes or None, "source_record": ref(OLD["ripening"], t.name),
		}), forced)
		out["sampling_records"] += 1


def copy_forecasts(units, out, forced):
	for f in _rows("forecast"):
		if _copied("Crop Forecast", "forecast", f.name):
			out["already"] += 1
			continue
		u = units.get(f.orchard_block)
		season = cint(f.season) or (getdate(f.entry_date).year if f.entry_date else 0)
		if not (u and season):
			out["not_copied"].append(f"{ref(OLD['forecast'], f.name)}: " + ("no unit for block " + str(f.orchard_block)
				if not u else "no season"))
			continue
		day = getdate(f.entry_date) if f.entry_date and getdate(f.entry_date).year == season else getdate(f"{season}-01-01")
		_insert(frappe.get_doc({
			"doctype": "Crop Forecast", "unit": u.name, "crop": u.crop, "season": season, "source": "Manual", "locked": 1,
			"uom": "Kg", "flowering_season": "" if (f.crop or "Whole Season") == "Whole Season" else f.crop,
			"price_per_uom": flt(f.price_per_kg) or None, "entered_by": f.entered_by, "entry_date": f.entry_date,
			"notes": f.notes, "basis": "A season total typed on one record: it sits on the week it was typed.",
			"weeks": [{"week_start": monday(day), "expected_qty": flt(f.expected_kg)}],
			"source_record": ref(OLD["forecast"], f.name),
		}), forced)
		out["crop_forecasts"] += 1


def copy_budgets(section, out):
	from upande_production.production.logic import production_budget

	months = {}
	for m in _rows("budget_month"):
		months.setdefault(m.parent, []).append({"month": m.month, "qty": flt(m.budget_kg)})
	for b in _rows("budget"):
		what = (f"{ref(OLD['budget'], b.name)} (season {b.season}, {b.crop}, {flt(b.budget_kg):,.0f} kg at "
			f"{flt(b.budget_price_per_kg):g}/kg: " + ", ".join(f"{m['month']} {m['qty']:,.0f}" for m in months.get(b.name, [])) + ")")
		if not section:
			out["not_copied"].append(f"{what}: no crop group with the tree yield model to budget")
			continue
		if (b.crop or "Whole Season") != "Whole Season":
			out["not_copied"].append(f"{what}: a budget is kept for the whole season only")
			continue
		if production_budget._find(section, b.season):
			out["already"] += 1
			continue
		note = "\n".join(x for x in (b.notes, f"Set by {b.set_by}" if b.set_by else None,
			f"Entered {b.entry_date}" if b.entry_date else None, f"Copied from {ref(OLD['budget'], b.name)}") if x)
		try:
			production_budget.save(section, cint(b.season), months.get(b.name, []), flt(b.budget_price_per_kg), notes=note)
			out["budgets"] += 1
		except Exception as e:
			frappe.local.message_log = []
			out["not_copied"].append(f"{what}: {e}")


def drop_doctypes(out):
	for dt in (OLD["budget_month"], *[v for k, v in OLD.items() if k != "budget_month"]):
		if frappe.db.exists("DocType", dt):
			frappe.delete_doc("DocType", dt, force=True, ignore_missing=True, ignore_permissions=True)
			out["doctypes_deleted"] += 1
		frappe.db.delete("Custom DocPerm", {"parent": dt})
		frappe.db.delete("Custom Field", {"dt": dt})
		frappe.db.delete("Property Setter", {"doc_type": dt})
	for dt in ("Workspace Sidebar", "Workspace"):
		if frappe.db.table_exists(dt) and frappe.db.has_column(dt, "module"):
			for name in frappe.get_all(dt, filters={"module": MODULE}, pluck="name"):
				frappe.delete_doc(dt, name, force=True, ignore_missing=True, ignore_permissions=True)
	if frappe.db.exists("Module Def", MODULE) and not any(
			frappe.db.exists(dt, {"module": MODULE}) for dt in ("DocType", "Report", "Page", "Dashboard Chart",
				"Number Card", "Print Format", "Workspace") if frappe.db.table_exists(dt)):
		frappe.delete_doc("Module Def", MODULE, force=True, ignore_missing=True, ignore_permissions=True)
		out["module_deleted"] = True


def execute():
	if not (any(_have(k) for k in OLD) or frappe.db.exists("Module Def", MODULE)):
		return
	from upande_production.production.setup import budget_fields

	budget_fields.ensure_budget_fields()  # the budget's kilograms need these before after_migrate makes them
	frappe.clear_cache()
	frappe.flags.in_patch = True
	units, section, forced = Units(), _section(), []
	out = {k: 0 for k in ("units_made", "units_filled", "cycles_made", "harvests", "harvests_matched",
		"harvests_from_batches", "grading_logs", "history_in_picks", "history_totals", "yield_samples",
		"dry_matter_tests", "sampling_records", "crop_forecasts", "budgets", "already", "doctypes_deleted")}
	out.update({"blocks_without_unit": [], "not_copied": [], "history_differs": [], "module_deleted": False})

	copy_blocks(units, section, out, forced)
	if copy_harvests(units, out, forced):
		fc = ensure_grades(section)
		if fc:
			print(f"retire_avocado_doctypes: {fc} had no grades: Grade 1 (top) and Grade 2 added for the copied grade split")
	copy_history(units, out, forced)
	copy_counts(units, out, forced)
	copy_maturity(units, out, forced)
	copy_ripening(section, out, forced)
	copy_forecasts(units, out, forced)
	copy_budgets(section, out)
	drop_doctypes(out)

	for line in out["history_differs"]:
		print(f"retire_avocado_doctypes: history {line}")
	for line in out["not_copied"] + [f"block {b}: no unit and no tree-model crop group to make one in"
			for b in out["blocks_without_unit"]]:
		print(f"retire_avocado_doctypes: NOT COPIED {line}")
	for line in forced:
		print(f"retire_avocado_doctypes: kept without the generic check: {line}")
	print("retire_avocado_doctypes: " + ", ".join(f"{k} {v}" for k, v in out.items()
		if not isinstance(v, list)) + f", not copied {len(out['not_copied']) + len(out['blocks_without_unit'])}, "
		f"kept without the check {len(forced)}")
