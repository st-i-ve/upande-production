"""Desk API: record a harvest by entry (the Record harvest dialog) and list what was recorded.

Harvest is data entry (production/logic/harvest.py record_entry): per block, running cycle and day the clerk enters
the number of containers of a crop harvested in containers, or the weighed quantity of any other crop, in total or
per picker, optionally for a team. Each entry posts a Harvest Batch -> Harvesting stock entry in the crop's harvest
unit, a Production Harvest and, with built-in labour, picker work drafts. Scanning is a post-harvest app's add-on.
"""

import frappe
from frappe import _
from frappe.utils import add_days, cint, getdate, today

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import containers, field_crops, harvest as H, labourers, post_harvest, unit_groups
from upande_production.production.logic.analytics import running_cycles

BATCH = "Harvest Batch"
LIST_DAYS = 30


def _cycle_keys(section, cy) -> dict:
	"""What the dialog shows of a running cycle: its crop label and how it is harvested (container or weighed)."""
	c = containers.of(section, cy.field_crop, cy.sub_crop)
	return {
		"cycle": cy.name, "item": cy.item, "variety": cy.variety, "field_crop": cy.field_crop, "sub_crop": cy.sub_crop,
		"label": field_crops.label(cy.field_crop, cy.variety, cy.sub_crop) or cy.item or cy.name,
		"container": c["container"], "container_label": containers.label(c["container"]),
		"content_per_container": c["content"], "weighed": not c["container"],
		"harvest_uom": field_crops.harvest_uom(cy.field_crop, c.get("uom") or "Kg", cy.sub_crop),
	}


@frappe.whitelist(methods=["POST"])
@run
def entry_options(crop, farm=None, block=None):
	"""For the Record harvest dialog: {farms[{name, label}], blocks[{name, label, farm, cycles[...]}], teams[{name,
	team_number, unit, members[{employee, employee_name}]}], pickers[{name, employee_name}], stores[{name, label}],
	default_store, scanning}. Blocks are the section's leaf blocks with a running cycle, narrowed by farm / block."""
	frappe.has_permission(BATCH, "create", throw=True)
	units = frappe.get_all("Production Unit", filters={"crop": crop, "is_group": 0, "status": ("!=", "Retired")},
		fields=["name", "unit_name", "farm"], order_by="unit_name asc", limit_page_length=0)
	cycles = running_cycles(crop)
	farm_names = dict(frappe.get_all("Farm", filters={"name": ("in", list({u.farm for u in units if u.farm}) or [""])},
		fields=["name", "farm_name"], as_list=True))
	farms = [{"name": f, "label": farm_names.get(f) or f} for f in sorted({u.farm for u in units if u.farm and cycles.get(u.name)})]
	blocks = []
	for u in units:
		running = cycles.get(u.name) or []
		if not running or (farm and u.farm != farm) or (block and u.name != block):
			continue
		blocks.append({"name": u.name, "label": u.unit_name or u.name, "farm": u.farm,
			"cycles": [_cycle_keys(crop, cy) for cy in reversed(running)]})  # newest first: the default
	teams = []
	for t in frappe.get_all("Harvest Team", fields=["name", "team_number", "unit"], order_by="team_number asc"):
		members = frappe.get_all("Harvest Team Member", filters={"parent": t.name, "parenttype": "Harvest Team"},
			fields=["employee", "employee_name"], order_by="idx asc")
		teams.append({**t, "members": [m for m in members if m.employee]})
	people = {p.name: p.employee_name for p in labourers.pickable_people()}
	for t in teams:
		for m in t["members"]:
			people.setdefault(m.employee, m.employee_name or m.employee)
	pickers = sorted(({"name": k, "employee_name": v or k} for k, v in people.items()), key=lambda p: p["employee_name"].lower())
	company = frappe.db.get_value("Production Unit", blocks[0]["name"], "company") if blocks else None
	try:
		default = H.default_store(farm or (blocks[0]["farm"] if blocks else None))
	except frappe.ValidationError:
		frappe.local.message_log = []
		default = ""
	return {"farms": farms, "blocks": blocks, "teams": teams, "pickers": pickers, "stores": H.stores(company),
		"default_store": default, "scanning": post_harvest.installed()}


