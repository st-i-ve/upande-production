"""Add a crop: the crop setup wizard's one-shot create.

The wizard (frontend pages/CropSetup) collects everything a new crop needs and sends it once; `create` checks all
of it first (`problems`, which is pure and takes a `context` read from the site) and then makes, in this order:
the crop category when it is new, the product item when it is new, the Production Field Crop with its property
ticks, the settings those unlock and its forecast method, the crop group (Production Section) when it is new or the
crop's row in an existing one, the varieties (with their items) carrying the crop's forecast figures unless they
give their own, and either a first cycle on each chosen block or the blocks moved into the crop group. The caller
runs inside api.envelope.run, so a failure half way rolls everything back.

Nothing here knows a crop by name: what is asked and made follows from the property ticks and the forecast method.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate

from upande_production.production.logic import containers, crop_properties as cp, forecast as F, onboarding
from upande_production.production.logic.settings import is_manager

FIELD_CROP = "Production Field Crop"
CROP_GROUP = "Production Crop Group"
SECTION = "Production Section"
VARIETY = "Production Variety"
UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"

CYCLE_STATUSES = ("Planned", "Active")
LIVE = ("Active", "Harvesting")
PATTERNS = (F.ONCE, F.CONTINUOUS, F.INTERVAL)

# The variety fields each forecast method reads. The crop's figures (the wizard's forecast step) are copied onto
# every variety that does not give its own.
METHOD_FIELDS = {
	F.TREE: (),  # reads the yield-by-age table instead
	F.PER_HA: ("expected_yield_per_ha",),
	F.PER_PLANT: ("expected_yield_per_plant", "plants_per_ha"),
	F.PER_CUT: ("stems_per_cut", "total_flushes", "plants_per_ha"),
	F.MANUAL: (),
}
# When the harvest comes, for every method that is worked out (not Manual).
PATTERN_FIELDS = ("weeks_to_first_harvest", "harvest_pattern", "harvest_window_weeks", "harvest_interval_weeks")
INT_FIELDS = {"total_flushes", "weeks_to_first_harvest", "harvest_window_weeks", "harvest_interval_weeks"}
NUMBER_FIELDS = {"expected_yield_per_ha", "expected_yield_per_plant", "plants_per_ha", "stems_per_cut", "total_flushes",
	"weeks_to_first_harvest", "harvest_window_weeks", "harvest_interval_weeks", "losses_pct"}
OVERRIDABLE = ("expected_yield_per_ha", "expected_yield_per_plant", "plants_per_ha", "stems_per_cut", "total_flushes")


# -- pure ------------------------------------------------------------------------------------------------------


def _s(v) -> str:
	return v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())


def _given(v) -> bool:
	return v is not None and not (isinstance(v, str) and not v.strip())


def _dict(v) -> dict:
	return dict(v) if isinstance(v, dict) else {}


def normalize(payload) -> dict:
	"""The payload with every part present, strings trimmed, blank variety rows dropped and a variety's item
	defaulting to its own name. Pure."""
	p = _dict(payload)
	crop = _dict(p.get("crop"))
	new_cat = _dict(crop.get("new_crop_group"))
	group = _dict(p.get("group"))
	new_group = _dict(group.get("new"))
	forecast = {k: (_s(v) if isinstance(v, str) else v) for k, v in _dict(p.get("forecast")).items()}
	varieties = []
	for v in p.get("varieties") or []:
		v = _dict(v)
		name = _s(v.get("variety_name"))
		if not name and not any(_given(v.get(k)) for k in ("item", *OVERRIDABLE)):
			continue
		row = {"variety_name": name, "item": _s(v.get("item")) or name}
		for k in OVERRIDABLE:
			if _given(v.get(k)):
				row[k] = v[k]
		varieties.append(row)
	cycle = _dict(p.get("first_cycle"))
	return {
		"crop": {
			"crop_name": _s(crop.get("crop_name")),
			"crop_group": _s(crop.get("crop_group")) or None,
			"new_crop_group": {"group_name": _s(new_cat.get("group_name")), "parent": _s(new_cat.get("parent")) or None}
			if _s(new_cat.get("group_name")) else None,
			"harvest_uom": _s(crop.get("harvest_uom")),
			"product": _s(crop.get("product")) or None,
			"color": _s(crop.get("color")) or None,
		},
		"group": {
			"section": _s(group.get("section")) or None,
			"new": {
				"crop_name": _s(new_group.get("crop_name")),
				"layout": _s(new_group.get("layout")) or "fields",
				"parent_unit_label": _s(new_group.get("parent_unit_label")) or None,
				"unit_label": _s(new_group.get("unit_label")) or None,
				"sub_unit_label": _s(new_group.get("sub_unit_label")) or None,
				"accent_color": _s(new_group.get("accent_color")) or None,
			} if new_group else None,
		},
		"properties": {k: (1 if cint(v) else 0) for k, v in _dict(p.get("properties")).items()},
		"values": _dict(p.get("values")),
		"tables": {k: (v if isinstance(v, list) else []) for k, v in _dict(p.get("tables")).items()},
		"forecast": forecast,
		"varieties": varieties,
		"units": list(dict.fromkeys(_s(u) for u in p.get("units") or [] if _s(u))),
		"first_cycle": {
			"start_date": _s(cycle.get("start_date")) or None,
			"status": _s(cycle.get("status")) or "Planned",
			"variety": _s(cycle.get("variety")) or None,
		} if cycle else None,
	}


def _num(f, v):
	return cint(v) if f in INT_FIELDS else flt(v)


def variety_rows(p: dict) -> list[dict]:
	"""The varieties to make: name, item and the fields the crop's forecast method reads, each from the variety
	when it gives one, else from the crop's forecast figures; the harvest pattern and the yield-by-age table (Tree
	model) come from the crop. Pure."""
	fc = p.get("forecast") or {}
	method = fc.get("method")
	fields = METHOD_FIELDS.get(method, ())
	worked_out = bool(method) and method != F.MANUAL
	ages = [{"age_years": flt(r.get("age_years")), "kg_per_plant": flt(r.get("kg_per_plant"))}
		for r in fc.get("yield_by_age") or [] if isinstance(r, dict) and flt(r.get("kg_per_plant")) > 0]
	out = []
	for v in p.get("varieties") or []:
		row = {"variety_name": v["variety_name"], "item": v["item"]}
		for f in fields:
			val = v.get(f) if _given(v.get(f)) else fc.get(f)
			if _given(val):
				row[f] = _num(f, val)
		if worked_out:
			for f in PATTERN_FIELDS:
				if _given(fc.get(f)):
					row[f] = fc[f] if f == "harvest_pattern" else cint(fc[f])
		if method == F.TREE:
			row["yield_by_age"] = [dict(a) for a in ages]
		out.append(row)
	return out


def uses_cycles_in_group(p: dict, ctx: dict) -> bool:
	"""Whether the crop group the crop goes in runs crop cycles: an existing group's flag, a new group takes the
	crop's tick. Pure."""
	section = p["group"]["section"]
	if section:
		return bool(cint((ctx.get("sections") or {}).get(section, {}).get("uses_crop_cycles", 1)))
	return bool(p["properties"].get("uses_crop_cycles"))


