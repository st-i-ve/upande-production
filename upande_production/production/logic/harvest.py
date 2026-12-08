"""Field harvesting: data entry per block, cycle and day, posted as a Harvest Batch and stock.

Harvest is DATA ENTRY. Per block (and the running cycle picked) and day a supervisor on the phone or a clerk on the
desk enters what was picked: the number of containers for a crop harvested in containers (Crate, Bucket, Bunch, Bag:
logic/containers.py), else the weighed quantity, in total or per picker, optionally for a team (`record_entry`).
Scanning containers to a team and closing them into a batch (`close_batch`) is an add-on of a post-harvest app
(logic/post_harvest.py): without one it is refused.

A Harvest Batch (submittable) carries either. Submitting it, in the same transaction, posts

* a Stock Entry of type "Harvesting" (Material Receipt) in the crop's harvest unit at the *estimate*:
  containers x content per container (or the weighed quantity), into the harvest warehouse, on the
  block's cost centre;
* a Production Harvest for the block (the generic harvest record: Overview, Forecast, Block Costs);
* Casual Labour Work drafts per picker, with built-in labour only (qty = containers in the container's unit, or the
  weighed quantity in the harvest unit; Pending approval);
* for a crop with the tree yield model, an Avocado Harvest Log row (the tree-model pages still read that
  doctype; to be retired once they read Production Harvest);
* and, with a post-harvest app, its own packhouse linking (on_harvest_batch_submit).

The crate names (crate_count, avg_kg_per_crate, harvests_in_crates ...) are kept for the mobile app and old
records; they mean containers.

Cancelling the batch reverses all of it. Nothing here receives, weighs or packs the fruit.
"""

import frappe
from frappe.utils.nestedset import get_descendants_of
from frappe import _
from frappe.utils import cint, flt, getdate, now_datetime, today

from upande_production.production.logic import containers, field_crops, labour, post_harvest, unit_groups
from upande_production.production.logic.analytics import current_cycles
from upande_production.production.logic.settings import get_company

OPEN_STATUSES = ("Filling", "Full")
STOCK_ENTRY_TYPE = "Harvesting"
BATCH_LOG_PREFIX = "harvest-batch:"  # client_ref of the Avocado Harvest Log a batch writes


# ---------------------------------------------------------------- masters

def harvests_in_containers(section: str | None) -> bool:
	"""The section's legacy crate flag, or a crop of the section has the "Harvested in containers" property."""
	return containers.harvests_in_containers(section)


def container_crops() -> list[str]:
	"""Enabled Production Sections harvested in containers (or weighed through batches)."""
	return containers.container_sections()


# Thin aliases: the mobile app and older callers speak of crates.
harvests_in_crates = harvests_in_containers
crate_crops = container_crops


def resolve_farm(farm: str | None) -> str | None:
	"""A Farm by name, farm_name or abbreviation (the app sends its farm_name / farm_code)."""
	farm = (farm or "").strip()
	if not farm:
		return None
	if frappe.db.exists("Farm", farm):
		return farm
	return (frappe.db.get_value("Farm", {"farm_name": farm}) or frappe.db.get_value("Farm", {"abbreviation": farm}))


def crate_unit(unit: str) -> frappe._dict:
	"""The block (leaf Production Unit of a crop harvested in containers). Throws otherwise."""
	row = frappe.db.get_value(
		"Production Unit", unit, ["name", "crop", "farm", "company", "cost_center", "is_group", "avocado_block_code"], as_dict=True)
	if not row:
		frappe.throw(_("Block {0} not found").format(unit), frappe.ValidationError)
	if row.is_group:
		frappe.throw(_("{0} is a group; pick a block").format(unit), frappe.ValidationError)
	if not harvests_in_containers(row.crop):
		frappe.throw(_("{0} ({1}) is not harvested in containers").format(unit, row.crop), frappe.ValidationError)
	return row


container_unit = crate_unit


def entry_unit(unit: str) -> frappe._dict:
	"""The block of an entered harvest: a leaf Production Unit of any crop (a crop not harvested in containers
	enters its weighed quantity). Throws otherwise."""
	row = frappe.db.get_value(
		"Production Unit", unit, ["name", "crop", "farm", "company", "cost_center", "is_group", "avocado_block_code"], as_dict=True)
	if not row:
		frappe.throw(_("Block {0} not found").format(unit), frappe.ValidationError)
	if row.is_group:
		frappe.throw(_("{0} is a group; pick a block").format(unit), frappe.ValidationError)
	return row