@frappe.whitelist(methods=["POST"])
@run
def record_harvest(data):
	"""Record a harvest. data: unit, cycle, harvest_date, and containers (or qty) in total with an optional harvestor
	and team, or rows [{harvestor, containers | qty}]; warehouse optional. Returns the batch with what it posted."""
	data = as_dict(data) or {}
	frappe.has_permission(BATCH, "create", throw=True)
	unit = data.get("unit")
	if not unit:
		frappe.throw(_("Pick a block"), frappe.ValidationError)
	from upande_production.production.logic.settings import crop_allowed

	crop = unit_groups.record_group(data.get("cycle") or None, unit)  # the cycle's crop group, else the block's
	if crop and not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)
	batch = H.record_entry(unit, cycle=data.get("cycle") or None, harvest_date=data.get("harvest_date") or None,
		containers_count=data.get("containers"), qty=data.get("qty"), rows=data.get("rows") or None,
		team=data.get("team") or None, harvestor=data.get("harvestor") or None, warehouse=data.get("warehouse") or None)
	return {"batch": batch.name, "stock_entry": batch.stock_entry, "production_harvest": batch.production_harvest,
		"unit": batch.unit, "cycle": batch.cycle, "harvest_date": str(batch.harvest_date), "container": batch.container,
		"containers": batch.crate_count, "content_per_container": batch.avg_kg_per_crate, "weighed_qty": batch.weighed_qty,
		"estimated_qty": batch.estimated_kg, "uom": batch.uom, "warehouse": batch.warehouse,
		"work": frappe.get_all("Casual Labour Work", filters={"harvest_batch": batch.name}, pluck="name")}


@frappe.whitelist(methods=["POST"])
@run
def list_harvests(crop, farm=None, block=None, from_date=None, to_date=None, limit=200):
	"""Harvest Batches of the section (entered and scanned), newest first, narrowed by farm / block and dates
	(default the last 30 days): {rows[{name, harvest_date, unit, farm, cycle, crop_label, entry_mode, container,
	containers, qty, uom, team, team_number, stock_entry, production_harvest, status, docstatus}], totals[{uom, qty}]}."""
	frappe.has_permission(BATCH, "read", throw=True)
	to = getdate(to_date or today())
	frm = getdate(from_date or add_days(to, -LIST_DAYS))
	filters = {"crop": crop, "harvest_date": ("between", [frm, to]), "docstatus": ("<", 2)}
	if farm:
		filters["farm"] = farm
	if block:
		filters["unit"] = block
	rows = frappe.get_all(BATCH, filters=filters, fields=["name", "harvest_date", "unit", "farm", "cycle", "field_crop",
		"sub_crop", "entry_mode", "container", "crate_count", "estimated_kg", "uom", "team", "team_number", "stock_entry",
		"production_harvest", "status", "docstatus"], order_by="harvest_date desc, creation desc",
		limit_page_length=min(max(cint(limit), 1), 1000))
	field_crops.annotate_cycles(rows)
	out, totals = [], {}
	for r in rows:
		out.append({"name": r.name, "harvest_date": str(r.harvest_date), "unit": r.unit, "farm": r.farm, "cycle": r.cycle,
			"crop_label": r.get("crop_label"), "entry_mode": r.entry_mode or "Entry", "container": r.container,
			"containers": r.crate_count or 0, "qty": r.estimated_kg or 0, "uom": r.uom, "team": r.team,
			"team_number": r.team_number, "stock_entry": r.stock_entry, "production_harvest": r.production_harvest,
			"status": r.status, "docstatus": r.docstatus})
		if r.docstatus == 1:
			totals[r.uom or ""] = totals.get(r.uom or "", 0) + (r.estimated_kg or 0)
	return {"rows": out, "totals": [{"uom": u or None, "qty": q} for u, q in sorted(totals.items())],
		"from_date": str(frm), "to_date": str(to), "scanning": post_harvest.installed()}