def problems(p: dict, ctx: dict) -> list[str]:
	"""Everything wrong with a normalized payload, in the wizard's step order; [] when it can be made. Pure: `ctx`
	is what the site holds (see context)."""
	out = []
	crop = p["crop"]
	lower = lambda xs: {x.lower() for x in xs or ()}  # noqa: E731

	# 1. the crop
	name = crop["crop_name"]
	if not name:
		out.append(_("Give the crop a name."))
	elif name.lower() in lower(ctx.get("crops")):
		out.append(_("A crop called {0} already exists.").format(name))
	categories = set(ctx.get("categories") or ())
	if crop["new_crop_group"]:
		cat = crop["new_crop_group"]
		if cat["group_name"].lower() in lower(categories):
			out.append(_("The crop category {0} already exists: pick it instead.").format(cat["group_name"]))
		if cat["parent"] and cat["parent"] not in categories:
			out.append(_("Crop category {0} not found.").format(cat["parent"]))
	elif not crop["crop_group"]:
		out.append(_("Choose the crop category, or name a new one."))
	elif crop["crop_group"] not in categories:
		out.append(_("Crop category {0} not found.").format(crop["crop_group"]))
	if not crop["harvest_uom"]:
		out.append(_("Choose the unit this crop is harvested in."))
	elif crop["harvest_uom"] not in set(ctx.get("uoms") or ()):
		out.append(_("Unit {0} not found.").format(crop["harvest_uom"]))

	# 2. the crop group
	group = p["group"]
	sections = ctx.get("sections") or {}
	if group["section"]:
		if group["section"] not in sections:
			out.append(_("Crop group {0} not found.").format(group["section"]))
	elif group["new"]:
		g = group["new"]
		taken = lower(sections) | lower(s.get("crop_name") for s in sections.values())
		if not g["crop_name"]:
			out.append(_("Give the new crop group a name."))
		elif g["crop_name"].lower() in taken:
			out.append(_("A crop group called {0} already exists: join it instead.").format(g["crop_name"]))
		if g["layout"] not in onboarding.LAYOUTS:
			out.append(_("A crop group is laid out in fields or in beds."))
		if not g["unit_label"]:
			out.append(_("Say what one block of the new crop group is called."))
	else:
		out.append(_("Choose the crop group, or make a new one."))

	# 3. properties and the settings they unlock
	props = p["properties"]
	unknown = [k for k in props if k not in cp.PROPERTY_KEYS]
	if unknown:
		out.append(_("{0} is not a crop property.").format(", ".join(unknown)))
	settings_of = ctx.get("settings") or {}
	tables_of = ctx.get("tables") or {}
	for k in p["values"]:
		if k not in settings_of:
			out.append(_("{0} is not a crop setting.").format(k))
		elif not props.get(settings_of[k]):
			out.append(_("{0} is a setting of a property the crop does not have.").format(k))
	for k in p["tables"]:
		if k not in tables_of:
			out.append(_("{0} is not a crop setting.").format(k))
		elif not props.get(tables_of[k]):
			out.append(_("{0} is a setting of a property the crop does not have.").format(k))
	target, top = flt(p["values"].get("dry_matter_target_pct")), flt(p["values"].get("dry_matter_max_pct"))
	if target and top and target > top:
		out.append(_("The dry matter target ({0}%) cannot be above the dry matter maximum ({1}%).").format(target, top))

	# 5. forecast (4, the harvest, is settings: checked above)
	fc = p["forecast"]
	method = fc.get("method")
	if not method:
		out.append(_("Choose how this crop is forecast."))
	elif method not in F.METHODS:
		out.append(_("{0} is not a forecast method.").format(method))
	for f in NUMBER_FIELDS:
		if _given(fc.get(f)) and flt(fc.get(f)) < 0:
			out.append(_("The forecast figures cannot be negative."))
			break
	if _given(fc.get("losses_pct")) and flt(fc.get("losses_pct")) > 100:
		out.append(_("Losses must be between 0 and 100 %."))
	pattern = fc.get("harvest_pattern")
	if pattern and pattern not in PATTERNS:
		out.append(_("{0} is not a harvest pattern.").format(pattern))
	if pattern == F.INTERVAL and cint(fc.get("harvest_interval_weeks")) <= 0:
		out.append(_("Say how many weeks apart the picks of an interval harvest are."))

	# 7. varieties
	names = [v["variety_name"] for v in p["varieties"]]
	if any(not n for n in names):
		out.append(_("Give every variety a name."))
	seen = set()
	for n in names:
		if n and n.lower() in seen:
			out.append(_("The variety {0} is listed twice.").format(n))
		seen.add(n.lower())
	for n in names:
		if n and n.lower() in lower(ctx.get("varieties")):
			out.append(_("A variety called {0} already exists.").format(n))
	for v in p["varieties"]:
		for k in OVERRIDABLE:
			if _given(v.get(k)) and flt(v.get(k)) < 0:
				out.append(_("The yields of {0} cannot be negative.").format(v["variety_name"] or _("a variety")))
				break
	if method in F.METHODS and method != F.MANUAL:
		if not p["varieties"]:
			out.append(_("Add a variety: the {0} forecast reads its figures from the varieties.").format(method))
		else:
			crop_cfg = {"tree_yield_model": props.get("tree_yield_model"),
				"flushes_per_planting": p["values"].get("flushes_per_planting")}
			missing = F.missing_inputs(method, crop_cfg, variety_rows(p))
			if missing:
				out.append(_("{0} cannot be used: {1}").format(method, missing))

	# 8. where it grows
	units = ctx.get("units") or {}
	target_group = group["section"] or None
	cycle = p["first_cycle"]
	for u in p["units"]:
		row = units.get(u)
		if not row:
			out.append(_("Block {0} not found.").format(u))
			continue
		if row.get("status") == "Retired":
			out.append(_("{0} is retired.").format(u))
		if cint(row.get("is_group")):
			out.append(_("{0} is a group of blocks: pick the blocks inside it.").format(u))
		running = row.get("running_group")
		moving = not cycle or cycle.get("status") == "Active"
		if running and moving and running != target_group:
			out.append(_("{0} grows another crop group (a running cycle); close that cycle first, or plan the first "
				"cycle instead.").format(u))
	if cycle:
		if not p["units"]:
			out.append(_("Pick the blocks the first cycle starts on."))
		if not props.get("uses_crop_cycles"):
			out.append(_("Tick Uses crop cycles to start a first cycle."))
		elif not uses_cycles_in_group(p, ctx):
			out.append(_("The crop group {0} does not use crop cycles.").format(group["section"]))
		if not cycle.get("start_date"):
			out.append(_("Give the first cycle a start date."))
		else:
			try:
				getdate(cycle["start_date"])
			except Exception:
				out.append(_("{0} is not a date.").format(cycle["start_date"]))
		if cycle.get("status") not in CYCLE_STATUSES:
			out.append(_("A first cycle is Planned or Active."))
		if cycle.get("variety") and cycle["variety"].lower() not in {n.lower() for n in names if n}:
			out.append(_("The first cycle's variety {0} is not one of this crop's varieties.").format(cycle["variety"]))
	return out