def running_cycle(unit: str, cycle: str):
	"""The Active / Harvesting cycle `cycle` on `unit` (a block can run several, Hass and Fuerte); refuses any other."""
	cyc = frappe.db.get_value("Production Crop Cycle", {"name": cycle, "unit": unit, "status": ("in", ["Active", "Harvesting"])},
		["name", "item"], as_dict=True)
	if not cyc:
		frappe.throw(_("That cycle is not running on this block."), frappe.ValidationError)
	return cyc


def current_item(unit: str, crop: str, cycle: str | None = None) -> tuple[str, str | None]:
	"""(item, cycle) of the cycle being harvested: `cycle` when given (it must be running on the block), else the
	block's newest running cycle. Falls back to its latest cycle of any status."""
	if cycle:
		cyc = running_cycle(unit, cycle)
		if not cyc.item:
			frappe.throw(_("Cycle {0} has no item").format(cycle), frappe.ValidationError)
		return cyc.item, cyc.name
	cyc = current_cycles(crop).get(unit)
	if not (cyc and cyc.item):
		cyc = frappe.db.get_value("Production Crop Cycle", {"unit": unit, "item": ("is", "set")},
			["name", "item"], order_by="start_date desc", as_dict=True)
	if not (cyc and cyc.item):
		frappe.throw(_("Block {0} has no current cycle with an item; start a crop cycle first").format(unit),
			frappe.ValidationError)
	return cyc.item, cyc.name


def content_per_container(item: str | None, crop: str | None, field_crop: str | None = None,
		sub_crop: str | None = None) -> float:
	"""The item's own content, else the crop's, else the section's legacy Avg Kg per Crate (containers.py)."""
	return containers.content_per_container(item, crop, field_crop, sub_crop)


avg_kg_per_crate = content_per_container  # alias: older callers


def valuation_rate(item: str | None, crop: str | None, field_crop: str | None = None) -> float:
	"""Per-kg value of a harvest: the item's valuation rate, else the latest buyer price (of the item,
	else of the crop group), else the Price per Kg of the crop (Production Field Crop, with the tree yield model) or
	of its crop group (Production Section), else the Upande Production Settings fallback, else 0 (a receipt is then
	booked with allow_zero_valuation_rate)."""
	v = flt(frappe.db.get_value("Item", item, "valuation_rate")) if item else 0
	if v > 0:
		return v
	for filters in ([{"item": item}] if item else []) + ([{}] if crop else []):
		if crop:
			filters = {**filters, "crop": crop}
		v = flt(frappe.db.get_value("Buyer Commitment", {**filters, "price_per_uom": (">", 0)}, "price_per_uom",
			order_by="week_start desc"))
		if v > 0:
			return v
	from upande_production.production.logic import crop_settings

	v = flt(crop_settings.value(crop, "price_per_kg", field_crop)) if (crop or field_crop) else 0
	if v > 0:
		return v
	return flt(frappe.db.get_single_value("Upande Production Settings", "harvest_default_rate"))


def harvest_warehouse() -> str:
	wh = frappe.db.get_single_value("Upande Production Settings", "harvest_warehouse")
	if not wh:
		frappe.throw(_("Set the Harvest Warehouse in Upande Production Settings"), frappe.ValidationError)
	return wh


SCP_LOCATION_TYPES = ("Phase", "Pivot", "Section", "Block", "Farm")
BLOCKS_GROUP = "Production Blocks"


def block_warehouses() -> set[str]:
	"""Location warehouses, never harvest stores: those linked from a Production Unit (where chemicals
	and fertiliser are issued), SCP's location warehouses (Phase, Pivot, Section, Block, Farm) and
	anything under the "Production Blocks" group."""
	out = set(frappe.get_all("Production Unit", filters={"warehouse": ("is", "set")}, pluck="warehouse"))
	out.update(frappe.get_all("Warehouse", filters={"warehouse_type": ("in", SCP_LOCATION_TYPES)}, pluck="name"))
	for g in frappe.get_all("Warehouse", filters={"warehouse_name": BLOCKS_GROUP, "is_group": 1}, pluck="name"):
		out.update(get_descendants_of("Warehouse", g, ignore_permissions=True))
	return out


