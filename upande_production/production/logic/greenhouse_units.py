"""Production Units for the flower blocks and rose greenhouses (greenhouse convergence, phase 1: copy).

Two sources, each skipped where it is missing:

* Margin Par: each Block (upande_propagation) gets a Warehouse `<Block name> - <abbr>` under its farm's group
  warehouse and a Production Unit of type "Block" on it. The Block, its Beds and its cycles are not touched: phase 2
  points `Block.greenhouse` and `Bed.greenhouse` at the warehouse.
* Kaitet: each Greenhouse-type Warehouse that holds Beds and has no unit gets a Production Unit of type "Greenhouse"
  on it (no new warehouse), in the one crop group whose unit word is Greenhouse (none or several: nothing is made,
  the count is reported; Mutara has none).

Every unit sits under its farm's parent unit (type "Farm", made once per farm). No cost centre is made: units are
inserted with `flags.in_cc_sync` and keep an empty cost_center for accounts to assign. Matched on the warehouse, so
a second run makes nothing.
"""

import frappe
from frappe.utils import flt

from upande_production.production.logic import flower_groups

UNIT = "Production Unit"
SECTION = "Production Section"
FARM_TYPE = "Farm"
BLOCK_TYPE = "Block"
GREENHOUSE_TYPE = "Greenhouse"


def _has(doctype) -> bool:
	return bool(frappe.db.exists("DocType", doctype)) and frappe.db.table_exists(doctype)


def _col(doctype, field) -> bool:
	return _has(doctype) and frappe.db.has_column(doctype, field)


def area_ha(net_ha, area_sqm) -> float:
	"""Pure: the block's area in hectares: its net area, else its area in m² / 10,000."""
	return round(flt(net_ha) or flt(area_sqm) / 10000.0, 4)


def unit_status(running: bool) -> str:
	return "Active" if running else "Fallow"


def block_group(running_group, flagged) -> str:
	"""Pure: the crop group of a block: its running cycle's, else by its summer-flower flag."""
	if running_group:
		return running_group
	return flower_groups.FLAGGED_BLOCK_GROUP if flagged else flower_groups.UNFLAGGED_BLOCK_GROUP


# -- warehouses ------------------------------------------------------------------------------------------------


def _company_of_farm(farm):
	return frappe.db.get_value("Farm", farm, "company") if farm and _col("Farm", "company") else None


def farm_group_warehouse(farm, company, report) -> str | None:
	"""The farm's group warehouse: by its farm field, else the `<code>-<Farm> - <abbr>` name, else a new
	`<Farm> Blocks - <abbr>` under the company's root warehouse."""
	if _col("Warehouse", "custom_farm"):
		wh = frappe.db.get_value("Warehouse", {"is_group": 1, "custom_farm": farm, "company": company}, "name")
		if wh:
			return wh
	abbr = frappe.db.get_value("Company", company, "abbr")
	wh = frappe.db.get_value("Warehouse", {"is_group": 1, "company": company, "name": ("like", f"%-{farm} - {abbr}")}, "name")
	if wh:
		return wh
	name = f"{farm} Blocks - {abbr}"
	if frappe.db.exists("Warehouse", name):
		return name
	root = frappe.db.get_value("Warehouse", {"is_group": 1, "company": company, "parent_warehouse": ("is", "not set")}, "name")
	doc = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": f"{farm} Blocks", "is_group": 1, "company": company,
		"parent_warehouse": root})
	if _col("Warehouse", "custom_farm"):
		doc.custom_farm = farm
	doc.insert(ignore_permissions=True)
	report["group_warehouses_made"].append(doc.name)
	return doc.name


def block_warehouse(block, farm, company, report) -> str | None:
	"""The block's warehouse: `Block.greenhouse` when set, else `<Block name> - <abbr>` (made when missing)."""
	wh = frappe.db.get_value("Block", block, "greenhouse") if _col("Block", "greenhouse") else None
	if wh:
		return wh
	wh = frappe.db.get_value("Warehouse", {"warehouse_name": block, "company": company, "is_group": 0}, "name")
	if wh:
		return wh
	parent = farm_group_warehouse(farm, company, report)
	doc = frappe.get_doc({"doctype": "Warehouse", "warehouse_name": block, "is_group": 0, "company": company,
		"parent_warehouse": parent})
	if frappe.db.exists("Warehouse Type", BLOCK_TYPE):
		doc.warehouse_type = BLOCK_TYPE
	if _col("Warehouse", "custom_farm"):
		doc.custom_farm = farm
	doc.insert(ignore_permissions=True)
	report["warehouses_made"] += 1
	return doc.name


# -- units -----------------------------------------------------------------------------------------------------


def _insert_unit(values) -> str:
	doc = frappe.get_doc({"doctype": UNIT, **values})
	doc.flags.in_cc_sync = True  # never a cost centre (decision 2026-12-09)
	doc.insert(ignore_permissions=True)
	return doc.name