# -- reading the site ------------------------------------------------------------------------------------------


def setting_owners() -> tuple[dict, dict]:
	"""({scalar setting: property key}, {table setting: property key}) for the settings Production Field Crop has."""
	meta = frappe.get_meta(FIELD_CROP)
	scalars, tables = {}, {}
	for key, fields in cp.SETTINGS_OF.items():
		for f in fields:
			df = meta.get_field(f)
			if df:
				(tables if df.fieldtype == "Table" else scalars)[f] = key
	return scalars, tables


def _existing(doctype, names) -> list:
	names = [n for n in names if n]
	return frappe.get_all(doctype, filters={"name": ("in", names)}, pluck="name") if names else []


def context(p: dict) -> dict:
	"""What `problems` checks the payload against."""
	scalars, tables = setting_owners()
	units = {}
	for u in frappe.get_all(UNIT, filters={"name": ("in", p["units"] or [""])}, fields=["name", "crop", "status", "is_group"]):
		running = frappe.get_all(CYCLE, filters={"unit": u.name, "status": ("in", LIVE), "crop": ("is", "set")}, pluck="crop",
			limit=1)
		units[u.name] = {"group": u.crop, "status": u.status, "is_group": u.is_group, "running_group": running[0] if running else None}
	return {
		"crops": _existing(FIELD_CROP, [p["crop"]["crop_name"]]),
		"categories": frappe.get_all(CROP_GROUP, pluck="name"),
		"uoms": _existing("UOM", [p["crop"]["harvest_uom"]]),
		"sections": {s.name: {"crop_name": s.crop_name, "uses_crop_cycles": s.uses_crop_cycles}
			for s in frappe.get_all(SECTION, fields=["name", "crop_name", "uses_crop_cycles"])},
		"varieties": _existing(VARIETY, [v["variety_name"] for v in p["varieties"]]),
		"units": units,
		"settings": scalars,
		"tables": tables,
	}