def stores(company: str | None = None) -> list[dict]:
	"""[{name, label}] - the stores a harvest may be received into: the company's non-group, enabled
	warehouses that are not block warehouses."""
	company = company or get_company()
	filters = {"is_group": 0, "disabled": 0}
	if company:
		filters["company"] = company
	blocks = block_warehouses()
	return [{"name": w.name, "label": w.warehouse_name or w.name} for w in frappe.get_all("Warehouse",
		filters=filters, fields=["name", "warehouse_name"], order_by="warehouse_name asc") if w.name not in blocks]


def default_store(farm: str | None = None) -> str:
	"""The last store a batch of the farm was received into (while it is still a valid store),
	else the Upande Production Settings harvest warehouse."""
	if farm:
		last = frappe.get_all("Harvest Batch", filters={"farm": farm, "docstatus": 1, "warehouse": ("is", "set")},
			pluck="warehouse", order_by="creation desc", limit=5)
		blocks = block_warehouses()
		for wh in last:
			if wh not in blocks and frappe.db.get_value("Warehouse", wh, "disabled") == 0:
				return wh
	return harvest_warehouse()


def check_store(warehouse: str, company: str | None = None) -> str:
	"""Throws unless `warehouse` is a store a harvest may be received into."""
	row = frappe.db.get_value("Warehouse", warehouse, ["is_group", "disabled", "company"], as_dict=True)
	if not row:
		frappe.throw(_("Warehouse {0} not found").format(warehouse), frappe.ValidationError)
	if row.is_group or row.disabled:
		frappe.throw(_("{0} cannot receive stock; pick a store").format(warehouse), frappe.ValidationError)
	if company and row.company != company:
		frappe.throw(_("{0} belongs to {1}, not {2}").format(warehouse, row.company, company), frappe.ValidationError)
	if warehouse in block_warehouses():
		frappe.throw(_("{0} is a block warehouse; harvested fruit is received into a store").format(warehouse),
			frappe.ValidationError)
	return warehouse


def ensure_stock_entry_type() -> str:
	if not frappe.db.exists("Stock Entry Type", STOCK_ENTRY_TYPE):
		doc = frappe.get_doc({"doctype": "Stock Entry Type", "__newname": STOCK_ENTRY_TYPE,
			"purpose": "Material Receipt"})
		doc.flags.ignore_permissions = True
		doc.insert()
	return STOCK_ENTRY_TYPE


def new_warehouse(name: str, company: str | None = None, parent: str | None = None, farm: str | None = None,
		is_group: int = 0) -> str:
	"""Create (or return) the warehouse `<name> - <abbr>`; sets the custom farm field when another app makes it mandatory."""
	company = company or get_company()
	wh = f"{name} - {frappe.db.get_value('Company', company, 'abbr')}"
	if frappe.db.exists("Warehouse", wh):
		return wh
	doc = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": name, "company": company, "is_group": is_group,
		"parent_warehouse": parent or frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("is", "not set")})})
	if frappe.get_meta("Warehouse").has_field("custom_farm"):
		doc.custom_farm = farm or frappe.db.get_value("Production Unit", {"company": company, "farm": ("is", "set")}, "farm")
	doc.insert(ignore_permissions=True)
	return doc.name


def ensure_harvest_warehouse(name: str = "Harvest Store", company: str | None = None) -> str:
	"""Create a warehouse under the company's group warehouse and make it the harvest warehouse
	when none is set. Returns the warehouse that Upande Production Settings ends up using."""
	current = frappe.db.get_single_value("Upande Production Settings", "harvest_warehouse")
	if current and frappe.db.exists("Warehouse", current):
		return current
	company = company or get_company()
	abbr = frappe.db.get_value("Company", company, "abbr")
	wh = f"{name} - {abbr}"
	if not frappe.db.exists("Warehouse", wh):
		parent = frappe.db.get_value("Warehouse", {"company": company, "is_group": 1, "parent_warehouse": ("is", "not set")})
		doc = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": name, "company": company, "parent_warehouse": parent})
		if frappe.get_meta("Warehouse").has_field("custom_farm"):  # another app on the site makes the farm mandatory
			doc.custom_farm = frappe.db.get_value("Production Unit", {"company": company, "farm": ("is", "set")}, "farm")
		doc.insert(ignore_permissions=True)
	frappe.db.set_single_value("Upande Production Settings", "harvest_warehouse", wh)
	return wh