def farm_unit(farm, group, company, report) -> str | None:
	"""The farm's parent unit (type Farm), made once."""
	if not farm or not frappe.db.exists("Production Unit Type", FARM_TYPE):
		return None
	name = frappe.db.get_value(UNIT, {"farm": farm, "unit_type": FARM_TYPE, "is_group": 1}, "name")
	if name:
		return name
	unit_name = farm if not frappe.db.exists(UNIT, farm) else f"{farm} ({FARM_TYPE})"
	name = _insert_unit({"unit_name": unit_name, "crop": group, "farm": farm, "company": company,
		"unit_type": FARM_TYPE, "is_group": 1, "status": "Active"})
	report["farm_units_made"].append(name)
	return name


def _running_groups() -> dict:
	"""{block: crop group} of each block's latest running old cycle (by its variety's Production Variety)."""
	if not (_col("Crop Cycle", "custom_block") and _has("Production Variety")):
		return {}
	status = "custom_sf_cycle_status" if _col("Crop Cycle", "custom_sf_cycle_status") else "status"
	rows = frappe.db.sql(f"""select cc.custom_block, pv.crop from `tabCrop Cycle` cc
		join `tabProduction Variety` pv on pv.item = cc.variety
		where ifnull(cc.custom_block, '') != '' and ifnull(cc.`{status}`, '') not in ('Ended', 'Planned')
		order by ifnull(cc.planting_date, cc.creation) asc""")
	return {block: crop for block, crop in rows}


def from_blocks(report) -> None:
	if not _has("Block") or not frappe.db.count("Block"):
		return
	running = _running_groups()
	flag = _col("Block", "custom_is_summer_flower_block")
	fields = ["name", "farm", "block_area"] + [f for f in ("custom_net_area_ha", "custom_is_summer_flower_block",
		"plant_count") if _col("Block", f)]
	for b in frappe.get_all("Block", fields=fields, order_by="name", limit_page_length=0):
		report["blocks"] += 1
		company = _company_of_farm(b.farm)
		if not company:
			report["skipped"].append((b.name, "farm has no company"))
			continue
		group = block_group(running.get(b.name), b.get("custom_is_summer_flower_block") if flag else 0)
		if not frappe.db.exists(SECTION, group):
			report["skipped"].append((b.name, f"crop group {group} does not exist"))
			continue
		wh = block_warehouse(b.name, b.farm, company, report)
		if frappe.db.exists(UNIT, {"warehouse": wh}):
			report["units_existing"] += 1
			continue
		if frappe.db.exists(UNIT, b.name):
			report["skipped"].append((b.name, "a unit of that name is on another warehouse"))
			continue
		parent = farm_unit(b.farm, group, company, report)
		_insert_unit({"unit_name": b.name, "crop": group, "farm": b.farm, "company": company, "unit_type": BLOCK_TYPE,
			"warehouse": wh, "area_ha": area_ha(b.get("custom_net_area_ha"), b.block_area),
			"plant_count": b.get("plant_count") or 0, "status": unit_status(b.name in running),
			"parent_production_unit": parent})
		report["units_made"] += 1


def greenhouse_group() -> str | None:
	"""The crop group for rose greenhouses: the one section whose unit word is Greenhouse (none or several: None)."""
	rows = frappe.get_all(SECTION, filters={"unit_label": GREENHOUSE_TYPE}, pluck="name")
	return rows[0] if len(rows) == 1 else None


def from_greenhouse_warehouses(report) -> None:
	if not (_has("Bed") and _col("Bed", "greenhouse") and _col("Warehouse", "warehouse_type")):
		return
	whs = [r[0] for r in frappe.db.sql("""select w.name from `tabWarehouse` w
		where w.warehouse_type = %s and w.is_group = 0
		and exists (select 1 from `tabBed` b where b.greenhouse = w.name)
		and not exists (select 1 from `tabProduction Unit` u where u.warehouse = w.name)
		order by w.name""", GREENHOUSE_TYPE)]
	if not whs:
		return
	group = greenhouse_group()
	if not group:
		report["greenhouses_waiting"] = len(whs)
		return
	fields = ["name", "warehouse_name", "company"] + [f for f in ("custom_farm", "custom_area_ha") if _col("Warehouse", f)]
	for w in frappe.get_all("Warehouse", filters={"name": ("in", whs)}, fields=fields, limit_page_length=0):
		farm = w.get("custom_farm")
		unit_name = w.warehouse_name if not frappe.db.exists(UNIT, w.warehouse_name) else w.name
		if frappe.db.exists(UNIT, unit_name):
			report["skipped"].append((w.name, "a unit of that name exists"))
			continue
		parent = farm_unit(farm, group, w.company, report)
		_insert_unit({"unit_name": unit_name, "crop": group, "farm": farm, "company": w.company,
			"unit_type": GREENHOUSE_TYPE, "warehouse": w.name, "area_ha": flt(w.get("custom_area_ha")),
			"status": "Active", "parent_production_unit": parent})
		report["units_made"] += 1


def run() -> dict:
	report = {"blocks": 0, "units_made": 0, "units_existing": 0, "warehouses_made": 0, "group_warehouses_made": [],
		"farm_units_made": [], "skipped": [], "greenhouses_waiting": 0}
	if not _has(UNIT):
		return report
	from_blocks(report)
	from_greenhouse_warehouses(report)
	return report