# -- writing ---------------------------------------------------------------------------------------------------


def require_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can add a crop."), frappe.PermissionError)


def default_item_group() -> str:
	"""The item group a new product or variety item goes in: Stock Settings' default, else Products, else the first
	item group that is not a group, else the root."""
	g = frappe.db.get_single_value("Stock Settings", "item_group") if frappe.db.exists("DocType", "Stock Settings") else None
	if g and frappe.db.exists("Item Group", g):
		return g
	if frappe.db.exists("Item Group", "Products"):
		return "Products"
	leaf = frappe.get_all("Item Group", filters={"is_group": 0}, pluck="name", order_by="lft asc", limit=1)
	return leaf[0] if leaf else "All Item Groups"


def ensure_item(code: str, uom: str) -> str:
	"""The Item `code`, created (stocked in the crop's harvest unit) when the site has none."""
	if frappe.db.exists("Item", code):
		return frappe.db.get_value("Item", code, "name")
	doc = frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code, "item_group": default_item_group(),
		"stock_uom": uom, "is_stock_item": 1})
	doc.flags.ignore_permissions = True
	doc.insert()
	return doc.name


def _insert(row: dict):
	doc = frappe.get_doc(row)
	doc.flags.ignore_permissions = True
	return doc.insert()


def _crop_doc(p: dict, category: str, product: str | None):
	from upande_production.api import crop_properties as cp_api

	crop, fc = p["crop"], p["forecast"]
	scalars, tables = cp_api._settings_fields()
	row = {"doctype": FIELD_CROP, "crop_name": crop["crop_name"], "crop_group": category, "harvest_uom": crop["harvest_uom"],
		"product": product, "color": crop["color"], "enabled": 1}
	for k in cp.PROPERTY_KEYS:
		row[k] = 1 if p["properties"].get(k) else 0
	for k, v in p["values"].items():
		row[k] = cp_api._cast(scalars[k], v)
	row["forecast_method"] = fc.get("method")
	if _given(fc.get("losses_pct")):
		row["forecast_losses_pct"] = flt(fc["losses_pct"])
	row["forecast_samples_correct"] = 1 if cint(fc.get("samples_correct")) else 0
	doc = frappe.get_doc(row)
	for k, rows in p["tables"].items():
		for r in cp_api._clean_rows(tables[k].options, rows):
			doc.append(k, r)
	doc.properties_set = 1
	doc.flags.ignore_permissions = True
	return doc.insert()