def harvest_operation(crop: str, work_uom: str = "Crate") -> str:
	"""The crop's harvest operation counted in `work_uom` (the container, or the harvest unit when weighed): an
	existing harvest operation in that unit, else "Harvesting" when it has that unit (or none), else a new
	"Harvesting" ("Harvesting (<unit>)" when "Harvesting" already counts something else)."""
	work_uom = work_uom or "Crate"
	op = frappe.db.get_value("Field Operation", {"crop": crop, "is_harvest": 1, "work_uom": work_uom})
	if op:
		return op
	plain = frappe.db.get_value("Field Operation", {"crop": crop, "operation_name": "Harvesting"}, ["name", "work_uom"],
		as_dict=True)
	if plain and (not plain.work_uom or plain.work_uom == work_uom):
		return plain.name
	name = "Harvesting" if not plain else f"Harvesting ({work_uom})"
	op = frappe.db.get_value("Field Operation", {"crop": crop, "operation_name": name})
	if op:
		return op
	containers.ensure_uom(work_uom)
	doc = frappe.get_doc({"doctype": "Field Operation", "crop": crop, "operation_name": name,
		"category": "Harvesting", "work_uom": work_uom, "is_harvest": 1})
	doc.insert(ignore_permissions=True)
	return doc.name


# ---------------------------------------------------------------- batch posting

def team_members(team: str | None) -> list[str]:
	"""The team's pickers in order; a team with no members is its leader; no team is nobody."""
	if not team:
		return []
	members = [m for m in frappe.get_all("Harvest Team Member", filters={"parent": team, "parenttype": "Harvest Team"},
		pluck="employee", order_by="idx asc") if m]
	if not members:
		leader = frappe.db.get_value("Harvest Team", team, "team_leader")
		members = [leader] if leader else []
	return members


def assign_pickers(rows, team: str | None):
	"""Scanned containers without a picker are shared one by one (round robin) over the team's members."""
	members = team_members(team)
	i = 0
	for r in rows:
		if r.harvestor or not members:
			continue
		r.harvestor = members[i % len(members)]
		i += 1


def split(total, n: int, whole: bool) -> list:
	"""`total` shared over `n` people: whole numbers (the first ones take the remainder) or quantities to 3 decimals
	(the last one takes the rounding). Pure."""
	if n <= 0:
		return []
	if whole:
		total = cint(total)
		base, extra = divmod(total, n)
		return [base + (1 if i < extra else 0) for i in range(n)]
	total = flt(total)
	each = round(total / n, 3)
	out = [each] * (n - 1)
	return out + [round(total - sum(out), 3)]


def share_over_team(rows: list[dict], team: str | None, field: str, whole: bool) -> list[dict]:
	"""Entered rows: a row with no picker is shared evenly over the team's members (none when there is no team, the
	row then stays unassigned: no picker work). Rows are dicts {harvestor, <field>}."""
	members = team_members(team)
	out = []
	for r in rows:
		if r.get("harvestor") or not members:
			out.append(r)
			continue
		for emp, part in zip(members, split(r.get(field), len(members), whole)):
			if part:
				out.append({**r, "harvestor": emp, field: part})
	return out


def validate_batch(doc):
	scanned = any(r.crate_scan for r in doc.crates)
	unit = crate_unit(doc.unit) if scanned else entry_unit(doc.unit)
	doc.entry_mode = "Scan" if scanned else "Entry"
	doc.crop, doc.farm = unit.crop, unit.farm
	doc.item, doc.cycle = current_item(doc.unit, doc.crop, doc.cycle or None)
	doc.crop = unit_groups.record_group(doc.cycle, None, doc.crop)  # the cycle's crop group, else the block's
	doc.field_crop, doc.sub_crop = (frappe.db.get_value("Production Crop Cycle", doc.cycle, ["field_crop", "sub_crop"]) if doc.cycle else None) or (None, None)
	c = containers.of(doc.crop, doc.field_crop, doc.sub_crop)
	doc.container = c["container"]
	doc.uom = field_crops.harvest_uom(doc.field_crop, "Kg", doc.sub_crop)
	if doc.container:
		containers.ensure_uom(doc.container)
		if scanned:
			_validate_scans(doc)
		else:
			_validate_counted(doc)
		doc.weighed_qty = 0
		doc.avg_kg_per_crate = content_per_container(doc.item, doc.crop, doc.field_crop, doc.sub_crop)
		doc.estimated_kg = containers.total_qty(doc.crate_count, doc.avg_kg_per_crate)
	else:
		_validate_weighed(doc)
		doc.avg_kg_per_crate = 0
		doc.estimated_kg = containers.total_qty(0, 0, doc.weighed_qty)
	doc.warehouse = check_store(doc.warehouse or default_store(doc.farm), unit.company)
	doc.cost_center = unit.cost_center
	doc.valuation_rate = valuation_rate(doc.item, doc.crop, doc.field_crop)
	doc.status = "Closed"
	doc.harvest_date = doc.harvest_date or today()
	if getdate(doc.harvest_date) > getdate(today()):
		frappe.throw(_("A harvest cannot be recorded for a day still to come"), frappe.ValidationError)


def _validate_counted(doc):
	"""An entered harvest of a crop harvested in containers: rows of picker + number of containers."""
	if any(flt(r.qty) > 0 and not cint(r.containers) for r in doc.crates):
		frappe.throw(_("{0} is harvested in {1}: enter the number of {1}, not a weight").format(
			doc.field_crop or doc.crop, containers.label(doc.container)), frappe.ValidationError)
	if any(cint(r.containers) < 0 for r in doc.crates):
		frappe.throw(_("The number of {0} cannot be negative").format(containers.label(doc.container)), frappe.ValidationError)
	rows = [{"harvestor": r.harvestor or None, "containers": cint(r.containers)} for r in doc.crates if cint(r.containers) > 0]
	if not rows:
		frappe.throw(_("Enter the number of {0} picked").format(containers.label(doc.container)), frappe.ValidationError)
	doc.set("crates", share_over_team(rows, doc.team, "containers", whole=True))
	doc.crate_count = sum(cint(r.containers) for r in doc.crates)


def _validate_weighed(doc):
	"""A weighed harvest (no container): rows of picker + quantity, no scans."""
	if any(r.crate_scan for r in doc.crates):
		frappe.throw(_("{0} is weighed, not harvested in containers: send the quantity, not scans").format(
			doc.field_crop or doc.crop), frappe.ValidationError)
	if any(cint(r.containers) > 0 and not flt(r.qty) for r in doc.crates):
		frappe.throw(_("{0} is weighed, not harvested in containers: enter the quantity in {1}").format(
			doc.field_crop or doc.crop, doc.uom or "Kg"), frappe.ValidationError)
	if any(flt(r.qty) < 0 for r in doc.crates):
		frappe.throw(_("A weighed quantity cannot be negative"), frappe.ValidationError)
	rows = [{"harvestor": r.harvestor or None, "qty": flt(r.qty)} for r in doc.crates if flt(r.qty) > 0]
	if not rows:
		frappe.throw(_("A weighed harvest batch needs a quantity"), frappe.ValidationError)
	doc.set("crates", share_over_team(rows, doc.team, "qty", whole=False))
	doc.crate_count = 0
	doc.weighed_qty = round(sum(flt(r.qty) for r in doc.crates), 3)


def _validate_scans(doc):
	if any(not r.crate_scan for r in doc.crates):
		frappe.throw(_("A scanned batch carries scanned {0} only").format(containers.label(doc.container)),
			frappe.ValidationError)
	seen = set()
	for r in doc.crates:
		scan = frappe.db.get_value("Harvest Crate Scan", r.crate_scan,
			["crate_id", "status", "block_ref", "team_id", "batch_id_ref", "harvestor"], as_dict=True) if r.crate_scan else None
		if not scan:
			frappe.throw(_("Row {0}: crate scan not found").format(r.idx), frappe.ValidationError)
		if r.crate_scan in seen:
			frappe.throw(_("Row {0}: {1} is listed twice").format(r.idx, scan.crate_id), frappe.ValidationError)
		seen.add(r.crate_scan)
		if scan.batch_id_ref and scan.batch_id_ref != doc.name:
			frappe.throw(_("Crate {0} is already in batch {1}").format(scan.crate_id, scan.batch_id_ref), frappe.ValidationError)
		if scan.status not in OPEN_STATUSES and scan.batch_id_ref != doc.name:
			frappe.throw(_("Crate {0} is {1}, not open").format(scan.crate_id, scan.status), frappe.ValidationError)
		if scan.block_ref != doc.unit:
			frappe.throw(_("Crate {0} was scanned for {1}, not {2}").format(scan.crate_id, scan.block_ref, doc.unit),
				frappe.ValidationError)
		r.crate_id = scan.crate_id
		r.harvestor = r.harvestor or scan.harvestor
		r.qty, r.containers = 0, 1
	assign_pickers(doc.crates, doc.team)
	doc.crate_count = len(doc.crates)