def _group(p: dict, crop: str, color: str | None) -> str:
	"""The crop group the crop goes in: a new section listing the crop, or the crop added to an existing one."""
	group = p["group"]
	if group["section"]:
		doc = frappe.get_doc(SECTION, group["section"])
		if not doc.get("section_crops"):
			# a group without a crop table shows the crops of its varieties: list those first, so they stay
			for c in cp.crops_in_section(doc.name):
				doc.append("section_crops", {"field_crop": c})
		doc.append("section_crops", {"field_crop": crop})
		doc.flags.ignore_permissions = True
		doc.save()
	else:
		g = group["new"]
		onboarding.ensure_unit_types(onboarding.unit_labels(g))
		doc = _insert({"doctype": SECTION, "crop_name": g["crop_name"], "enabled": 1,
			"desk_launcher": onboarding.launcher_for(g["layout"]), "parent_unit_label": g["parent_unit_label"],
			"unit_label": g["unit_label"], "sub_unit_label": g["sub_unit_label"], "yield_uom": p["crop"]["harvest_uom"],
			"accent_color": g["accent_color"] or color, "uses_crop_cycles": 1 if p["properties"].get("uses_crop_cycles") else 0,
			"section_crops": [{"field_crop": crop}]})
	cp.clear_group_cache()
	return doc.name


def create(payload) -> dict:
	"""Check the whole payload, then make the crop and everything around it. Returns what was made:
	{crop, crop_name, crop_group, crop_key, category, product, varieties, units, cycles}."""
	require_manager()
	p = normalize(payload)
	errors = problems(p, context(p))
	if errors:
		frappe.throw(" ".join(dict.fromkeys(errors)), frappe.ValidationError)
	crop = p["crop"]
	uom = crop["harvest_uom"]

	category = crop["crop_group"]
	if crop["new_crop_group"]:
		cat = crop["new_crop_group"]
		category = _insert({"doctype": CROP_GROUP, "group_name": cat["group_name"], "is_group": 1,
			"parent_production_crop_group": cat["parent"]}).name
	product = ensure_item(crop["product"], uom) if crop["product"] else None
	if p["values"].get("harvest_container"):
		containers.ensure_uom(p["values"]["harvest_container"])

	fc_doc = _crop_doc(p, category, product)
	section = _group(p, fc_doc.name, crop["color"])

	varieties = []
	for v in variety_rows(p):
		item = ensure_item(v.pop("item"), uom)
		ages = v.pop("yield_by_age", None)
		row = {"doctype": VARIETY, "crop": section, "field_crop": fc_doc.name, "item": item, "enabled": 1, **v}
		if ages:
			row["yield_by_age"] = ages
		varieties.append(_insert(row).name)

	units, cycles = [], []
	cycle = p["first_cycle"]
	if cycle:
		by_name = {n.lower(): n for n in varieties}
		variety = by_name.get((cycle.get("variety") or "").lower()) or (varieties[0] if len(varieties) == 1 else None)
		item = frappe.db.get_value(VARIETY, variety, "item") if variety else product
		cycle_type = frappe.db.get_value(FIELD_CROP, fc_doc.name, "default_cycle_type") or "Season"
		for u in p["units"]:
			area, plants = frappe.db.get_value(UNIT, u, ["area_ha", "plant_count"]) or (None, None)
			cycles.append(_insert({"doctype": CYCLE, "unit": u, "crop": section, "field_crop": fc_doc.name, "variety": variety,
				"item": item, "cycle_type": cycle_type, "start_date": cycle["start_date"], "status": cycle["status"],
				"area_ha": area, "plant_count": plants}).name)
		units = list(p["units"])
	else:
		for u in p["units"]:
			doc = frappe.get_doc(UNIT, u)
			if doc.crop != section:
				doc.crop = section
				doc.flags.ignore_permissions = True
				doc.save()
			units.append(u)

	return {"crop": fc_doc.name, "crop_name": fc_doc.crop_name, "crop_group": section,
		"crop_key": frappe.db.get_value(SECTION, section, "crop_key"), "category": category, "product": product,
		"varieties": varieties, "units": units, "cycles": cycles}