def _stock_entry(doc, company: str):
	ensure_stock_entry_type()
	rate = flt(doc.valuation_rate)
	se = frappe.get_doc({
		"doctype": "Stock Entry", "stock_entry_type": STOCK_ENTRY_TYPE, "purpose": "Material Receipt",
		"company": company, "posting_date": doc.harvest_date, "to_warehouse": doc.warehouse,
		"production_harvest_batch": doc.name,
		"remarks": _("Harvest {0}: {1} from {2}{3}").format(doc.name, _what(doc), doc.unit,
			_(", team {0}").format(doc.team_number or doc.team) if doc.team else ""),
		"items": [{
			"item_code": doc.item, "qty": doc.estimated_kg, "uom": doc.uom or "Kg",
			"stock_uom": frappe.db.get_value("Item", doc.item, "stock_uom") or doc.uom or "Kg", "conversion_factor": 1,
			"t_warehouse": doc.warehouse, "cost_center": doc.cost_center, "basic_rate": rate,
			"allow_zero_valuation_rate": 0 if rate else 1,
			"production_harvest_batch": doc.name, "production_unit": doc.unit, "production_crates": doc.crate_count,
		}],
	})
	se.flags.ignore_permissions = True
	se.insert()
	se.submit()
	return se


def _what(doc) -> str:
	"""'12 crates', '3 bunches', 'weighed 41.5 Kg'."""
	if not doc.get("container"):
		return f"weighed {flt(doc.estimated_kg):g} {doc.uom or ''}".strip()
	n = cint(doc.crate_count)
	return f"{n} {containers.label(doc.container, n)}"


def _uses_tree_model(doc) -> bool:
	from upande_production.production.logic import crop_properties as cp

	return cp.has_property(doc.crop, "tree_yield_model", doc.field_crop or None, doc.sub_crop or None)


def _avocado_log(doc, pickers: int):
	"""The tree-model pages still read Avocado Harvest Log, so a batch of a crop with the tree yield model on a
	block with a block code writes one row (estimated kg). The generic record is the Production Harvest; this row
	goes once those pages read it. pickers_count is held inside the plausible kg-per-picker-day band so the row is
	not thrown out as a data problem: a batch is part of a day, not a picker-day."""
	code, section = frappe.db.get_value("Production Unit", doc.unit, ["avocado_block_code", "crop"]) or (None, None)
	if not code or not frappe.db.exists("Avocado Yield Block", code) or not _uses_tree_model(doc):
		return None
	from upande_production.api.avocado_model import load_model, with_model
	lo, hi = load_model(with_model(doc.crop or section))["plausible_rate"]
	kg = flt(doc.estimated_kg)
	n = max(int(kg // hi) + (1 if kg % hi else 0), min(max(pickers, 1), max(int(kg // lo), 1)))
	log = frappe.get_doc({
		"doctype": "Avocado Harvest Log", "naming_series": "AHL-.YYYY.-.####", "harvest_date": doc.harvest_date,
		"orchard_block": code, "farm": doc.farm, "variety": doc.item, "total_kg": kg, "pickers_count": n,
		"bins_harvested": doc.crate_count, "status": "Batched (estimated)",
		"client_ref": BATCH_LOG_PREFIX + doc.name,
		"notes": f"Estimated from {_what(doc)} x {flt(doc.avg_kg_per_crate):g} {doc.uom or 'kg'} ({doc.name}).",
	})
	log.insert(ignore_permissions=True)
	return log.name


def post_batch(doc):
	"""on_submit: stock entry, production harvest, picker work drafts, tree-model log, containers -> Batched."""
	company = frappe.db.get_value("Production Unit", doc.unit, "company") or get_company()
	se = _stock_entry(doc, company)
	harvest = frappe.get_doc({
		"doctype": "Production Harvest", "harvest_date": doc.harvest_date, "unit": doc.unit, "crop": doc.crop,
		"cycle": doc.cycle, "field_crop": doc.field_crop, "sub_crop": doc.sub_crop, "item": doc.item, "qty": doc.estimated_kg, "uom": doc.uom or "Kg",
		"harvest_batch": doc.name, "stock_entry": se.name,
	})
	harvest.insert(ignore_permissions=True)

	per_picker = picker_work(doc.crates, bool(doc.container))
	# the work unit is the container (Crate, Bucket, Bunch ...), or the harvest unit for a weighed harvest
	work_uom = doc.container or doc.uom or "Kg"
	op = harvest_operation(doc.crop, work_uom)
	# connected: pickers' work (and pay) is recorded in Work Management, not as production work drafts
	for emp, n in ({} if labour.connected() else per_picker).items():
		frappe.get_doc({
			"doctype": "Casual Labour Work", "work_date": doc.harvest_date, "employee": emp, "unit": doc.unit,
			"cycle": doc.cycle, "operation": op, "qty": n, "uom": work_uom, "approval_status": "Pending",
			"harvest_batch": doc.name,
		}).insert(ignore_permissions=True)

	log = _avocado_log(doc, len(per_picker))
	for r in doc.crates:
		if r.crate_scan:
			frappe.db.set_value("Harvest Crate Scan", r.crate_scan, {"status": "Batched", "batch_id_ref": doc.name})
	doc.db_set({"stock_entry": se.name, "production_harvest": harvest.name, "avocado_harvest_log": log},
		update_modified=False)
	post_harvest.notify("submit", doc)  # the post-harvest app links the batch to its packhouse records


def picker_work(rows, counted: bool) -> dict:
	"""{picker: qty}: containers per picker (an entered row's count, a scanned row is one), or the weighed quantity
	per picker. Rows with no picker are nobody's work. Pure over row objects."""
	out: dict = {}
	for r in rows:
		if not r.get("harvestor"):
			continue
		n = (cint(r.get("containers")) or 1) if counted else flt(r.get("qty"))
		out[r.harvestor] = out.get(r.harvestor, 0) + n
	return out


def reverse_batch(doc):
	"""before_cancel: undo everything the batch posted. Approved picker work blocks the cancel."""
	approved = frappe.get_all("Casual Labour Work", filters={"harvest_batch": doc.name, "docstatus": 1}, pluck="name")
	if approved:
		frappe.throw(_("Picker work {0} is already approved; reject it before cancelling the batch").format(", ".join(approved)),
			frappe.ValidationError)
	post_harvest.notify("cancel", doc)  # the post-harvest app lets go of its packhouse links first
	if doc.stock_entry and frappe.db.get_value("Stock Entry", doc.stock_entry, "docstatus") == 1:
		se = frappe.get_doc("Stock Entry", doc.stock_entry)
		se.flags.ignore_permissions = True
		# the batch links to the entry and Frappe refuses to cancel a linked document: drop the link for the
		# cancel, then restore it so the cancelled batch still shows its (cancelled) stock entry
		doc.db_set("stock_entry", None, update_modified=False)
		try:
			se.cancel()
		finally:
			doc.db_set("stock_entry", se.name, update_modified=False)
	harvest, log = doc.production_harvest, doc.avocado_harvest_log
	doc.db_set({"production_harvest": None, "avocado_harvest_log": None}, update_modified=False)
	if harvest and frappe.db.exists("Production Harvest", harvest):
		frappe.delete_doc("Production Harvest", harvest, force=True, ignore_permissions=True)
	if log and frappe.db.exists("Avocado Harvest Log", log):
		frappe.delete_doc("Avocado Harvest Log", log, force=True, ignore_permissions=True)
	for name in frappe.get_all("Casual Labour Work", filters={"harvest_batch": doc.name, "docstatus": 0}, pluck="name"):
		frappe.delete_doc("Casual Labour Work", name, force=True, ignore_permissions=True)
	for r in doc.crates:  # the crates are open again, back with their team
		if r.crate_scan and frappe.db.exists("Harvest Crate Scan", r.crate_scan):
			frappe.db.set_value("Harvest Crate Scan", r.crate_scan, {"status": "Filling", "batch_id_ref": None})


# ---------------------------------------------------------------- closing a team's crates

def open_scans(team: str, unit: str, cycle: str | None = None) -> list[str]:
	"""The team's open containers on the block. With `cycle`, only crates scanned for that cycle (or for none: an
	older app version sends no cycle); without, all of them."""
	rows = open_scan_rows(team, unit)
	return [r.name for r in rows if not cycle or not r.cycle or r.cycle == cycle]


def open_scan_rows(team: str, unit: str):
	return frappe.get_all("Harvest Crate Scan",
		filters={"team_id": team, "block_ref": unit, "status": ("in", OPEN_STATUSES)}, fields=["name", "cycle"],
		order_by="allocated_at asc, creation asc")


def close_batch(team: str, unit: str, harvest_date=None, warehouse: str | None = None, cycle: str | None = None):
	"""Close the team's open crates for the block into a submitted Harvest Batch (None if there are none).
	The stock is received into `warehouse` (a store), default `default_store(farm)`. Scanning is the post-harvest
	app's add-on: without one this is refused (record_entry is the default way)."""
	post_harvest.require_scanning()
	if cycle:
		running_cycle(unit, cycle)
	else:
		# no cycle sent (older app): when every open crate was scanned for the same cycle, that is the one
		seen = {r.cycle for r in open_scan_rows(team, unit)}
		if len(seen) == 1 and None not in seen and "" not in seen:
			one = seen.pop()
			if frappe.db.exists("Production Crop Cycle", {"name": one, "unit": unit, "status": ("in", ["Active", "Harvesting"])}):
				cycle = one
	scans = open_scans(team, unit, cycle)
	if not scans:
		return None
	doc = frappe.get_doc({
		"doctype": "Harvest Batch", "team": team, "unit": unit, "cycle": cycle or None, "harvest_date": harvest_date or today(),
		"crates": [{"crate_scan": s} for s in scans],
		"warehouse": warehouse or None,
	})
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return doc


def entry_lines(containers_count=None, qty=None, rows=None, harvestor: str | None = None) -> list[dict]:
	"""The batch rows of an entry: `rows` [{harvestor, containers | qty}], else one total (`containers_count` or
	`qty`, credited to `harvestor` when given). Rows with nothing on them are dropped. Pure over dicts."""
	out = []
	for r in rows or []:
		r = dict(r or {})
		n, q = cint(r.get("containers")), flt(r.get("qty"))
		if n or q:
			out.append({"harvestor": (r.get("harvestor") or None), "containers": n, "qty": q})
	if not out and (cint(containers_count) or flt(qty)):
		out = [{"harvestor": harvestor or None, "containers": cint(containers_count), "qty": flt(qty)}]
	return out


def record_entry(unit: str, cycle: str | None = None, harvest_date=None, containers_count=None, qty=None, rows=None,
		team: str | None = None, harvestor: str | None = None, warehouse: str | None = None):
	"""Record an entered harvest (the default way) as a submitted Harvest Batch and return it.

	A crop harvested in containers enters the number of containers (`containers_count`, or `rows` [{harvestor,
	containers}]); any other crop enters the weighed quantity in its harvest unit (`qty`, or `rows` [{harvestor,
	qty}]). A total with no picker is credited to `harvestor`, else shared evenly over the `team`'s members, else
	nobody's work. `cycle` is the running cycle harvested (a block can run several); default the block's newest."""
	entry_unit(unit)
	if cycle:
		running_cycle(unit, cycle)
	lines = entry_lines(containers_count, qty, rows, harvestor)
	if not lines:
		frappe.throw(_("Enter the number of containers or the weighed quantity"), frappe.ValidationError)
	for r in lines:
		if r["harvestor"] and not frappe.db.exists("Employee", r["harvestor"]):
			frappe.throw(_("Picker {0} not found").format(r["harvestor"]), frappe.ValidationError)
	if team and not frappe.db.exists("Harvest Team", team):
		frappe.throw(_("Team {0} not found").format(team), frappe.ValidationError)
	doc = frappe.get_doc({
		"doctype": "Harvest Batch", "team": team or None, "unit": unit, "cycle": cycle or None,
		"harvest_date": harvest_date or today(), "crates": lines, "warehouse": warehouse or None,
	})
	doc.flags.ignore_permissions = True
	doc.insert()
	doc.submit()
	return doc


def close_weighed(team: str | None, unit: str, qty=None, rows=None, harvest_date=None, warehouse: str | None = None,
		cycle: str | None = None, harvestor: str | None = None):
	"""A weighed harvest (a crop with no container): `rows` [{harvestor, qty}], or one `qty` (credited to `harvestor`,
	else shared evenly over the team). Kept for the phone's record_weighed_harvest; it is record_entry."""
	if not entry_lines(None, qty, [r for r in (rows or []) if flt(frappe._dict(r).qty) > 0], harvestor):
		frappe.throw(_("Send the weighed quantity"), frappe.ValidationError)
	return record_entry(unit, cycle=cycle, harvest_date=harvest_date, qty=qty,
		rows=[{"harvestor": frappe._dict(r).harvestor, "qty": frappe._dict(r).qty} for r in rows or []] or None,
		team=team, harvestor=harvestor, warehouse=warehouse)
