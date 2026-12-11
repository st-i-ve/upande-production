# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt
#
# Mobile API for the roses field app (greenhouses, crop cycles, plan forms and their approval,
# uproot/replant, rejects, harvest reports, telemetry). Ported from upande_agriculture.mobile.api
# (develop a9594e9); the old paths resolve here through override_whitelisted_methods in hooks.py,
# so the installed app keeps working unchanged.
# Not here, by design:
# - projection / revised-forecast endpoints (and the forecast lock): upande_crop_material_planning,
#   which owns Production Forecast (getWeekForecast is production's: mobile/week_forecast.py);
# - seedling-request / propagation endpoints: upande_propagation;
# - bucket scanning (createHarvestStockEntry, createGradingStockEntry, fetchBucketContents,
#   getBucketStatus, amendHarvestEntry: Bucket QR Code, Bucket Reuse Anomaly, Scan Location
#   Mapping), sea freight orders and the greenhouse 5S / DMS audits: the post-harvest app. Their
#   old paths forward to it, or to upande_agriculture while that still runs (Kaitet), else answer
#   a clear error (mobile/post_harvest_paths.py, docs/post-harvest-handover.md).
# Harvest is data entry (mobile/harvest.py record_harvest_entry). The roses rules kept here (item
# groups, stem caps, head size) come from data on the site: upande_quality's Production Settings.

import json

import frappe
from frappe import _

from upande_production.crop_production.doctype.production_plan_form.production_plan_form import (
	can_edit_plan,
	can_enter_actuals,
	ensure_plan_editable,
)


#: upande_quality's single doctype. Production's own settings are "Upande Production Settings".
QUALITY_SETTINGS = "Production Settings"


def quality_settings_has(fieldname):
	"""Whether upande_quality's Production Settings is on this site and carries `fieldname`.
	Head size rules, bucket caps and the harvest item groups live there; without upande_quality
	every rule that reads them is a no-op."""
	return bool(frappe.db.exists("DocType", QUALITY_SETTINGS)) and frappe.get_meta(QUALITY_SETTINGS).has_field(fieldname)


def _harvest_item_group_configs(fields):
	"""Rows of upande_quality's Harvest Item Group Config; none without upande_quality."""
	if not frappe.db.exists("DocType", "Harvest Item Group Config"):
		return []
	return frappe.get_all(
		"Harvest Item Group Config",
		filters={"parent": QUALITY_SETTINGS, "parenttype": QUALITY_SETTINGS},
		fields=fields,
	)


def resolve_item_group_stem_limit(item_code):
	"""Resolves the configured max-stems-per-bucket cap for an item, from
	Production Settings' Harvest Item Group Config child table.

	The config is keyed by item group, but it is usually set on a PARENT
	group (e.g. "Standard Roses", "Spray Roses"), while real items live in a
	leaf group (e.g. "Standard Roses - Intermediate", "Spray Roses - The
	Classics" -- items are never assigned directly to the parent group
	itself). So this walks the item's whole ancestor chain and uses the
	NEAREST configured ancestor -- shared by both createHarvestStockEntry
	(Standard Roses) and createGradingStockEntry (Spray Roses) so a cap set
	once applies consistently to both harvest paths.

	Returns (max_limit, matched_group) -- max_limit is 0 if unconfigured
	(0 / unset means no cap).
	"""
	item_group = frappe.db.get_value("Item", item_code, "item_group") if item_code else None
	max_limit = 0
	matched_group = item_group
	if not item_group:
		return max_limit, matched_group

	configs = _harvest_item_group_configs(["item_group", "max_stems_per_bucket"])
	config_map = {c["item_group"]: c["max_stems_per_bucket"] for c in configs}
	if not config_map:
		return max_limit, matched_group

	# Ancestors of the item's group (self + parents), nearest first.
	bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
	if bounds:
		ancestors = frappe.get_all(
			"Item Group",
			filters={"lft": ["<=", bounds.lft], "rgt": [">=", bounds.rgt]},
			fields=["name"],
			order_by="lft desc",  # deepest (most specific) first
		)
		for a in ancestors:
			if a["name"] in config_map:
				max_limit = config_map[a["name"]] or 0
				matched_group = a["name"]
				break
	return max_limit, matched_group


def item_group_is_under(item_code, root_group):
	"""True if item_code's own item group IS root_group, or any descendant
	of it in the Item Group tree.

	Real items are never assigned directly to a parent group like "Spray
	Roses" -- they live in leaf groups underneath it (e.g. "Spray Roses -
	Bombastics"), so a flat `item_group == "Spray Roses"` check NEVER
	matches a real spray item. That exact flat check is what let 295 real
	Spray Roses harvests through the Standards form on 2026-09-09 alone
	(the "Block Spray Roses" guard in createHarvestStockEntry had never
	actually fired). Uses the Item Group nested-set (lft/rgt), same
	technique resolve_item_group_stem_limit already uses for the stem cap.
	"""
	if not item_code:
		return False
	item_group = frappe.db.get_value("Item", item_code, "item_group")
	if not item_group:
		return False
	if item_group == root_group:
		return True
	root_bounds = frappe.db.get_value("Item Group", root_group, ["lft", "rgt"], as_dict=True)
	item_bounds = frappe.db.get_value("Item Group", item_group, ["lft", "rgt"], as_dict=True)
	if not root_bounds or not item_bounds:
		return False
	return root_bounds.lft <= item_bounds.lft and item_bounds.rgt <= root_bounds.rgt


def head_size_mandatory():
	"""Production Settings > Production > Enable Head Size Mandatory: every variety."""
	if not quality_settings_has("enable_head_size_mandatory"):
		return False
	return bool(frappe.db.get_single_value(QUALITY_SETTINGS, "enable_head_size_mandatory"))


def default_head_size():
	"""Production Settings > Production > Default Head Size: every variety without its own."""
	if not quality_settings_has("default_head_size"):
		return ""
	return frappe.db.get_single_value(QUALITY_SETTINGS, "default_head_size") or ""


def head_size_mandatory_rules():
	"""(every variety, rows, default head size) from Production Settings: Enable Head Size
	Mandatory, the Head Size Mandatory For rows as (greenhouse, variety, item group lft/rgt,
	head size), and Default Head Size.

	A row covers a harvest when its greenhouse is that greenhouse or blank (every
	greenhouse), and its variety is the harvested one -- or, with no variety, the harvested
	variety's item group is the row's item group or sits under it."""
	if not quality_settings_has("head_size_mandatory_for") or not frappe.db.exists("DocType", "Head Size Mandatory Item"):
		return head_size_mandatory(), [], default_head_size()
	has_head_size = frappe.get_meta("Head Size Mandatory Item").has_field("head_size")
	rows = frappe.get_all(
		"Head Size Mandatory Item",
		filters={"parent": QUALITY_SETTINGS, "parenttype": QUALITY_SETTINGS},
		fields=["greenhouse", "item_group", "variety"] + (["head_size"] if has_head_size else []),
		order_by="idx asc",
	)
	groups = {r.item_group for r in rows if r.item_group and not r.variety}
	bounds = (
		{
			g.name: (g.lft, g.rgt)
			for g in frappe.get_all(
				"Item Group", filters={"name": ["in", list(groups)]}, fields=["name", "lft", "rgt"]
			)
		}
		if groups
		else {}
	)
	return (
		head_size_mandatory(),
		[
			(
				r.greenhouse or "",
				r.variety or "",
				None if r.variety else bounds.get(r.item_group),
				r.get("head_size") or "",
			)
			for r in rows
			if r.variety or bounds.get(r.item_group)
		],
		default_head_size(),
	)


def head_size_rule(item_code, greenhouse=None, rules=None):
	"""(mandatory, default head size) for a harvest of item_code in greenhouse (see
	head_size_mandatory_rules). The default is the closest matching row's head size -- the
	variety before its item group, this greenhouse before every greenhouse, the narrowest
	item group first -- else Default Head Size."""
	every, rows, fallback = rules or head_size_mandatory_rules()
	rows = [r for r in rows if not r[0] or r[0] == (greenhouse or "")]
	matches = []
	if rows and item_code:
		matches = [(0, 0 if r[0] else 1, 0, r[3]) for r in rows if r[1] == item_code]
		if any(r[2] for r in rows):
			group = frappe.db.get_value("Item", item_code, "item_group")
			at = frappe.db.get_value("Item Group", group, ["lft", "rgt"], as_dict=True) if group else None
			if at:
				matches += [
					(1, 0 if r[0] else 1, -r[2][0], r[3])
					for r in rows
					if r[2] and r[2][0] <= at.lft and at.rgt <= r[2][1]
				]
	matches.sort(key=lambda m: m[:3])
	default = next((m[3] for m in matches if m[3]), "") or fallback
	return bool(every or matches), default


def variety_needs_head_size(item_code, greenhouse=None, rules=None):
	"""True when a harvest of item_code in greenhouse must carry a head size."""
	return head_size_rule(item_code, greenhouse, rules)[0]


@frappe.whitelist()
def getGreenhouseData():
	try:
		data = frappe.request.get_json()
		greenhouse_name = data.get("greenhouse_name")
		if not greenhouse_name:
			frappe.throw("Greenhouse name is required.")

		# Varieties come from the Greenhouse doctype's live ledger
		# (varieties_grown) — exactly what is standing in the house today.
		# This is the sole source: a greenhouse whose ledger is empty shows no
		# varieties (the notice below tells the user to build it), rather than
		# falling back to Crop Cycles.
		varieties = []
		seen = []
		vg_rows = frappe.get_all(
			"Greenhouse Variety",
			filters={"parent": greenhouse_name, "parenttype": "Greenhouse", "parentfield": "varieties_grown"},
			fields=["variety", "area_m2"],
			order_by="area_m2 desc",
		)
		head_size_rules = head_size_mandatory_rules()
		for r in vg_rows:
			v = r.get("variety")
			if v and v not in seen:
				seen.append(v)
				item_group = frappe.db.get_value("Item", v, "item_group")
				needs_head_size, head_size_default = head_size_rule(v, greenhouse_name, head_size_rules)
				# A real ancestor-aware check, not a string match against
				# item_group -- callers that need "Standard Roses only"
				# (the harvest form) can't safely filter on item_group
				# itself, since real items always live in a leaf group like
				# "Spray Roses - Bombastics", never the bare parent name.
				varieties.append(
					{
						"variety": v,
						"area": r.get("area_m2"),
						"item_group": item_group,
						"is_spray_rose": item_group_is_under(v, "Spray Roses"),
						"head_size_mandatory": needs_head_size,
						"default_head_size": head_size_default,
					}
				)

		# Fetch employees (harvesters) linked to this greenhouse via the
		# custom_greenhouses child table. A harvester can belong to several
		# greenhouses, so match any Employee Greenhouse row for this greenhouse.
		greenhouse_links = frappe.get_all(
			"Employee Greenhouse",
			filters={"greenhouse": greenhouse_name, "parenttype": "Employee"},
			fields=["parent"],
		)
		employee_ids = []
		for row in greenhouse_links:
			pid = row.get("parent")
			if pid and pid not in employee_ids:
				employee_ids.append(pid)
		employees = []
		if employee_ids:
			employees = frappe.get_all(
				"Employee",
				filters={"name": ["in", employee_ids]},
				# `name` (the actual Employee id, e.g. "500505" here -- naming
				# is by employee number, not employee_name) is required: the
				# app was submitting employee_name as if it were the id into
				# custom_harvester/graded_by, both Link(Employee) fields, so
				# every harvest/grading entry naming a harvester failed Link
				# validation ("Could not find Employee: <full name>").
				fields=["name", "employee_name"],
			)

		# Cut stages come from the Cut Stage master (named by the cutstage value).
		cut_stage_rows = frappe.get_all("Cut Stage", fields=["cutstage"], order_by="cutstage asc")
		cut_stages = []
		for cs in cut_stage_rows:
			v = cs.get("cutstage")
			if v and v not in cut_stages:
				cut_stages.append(v)

		head_sizes = []
		if frappe.db.table_exists("Head Size"):
			head_sizes = frappe.get_all("Head Size", pluck="name", order_by="name asc")

		notice = None
		if not varieties:
			notice = "Nothing is standing in this greenhouse yet. Create a crop cycle to load its varieties."

		frappe.response["data"] = {
			"varieties": varieties,
			"employees": employees,
			"cut_stages": cut_stages,
			"head_sizes": head_sizes,
			# Older app builds read only this flag: on when any variety here needs a head size.
			"head_size_mandatory": head_size_mandatory() or any(v["head_size_mandatory"] for v in varieties),
			"default_head_size": head_size_rules[2],
			"notice": notice,
		}
	except Exception as e:
		frappe.log_error(message=e, title="Get greenhouse data error")
		frappe.throw(_("Error fetching greenhouse data: ") + str(e))


@frappe.whitelist()
def productionCreateCropCycle():
	data = frappe.request.get_json() or {}
	greenhouse = (data.get("greenhouse") or "").strip()
	farm = (data.get("farm") or "").strip()
	company = (data.get("company") or "").strip()
	plants_per_sqm = data.get("plants_per_sqm")
	gross_area = data.get("gross_area")
	bed_config = data.get("bed_config") or []

	if not greenhouse:
		frappe.response["data"] = {"error": "greenhouse is required."}
	elif not bed_config:
		frappe.response["data"] = {"error": "At least one bed range is required."}
	else:
		try:
			# New model: ONE Crop Cycle per variety. The app's bed_config rows
			# (each with its own variety) are grouped by variety and become one
			# cycle each; the Greenhouse ledger is built automatically by the
			# Crop Cycle controller on save.
			groups = {}
			order = []
			for bc in bed_config:
				variety = (bc.get("variety") or "").strip()
				from_bed = int(bc.get("from_bed") or 0)
				to_bed = int(bc.get("to_bed") or 0)
				if not variety or from_bed <= 0 or to_bed < from_bed:
					continue
				if variety not in groups:
					groups[variety] = {"ranges": [], "bed_length": 0.0, "bed_width": 0.0, "planting_date": ""}
					order.append(variety)
				g = groups[variety]
				g["ranges"].append([from_bed, to_bed])
				if bc.get("bed_length"):
					g["bed_length"] = float(bc.get("bed_length"))
				if bc.get("bed_width"):
					g["bed_width"] = float(bc.get("bed_width"))
				pd = (bc.get("planting_date") or "").strip()
				if pd and not g["planting_date"]:
					g["planting_date"] = pd

			if not groups:
				frappe.response["data"] = {
					"error": "At least one valid bed range (variety + bed numbers) is required."
				}
			else:
				# Bed records must exist before a cycle can claim them; create
				# any that are missing, carrying the typed dimensions.
				existing = {}
				for b in frappe.get_all("Bed", filters={"greenhouse": greenhouse}, fields=["bed"]):
					try:
						existing[int(b.get("bed"))] = 1
					except Exception:
						pass
				created_beds = 0
				for variety in order:
					g = groups[variety]
					length = g["bed_length"] or 30.0
					width = g["bed_width"] or 1.0
					for rng in g["ranges"]:
						n = rng[0]
						while n <= rng[1]:
							if n not in existing:
								bed = frappe.new_doc("Bed")
								bed.greenhouse = greenhouse
								bed.unit_type = "Bed"
								bed.bed = n
								bed.bed_length = length
								bed.bed_width = width
								bed.variety = variety
								# both spellings: upande_core says bed_area,
								# upande_scp says bed__area; the extra one is
								# ignored on whichever site lacks it.
								bed.bed_area = length * width
								bed.bed__area = length * width
								bed.insert(ignore_permissions=True)
								existing[n] = 1
								created_beds = created_beds + 1
							n = n + 1

				from upande_production.crop_production.doctype.crop_cycle.crop_cycle import (
					prepare_bed_range,
				)

				names = []
				replaced = []
				for variety in order:
					g = groups[variety]
					parts = []
					for rng in sorted(g["ranges"]):
						if rng[0] == rng[1]:
							parts.append(str(rng[0]))
						else:
							parts.append(str(rng[0]) + "-" + str(rng[1]))
					# Planting over beds another cycle still holds replaces it
					# there: same as the desk's preflight, the old cycle gets an
					# uproot logged on those beds (and ends if nothing's left).
					prep = prepare_bed_range(
						greenhouse,
						", ".join(parts),
						variety,
						planting_date=g["planting_date"] or None,
						bed_length=g["bed_length"] or None,
						bed_width=g["bed_width"] or None,
					)
					for u in prep.get("uprooted") or []:
						replaced.append(u["cycle"] + " (" + (u["variety"] or "") + ") beds " + u["beds"])
					doc = frappe.new_doc("Crop Cycle")
					doc.greenhouse = greenhouse
					if farm and frappe.db.exists("Farm", farm):
						doc.farm = farm
					if company:
						doc.company = company
					doc.variety = variety
					protocol = frappe.db.get_value("Crop Protocol", {"variety_item": variety}, "name")
					if protocol:
						doc.crop_protocol = protocol
					doc.planting_date = g["planting_date"] or frappe.utils.nowdate()
					doc.bed_range = ", ".join(parts)
					doc.status = "Active"
					dens = plants_per_sqm
					if not dens and protocol:
						dens = frappe.db.get_value("Crop Protocol", protocol, "plants_per_sqm")
					if dens:
						doc.plants_per_sqm = float(dens)
					doc.insert(ignore_permissions=True)
					names.append(doc.name)

				if gross_area and frappe.db.exists("Greenhouse", greenhouse):
					frappe.db.set_value("Greenhouse", greenhouse, "gross_area", float(gross_area))

				frappe.db.commit()
				frappe.response["data"] = {
					"status": "success",
					"name": names[0],
					"names": names,
					"message": str(len(names))
					+ " crop cycle(s) created: "
					+ ", ".join(names)
					+ (". Replaced " + "; ".join(replaced) if replaced else ""),
					"replaced": replaced,
					"beds": created_beds,
					"varieties": len(names),
				}
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error("productionCreateCropCycle error: " + str(e))
			frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionGetGreenhouseSpec():
	data = frappe.request.get_json() or {}
	greenhouse = (data.get("greenhouse") or "").strip()
	try:
		if not greenhouse:
			frappe.response["data"] = {"error": "greenhouse is required."}
		else:
			wh = frappe.db.get_value("Warehouse", greenhouse, ["warehouse_name", "custom_farm"], as_dict=True)
			farm = ""
			label = greenhouse
			if wh:
				label = wh.get("warehouse_name") or greenhouse
				farm = wh.get("custom_farm") or ""
			spec = {
				"name": greenhouse,
				"label": label,
				"farm": farm,
				"has_cycle": 0,
				"total_beds": 0,
				"total_planted_area": 0.0,
				"number_of_plants": 0,
				"variety_count": 0,
				"varieties": [],
				"bed_summary": [],
				"bays": [],
				"growers": [],
			}
			# The Greenhouse doctype's ledger is the source of truth now: its
			# rollups and varieties_grown reflect exactly what is standing.
			gh = frappe.db.get_value(
				"Greenhouse",
				greenhouse,
				["number_of_beds", "area_planted", "number_of_plants", "varieties", "farm"],
				as_dict=True,
			)
			if gh:
				spec["total_beds"] = gh.get("number_of_beds") or 0
				spec["total_planted_area"] = gh.get("area_planted") or 0.0
				spec["number_of_plants"] = gh.get("number_of_plants") or 0
				spec["variety_count"] = gh.get("varieties") or 0
				if not spec["farm"]:
					spec["farm"] = gh.get("farm") or ""
				spec["varieties"] = frappe.get_all(
					"Greenhouse Variety",
					filters={"parent": greenhouse, "parenttype": "Greenhouse"},
					fields=["variety", "beds", "area_m2", "plants"],
					order_by="beds desc",
				)
				# Per-status breakdown of the bed ledger: what's standing,
				# what's out of the ground, what's empty.
				summary = {}
				for b in frappe.get_all(
					"Greenhouse Bed",
					filters={"parent": greenhouse, "parenttype": "Greenhouse"},
					fields=["status", "plant_count", "area_m2"],
					limit=0,
				):
					st = b.get("status") or "Empty"
					row = summary.setdefault(st, {"status": st, "beds": 0, "plants": 0, "area_m2": 0.0})
					row["beds"] = row["beds"] + 1
					row["plants"] = row["plants"] + int(b.get("plant_count") or 0)
					row["area_m2"] = row["area_m2"] + float(b.get("area_m2") or 0)
				spec["bed_summary"] = sorted(summary.values(), key=lambda r: r["beds"], reverse=True)
			active_cycles = frappe.get_all(
				"Crop Cycle", filters={"greenhouse": greenhouse, "status": ["!=", "Ended"]}, pluck="name"
			)
			if active_cycles or (gh and (gh.get("varieties") or 0) > 0):
				spec["has_cycle"] = 1
			growers = []
			try:
				glinks = frappe.get_all(
					"Employee Greenhouse", filters={"greenhouse": greenhouse}, fields=["parent"]
				)
				for gl in glinks:
					emp = gl.get("parent")
					ed = frappe.db.get_value("Employee", emp, ["employee_name", "designation"], as_dict=True)
					nm = emp
					dg = ""
					if ed:
						nm = ed.get("employee_name") or emp
						dg = ed.get("designation") or ""
					growers.append({"employee": emp, "employee_name": nm, "designation": dg})
			except Exception:
				growers = []
			spec["growers"] = growers
			frappe.response["data"] = spec
	except Exception as e:
		frappe.log_error("productionGetGreenhouseSpec error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionGetPlanForm():
	data = frappe.request.get_json() or {}
	name = (data.get("name") or "").strip()
	try:
		if not name:
			frappe.response["data"] = {"error": "name is required."}
		else:
			doc = frappe.get_doc("Production Plan Form", name)
			empnames = {}
			tasks = []
			for t in doc.tasks or []:
				emp = t.assigned_to or ""
				if emp and emp not in empnames:
					empnames[emp] = frappe.db.get_value("Employee", emp, "employee_name") or emp
				tasks.append(
					{
						"name": t.name,
						"task_name": t.task_name or "",
						"assigned_task": t.assigned_task or "",
						"day": t.day or "",
						"purpose": t.purpose or "",
						"actual": t.actual or 0,
						"achievement": t.achievement or 0,
						"supervisors_remarks": t.supervisors_remarks or "",
						"operation": t.operation or "",
						"greenhouse": t.greenhouse or "",
						"variety": t.variety or "",
						"target": t.target or 0,
						"beds": t.beds or "",
						"due_date": str(t.due_date or ""),
						"assigned_to": emp,
						"assigned_to_name": empnames.get(emp, ""),
						"status": t.status or "Open",
						"harvested": t.harvested or 0,
						"completion_note": t.completion_note or "",
					}
				)
			varieties = []
			for v in doc.varieties or []:
				varieties.append(
					{
						"name": v.name,
						"variety": v.variety or "",
						"planned_stems": v.planned_stems or 0,
						"forecast_stems": v.forecast_stems or 0,
						"budget_stems": v.budget_stems or 0,
						"notes": v.notes or "",
					}
				)
			farm = doc.farm or (
				frappe.db.get_value("Warehouse", doc.greenhouse, "custom_farm") or ""
				if doc.greenhouse
				else ""
			)
			supervisor_name = (
				frappe.db.get_value("Employee", doc.supervisor, "employee_name") or doc.supervisor
				if doc.supervisor
				else ""
			)
			frappe.response["data"] = {
				"name": doc.name,
				"docstatus": doc.docstatus or 0,
				"company": doc.company or "",
				"supervisor": doc.supervisor or "",
				"supervisor_name": supervisor_name or "",
				"greenhouse": doc.greenhouse or "",
				"farm": farm,
				"plan_year": doc.plan_year or 0,
				"plan_week": doc.plan_week or 0,
				"plan_period": doc.plan_period or "",
				"tasks": tasks,
				"varieties": varieties,
				**plan_approval_info(doc),
			}
	except Exception as e:
		frappe.log_error("productionGetPlanForm error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


def plan_approval_info(doc):
	"""Workflow state, the actions this user can take now, and the manager's review."""
	from frappe.model.workflow import get_transitions

	state = doc.get("workflow_state") or ""
	actions = []
	if state:
		try:
			for t in get_transitions(doc):
				if t.get("action") not in actions:
					actions.append(t.get("action"))
		except Exception:
			actions = []

	def user_name(user):
		return (frappe.db.get_value("User", user, "full_name") or user) if user else ""

	return {
		"workflow_state": state,
		"actions": actions,
		"can_edit_plan": doc.docstatus == 0 and can_edit_plan(doc),
		"can_enter_actuals": doc.docstatus == 0 and can_enter_actuals(doc),
		"approved_by": user_name(doc.get("approved_by")),
		"approved_on": str(doc.get("approved_on") or ""),
		"verified_by": user_name(doc.get("verified_by")),
		"verified_on": str(doc.get("verified_on") or ""),
		"quality_rating": doc.get("quality_rating") or 0,
		"manager_comments": doc.get("manager_comments") or "",
	}


@frappe.whitelist(methods=["POST"])
def productionPlanAction():
	"""Moves a plan through its approval workflow: Submit for Approval,
	Approve, Reject, Submit for Verification or Verify. A rejection needs a
	comment; the manager can rate the quality of the work (0-5 stars)."""
	from frappe.model.workflow import apply_workflow

	data = frappe.request.get_json() or {}
	name = (data.get("name") or "").strip()
	action = (data.get("action") or "").strip()
	comment = (data.get("comment") or "").strip()
	rating = data.get("rating")
	try:
		# The old path upande_agriculture.mobile.api.productionPlanAction lands here while coexisting when the old
		# app has no such function (live 54bdaad): the plan is still the old app's, so no write.
		from upande_production.production.logic.coexistence import refuse_while_coexisting

		refuse_while_coexisting("Production Plan Form")
		if not name or not action:
			frappe.throw(_("name and action are required."))
		if action == "Reject" and not comment:
			frappe.throw(_("Add a comment on why this plan is rejected."))
		updates = {}
		if comment:
			updates["manager_comments"] = comment
		if rating not in (None, ""):
			stars = max(0, min(5, int(rating)))
			updates["quality_rating"] = stars / 5.0
		if updates:
			frappe.db.set_value("Production Plan Form", name, updates, update_modified=False)
		doc = apply_workflow(frappe.get_doc("Production Plan Form", name), action)
		frappe.db.commit()
		doc = frappe.get_doc("Production Plan Form", name)
		frappe.response["data"] = {
			"status": "success",
			"name": name,
			"message": _("Plan {0} is now {1}.").format(name, doc.workflow_state),
			**plan_approval_info(doc),
		}
	except Exception as e:
		frappe.db.rollback()
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionHarvestReport():
	data = frappe.request.get_json() or {}
	date = (data.get("date") or "").strip()
	# A range (from_date..to_date, inclusive) or the single `date`.
	from_date = (data.get("from_date") or date).strip()
	to_date = (data.get("to_date") or from_date).strip()
	if from_date and to_date and to_date < from_date:
		from_date, to_date = to_date, from_date
	farm_filter = (data.get("farm") or "").strip()
	if not from_date:
		frappe.response["data"] = {"error": "date is required."}
	else:
		try:
			# Aggregate a given stock entry type (Harvesting / Receiving) for the
			# date into group -> variety -> stem_length totals, once each for
			# farm and greenhouse grouping. Both flows carry the same
			# harvest-detail fields (farm, custom_greenhouse, custom_stem_length),
			# so one helper serves both sections of the report.
			def build_groups(agg, group_key):
				out = []
				for group in sorted(agg.keys()):
					varieties_out = []
					group_stems = 0
					for variety in sorted(agg[group].keys()):
						sl_map = agg[group][variety]["stem_lengths"]
						hs_map = agg[group][variety]["head_sizes"]
						sl_out = []
						variety_stems = 0
						for sl in sorted(sl_map.keys()):
							sl_out.append({"stem_length": sl, "stems": sl_map[sl]})
							variety_stems = variety_stems + sl_map[sl]
						hs_out = [{"head_size": hs, "stems": hs_map[hs]} for hs in sorted(hs_map.keys())]
						varieties_out.append(
							{
								"variety": variety,
								"stems": variety_stems,
								"stem_lengths": sl_out,
								"head_sizes": hs_out,
							}
						)
						group_stems = group_stems + variety_stems
					out.append({group_key: group, "stems": group_stems, "varieties": varieties_out})
				return out

			def aggregate(entry_type, by_head_size=False):
				se_filters = {
					"stock_entry_type": entry_type,
					"docstatus": 1,
					"posting_date": ["between", [from_date, to_date]],
				}
				if farm_filter:
					se_filters["farm"] = farm_filter
				entries = frappe.get_all(
					"Stock Entry",
					filters=se_filters,
					fields=["name", "farm", "custom_greenhouse", "custom_stem_length", "custom_head_size"],
				)
				meta = {}
				for e in entries:
					meta[e.get("name")] = {
						# "farm" is the real accounting-dimension field the
						# harvest/grading/receiving flows actually set.
						# custom_farm is a legacy mirror that nothing in the
						# current mobile API populates -- filtering or
						# grouping on it silently finds nothing.
						"farm": e.get("farm") or "Unspecified",
						"greenhouse": e.get("custom_greenhouse") or "Unspecified",
						"stem_length": e.get("custom_stem_length") or "Unspecified",
						"head_size": e.get("custom_head_size") or "Unspecified",
					}
				rows = []
				if meta:
					rows = frappe.get_all(
						"Stock Entry Detail",
						filters={"parent": ["in", list(meta.keys())]},
						fields=["parent", "item_code", "qty", "custom_stem_length"],
					)
				agg_farm = {}
				agg_greenhouse = {}
				total = 0
				for r in rows:
					info = meta.get(r.get("parent")) or {}
					farm = info.get("farm") or "Unspecified"
					greenhouse = info.get("greenhouse") or "Unspecified"
					variety = r.get("item_code") or "Unspecified"
					# Prefer the child row's own length: Receiving entries
					# covering several lengths in one bucket-cycle carry the
					# real per-item length there (see createReceivingStockEntry),
					# with only the FIRST length on the parent as a legacy
					# summary. Harvesting entries never set it at child level,
					# so they fall back to the parent's.
					sl = r.get("custom_stem_length") or info.get("stem_length") or "Unspecified"
					qty = int(r.get("qty") or 0)
					total = total + qty
					# Head size is captured on the Harvesting entry only; Receiving
					# entries don't carry it, so their breakdown is left empty.
					hs = info.get("head_size") or "Unspecified"
					for agg, group in ((agg_farm, farm), (agg_greenhouse, greenhouse)):
						vbucket = agg.setdefault(group, {}).setdefault(
							variety, {"stem_lengths": {}, "head_sizes": {}}
						)
						vbucket["stem_lengths"][sl] = vbucket["stem_lengths"].get(sl, 0) + qty
						if by_head_size:
							vbucket["head_sizes"][hs] = vbucket["head_sizes"].get(hs, 0) + qty
				return {
					"total": total,
					"farms": build_groups(agg_farm, "farm"),
					"greenhouses": build_groups(agg_greenhouse, "greenhouse"),
				}

			harvested = aggregate("Harvesting", by_head_size=True)
			received = aggregate("Receiving")
			frappe.response["data"] = {
				"date": from_date,
				"from_date": from_date,
				"to_date": to_date,
				"total_stems": harvested["total"],
				"farms": harvested["farms"],
				"greenhouses": harvested["greenhouses"],
				"received_total_stems": received["total"],
				"received_farms": received["farms"],
				"received_greenhouses": received["greenhouses"],
			}
		except Exception as e:
			frappe.log_error("productionHarvestReport error: " + str(e))
			frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionGreenhouseVarietyBreakdown():
	# Per-variety harvested/received for one greenhouse on one date, plus
	# bucket-level "missing" detail (harvested but not yet received) for the
	# mobile dashboard's expand-to-drill-down + hold-to-find-missing-buckets
	# feature. Mirrors the variety/bucket logic already used for the
	# dashboard's unreceived-buckets rollup, scoped down to a single
	# greenhouse instead of aggregated across the whole farm.
	data = frappe.request.get_json() or {}
	greenhouse = (data.get("greenhouse") or "").strip()
	date = (data.get("date") or "").strip() or frappe.utils.today()
	if not greenhouse:
		frappe.response["data"] = {"error": "greenhouse is required."}
		return
	try:
		entries = frappe.get_all(
			"Stock Entry",
			filters={
				"custom_greenhouse": greenhouse,
				"posting_date": date,
				"docstatus": 1,
				"stock_entry_type": ["in", ["Harvesting", "Receiving"]],
			},
			# the bucket id is the post-harvest app's field: without it the varieties come with no bucket detail
			fields=["name", "stock_entry_type", "creation"]
			+ (["custom_bucket_id"] if frappe.db.has_column("Stock Entry", "custom_bucket_id") else []),
		)

		if not entries:
			frappe.response["data"] = {"date": date, "greenhouse": greenhouse, "varieties": []}
			return

		meta = {e.name: e for e in entries}
		rows = frappe.get_all(
			"Stock Entry Detail",
			filters={"parent": ["in", list(meta.keys())]},
			fields=["parent", "item_code", "qty"],
		)

		variety_totals = {}
		bucket_totals = {}
		for r in rows:
			info = meta.get(r.parent)
			if not info:
				continue
			variety = r.item_code or "Unspecified"
			qty = int(r.qty or 0)
			is_harvest = info.stock_entry_type == "Harvesting"

			v = variety_totals.setdefault(variety, {"variety": variety, "harvested": 0, "received": 0})
			v["harvested" if is_harvest else "received"] += qty

			bucket = (info.get("custom_bucket_id") or "").strip().upper()
			if bucket:
				bkey = (variety, bucket)
				b = bucket_totals.setdefault(
					bkey,
					{
						"variety": variety,
						"bucket_id": bucket,
						"harvested_qty": 0,
						"received_qty": 0,
						"last_harvest_creation": None,
					},
				)
				if is_harvest:
					b["harvested_qty"] += qty
					if not b["last_harvest_creation"] or info.creation > b["last_harvest_creation"]:
						b["last_harvest_creation"] = info.creation
				else:
					b["received_qty"] += qty

		now = frappe.utils.now_datetime()
		missing_by_variety = {}
		for (variety, bucket), b in bucket_totals.items():
			variance = b["harvested_qty"] - b["received_qty"]
			if variance <= 0:
				continue
			aging_minutes = 0
			if b["last_harvest_creation"]:
				aging_minutes = int(
					(now - frappe.utils.get_datetime(b["last_harvest_creation"])).total_seconds() / 60
				)
			missing_by_variety.setdefault(variety, []).append(
				{
					"bucket_id": bucket,
					"harvested_qty": b["harvested_qty"],
					"received_qty": b["received_qty"],
					"variance": variance,
					"aging_minutes": aging_minutes,
				}
			)

		varieties_out = []
		for v in sorted(variety_totals.values(), key=lambda x: x["harvested"], reverse=True):
			missing = sorted(
				missing_by_variety.get(v["variety"], []), key=lambda b: b["aging_minutes"], reverse=True
			)
			varieties_out.append(
				{
					"variety": v["variety"],
					"harvested": v["harvested"],
					"received": v["received"],
					"variance": v["harvested"] - v["received"],
					"missing_buckets": missing,
				}
			)

		frappe.response["data"] = {"date": date, "greenhouse": greenhouse, "varieties": varieties_out}
	except Exception as e:
		frappe.log_error("productionGreenhouseVarietyBreakdown error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListCropCycles():
	data = frappe.request.get_json() or {}
	greenhouse = (data.get("greenhouse") or "").strip()
	farm = (data.get("farm") or "").strip()
	variety = (data.get("variety") or "").strip()
	limit = int(data.get("limit") or 200)
	if limit > 500:
		limit = 500
	try:
		# New model: one Crop Cycle = one variety on a set of beds. Ended
		# cycles are history and stay off the management list.
		filters = {"status": ["!=", "Ended"]}
		if greenhouse:
			filters["greenhouse"] = greenhouse
		if farm:
			filters["farm"] = farm
		if variety:
			filters["variety"] = variety
		rows = frappe.get_all(
			"Crop Cycle",
			filters=filters,
			fields=[
				"name",
				"greenhouse",
				"farm",
				"variety",
				"status",
				"planting_date",
				"planted_area",
				"qty_planted",
				"plants_standing",
				"bed_range",
			],
			order_by="modified desc",
			limit=limit,
		)
		bedcounts = {}
		names = []
		for r in rows:
			names.append(r.get("name"))
		if names:
			counted = frappe.get_all(
				"Crop Cycle Bed", filters={"parent": ["in", names]}, fields=["parent"], limit=0
			)
			for c in counted:
				p = c.get("parent")
				bedcounts[p] = bedcounts.get(p, 0) + 1
		out = []
		for r in rows:
			numbers = []
			spec = (r.get("bed_range") or "").replace("–", "-").replace("—", "-")
			for chunk in spec.split(","):
				part = chunk.strip()
				if not part:
					continue
				if "-" in part:
					bits = part.split("-")
					try:
						numbers.append(int(float(bits[0])))
						numbers.append(int(float(bits[1])))
					except Exception:
						pass
				else:
					try:
						numbers.append(int(float(part)))
					except Exception:
						pass
			out.append(
				{
					"name": r.get("name") or "",
					"greenhouse": r.get("greenhouse") or "",
					"farm": r.get("farm") or "",
					"variety": r.get("variety") or "",
					"status": r.get("status") or "",
					"planting_date": str(r.get("planting_date") or ""),
					"beds": bedcounts.get(r.get("name"), 0),
					"bays": 0,
					"varieties": 1,
					"area": r.get("planted_area") or 0.0,
					"plants": r.get("plants_standing") or r.get("qty_planted") or 0,
					"start_bed": min(numbers) if numbers else 0,
					"end_bed": max(numbers) if numbers else 0,
				}
			)
		frappe.response["data"] = {"count": len(out), "cycles": out}
	except Exception as e:
		frappe.log_error("productionListCropCycles error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListFarms():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	limit = int(data.get("limit") or 100)
	if limit > 500:
		limit = 500

	try:
		filters = {}
		if search:
			filters["name"] = ["like", "%" + search + "%"]
		rows = frappe.get_all(
			"Farm",
			filters=filters,
			fields=["name", "company"],
			order_by="name asc",
			limit=limit,
		)
		farms = []
		for r in rows:
			nm = r.get("name") or ""
			farms.append({"name": nm, "label": nm, "company": r.get("company") or ""})
		frappe.response["data"] = {"count": len(farms), "farms": farms}
	except Exception as e:
		frappe.log_error("productionListFarms error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListGreenhouseSpecs():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	farm = (data.get("farm") or "").strip()
	limit = int(data.get("limit") or 300)
	if limit > 1000:
		limit = 1000
	try:
		filters = {"disabled": 0, "is_group": 0, "warehouse_type": "Greenhouse"}
		if search:
			filters["warehouse_name"] = ["like", "%" + search + "%"]
		if farm:
			filters["custom_farm"] = farm
		ghs = frappe.get_all(
			"Warehouse",
			filters=filters,
			fields=["name", "warehouse_name", "custom_farm"],
			order_by="name asc",
			limit=limit,
		)
		# Rollups come from the Greenhouse doctype ledger; has_cycle from the
		# per-variety Crop Cycles that are still running.
		ledgers = frappe.get_all(
			"Greenhouse", fields=["name", "greenhouse", "farm", "number_of_beds", "area_planted", "varieties"]
		)
		ledgermap = {}
		for c in ledgers:
			key = c.get("greenhouse") or c.get("name")
			if key and key not in ledgermap:
				ledgermap[key] = c
		active = frappe.get_all("Crop Cycle", filters={"status": ["!=", "Ended"]}, fields=["greenhouse"])
		activeset = []
		for a in active:
			g = a.get("greenhouse")
			if g and g not in activeset:
				activeset.append(g)
		out = []
		for g in ghs:
			led = ledgermap.get(g.get("name"))
			item = {
				"name": g.get("name") or "",
				"label": g.get("warehouse_name") or g.get("name") or "",
				"farm": g.get("custom_farm") or "",
				"has_cycle": 0,
				"total_beds": 0,
				"total_area": 0.0,
				"variety_count": 0,
			}
			if led:
				item["total_beds"] = led.get("number_of_beds") or 0
				item["total_area"] = led.get("area_planted") or 0.0
				item["variety_count"] = led.get("varieties") or 0
				if not item["farm"]:
					item["farm"] = led.get("farm") or ""
			if g.get("name") in activeset or (led and (led.get("varieties") or 0) > 0):
				item["has_cycle"] = 1
			out.append(item)
		frappe.response["data"] = {"count": len(out), "greenhouses": out}
	except Exception as e:
		frappe.log_error("productionListGreenhouseSpecs error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListGreenhouses():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	farm = (data.get("farm") or "").strip()
	limit = int(data.get("limit") or 300)
	if limit > 1000:
		limit = 1000

	try:
		filters = {"disabled": 0, "is_group": 0, "name": ["like", "%GH%"]}
		if search:
			filters["name"] = ["like", "%" + search + "%"]
		if farm:
			filters["custom_farm"] = farm

		rows = frappe.get_all(
			"Warehouse",
			filters=filters,
			fields=["name", "warehouse_name", "custom_farm"],
			order_by="name asc",
			limit=limit,
		)

		out = []
		for r in rows:
			out.append(
				{
					"name": r.get("name") or "",
					"label": r.get("warehouse_name") or r.get("name") or "",
					"farm": r.get("custom_farm") or "",
				}
			)

		frappe.response["data"] = {"count": len(out), "greenhouses": out}
	except Exception as e:
		frappe.log_error("productionListGreenhouses error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListPlanForms():
	data = frappe.request.get_json() or {}
	greenhouse = (data.get("greenhouse") or "").strip()
	greenhouses = [g for g in (data.get("greenhouses") or []) if g]
	farm = (data.get("farm") or "").strip()
	plan_year = data.get("plan_year")
	plan_week = data.get("plan_week")
	limit = int(data.get("limit") or 200)
	if limit > 500:
		limit = 500
	try:
		filters = {"docstatus": ["<", 2]}
		workflow_states = [w for w in (data.get("workflow_states") or []) if w]
		has_workflow = frappe.get_meta("Production Plan Form").has_field("workflow_state")
		if workflow_states and has_workflow:
			filters["workflow_state"] = ["in", workflow_states]
		if greenhouse:
			greenhouses.append(greenhouse)
		if greenhouses:
			filters["greenhouse"] = ["in", greenhouses]
		or_filters = None
		if farm:
			# Older plans have no farm of their own; match them by greenhouse.
			farm_houses = frappe.get_all("Warehouse", filters={"custom_farm": farm}, pluck="name")
			or_filters = {"farm": farm, "greenhouse": ["in", farm_houses or [""]]}
		if plan_year:
			filters["plan_year"] = int(plan_year)
		if plan_week:
			filters["plan_week"] = int(plan_week)
		rows = frappe.get_all(
			"Production Plan Form",
			filters=filters,
			or_filters=or_filters,
			fields=[
				"name",
				"docstatus",
				"greenhouse",
				"farm",
				"company",
				"supervisor",
				"plan_year",
				"plan_week",
				"plan_period",
			]
			+ (["workflow_state"] if has_workflow else []),
			order_by="plan_year desc, plan_week desc, modified desc",
			limit=limit,
		)
		names = []
		for r in rows:
			names.append(r.get("name"))
		taskstats = {}
		stems = {}
		if names:
			for t in frappe.get_all(
				"Production Plan Task",
				filters={"parent": ["in", names]},
				fields=["parent", "status"],
				limit=0,
			):
				p = t.get("parent")
				st = taskstats.setdefault(p, {"total": 0, "open": 0, "done": 0})
				st["total"] = st["total"] + 1
				if (t.get("status") or "Open") in ["Open", "In Progress"]:
					st["open"] = st["open"] + 1
				if t.get("status") == "Done":
					st["done"] = st["done"] + 1
			for v in frappe.get_all(
				"Production Plan Variety",
				filters={"parent": ["in", names]},
				fields=["parent", "planned_stems"],
				limit=0,
			):
				p = v.get("parent")
				stems[p] = stems.get(p, 0) + int(v.get("planned_stems") or 0)
		farms = {}
		out = []
		for r in rows:
			gh = r.get("greenhouse") or ""
			if gh and gh not in farms:
				farms[gh] = frappe.db.get_value("Warehouse", gh, "custom_farm") or ""
			st = taskstats.get(r.get("name"), {"total": 0, "open": 0, "done": 0})
			out.append(
				{
					"name": r.get("name") or "",
					"greenhouse": gh,
					"farm": r.get("farm") or farms.get(gh, ""),
					"company": r.get("company") or "",
					"supervisor": r.get("supervisor") or "",
					"docstatus": r.get("docstatus") or 0,
					"plan_year": r.get("plan_year") or 0,
					"plan_week": r.get("plan_week") or 0,
					"plan_period": r.get("plan_period") or "",
					"tasks_total": st["total"],
					"tasks_open": st["open"],
					"tasks_done": st["done"],
					"planned_stems": stems.get(r.get("name"), 0),
					"workflow_state": r.get("workflow_state") or "",
				}
			)
		frappe.response["data"] = {"count": len(out), "plans": out}
	except Exception as e:
		frappe.log_error("productionListPlanForms error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListRejectionReasons():
	data = frappe.request.get_json() or {}
	limit = int(data.get("limit") or 100)
	if limit > 500:
		limit = 500

	try:
		rows = frappe.get_all(
			"QC Parameters",
			fields=["name", "parameter"],
			order_by="parameter asc",
			limit=limit,
		)
		reasons = []
		for r in rows:
			nm = r.get("name") or ""
			reasons.append({"name": nm, "label": r.get("parameter") or nm})
		frappe.response["data"] = {"count": len(reasons), "reasons": reasons}
	except Exception as e:
		frappe.log_error("productionListRejectionReasons error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListFieldRejects():
	"""Submitted Field Rejects entries, newest first, one row per item."""
	data = frappe.request.get_json() or {}
	farm = (data.get("farm") or "").strip()
	greenhouse = (data.get("greenhouse") or "").strip()
	start = max(frappe.utils.cint(data.get("start")), 0)
	page_length = min(max(frappe.utils.cint(data.get("page_length")) or 30, 1), 200)

	conds = ["se.docstatus = 1", "se.stock_entry_type = 'Field Rejects'"]
	values = {"start": start, "page_length": page_length}
	if farm:
		conds.append("COALESCE(NULLIF(se.farm, ''), w.custom_farm) = %(farm)s")
		values["farm"] = farm
	if greenhouse:
		conds.append("sed.s_warehouse = %(greenhouse)s")
		values["greenhouse"] = greenhouse
	where = " AND ".join(conds)

	try:
		total = frappe.db.sql(
			"""
            SELECT COUNT(*), COALESCE(SUM(sed.qty), 0)
            FROM `tabStock Entry` se
            JOIN `tabStock Entry Detail` sed ON sed.parent = se.name
            LEFT JOIN `tabWarehouse` w ON w.name = sed.s_warehouse
            WHERE """
			+ where,
			values,
		)[0]
		rows = frappe.db.sql(
			"""
            SELECT se.name, se.posting_date, se.posting_time,
                   COALESCE(NULLIF(se.farm, ''), w.custom_farm) AS farm,
                   sed.s_warehouse AS greenhouse, sed.item_code AS variety, sed.qty,
                   sed.custom_rejection_reason AS reason, u.full_name AS recorded_by
            FROM `tabStock Entry` se
            JOIN `tabStock Entry Detail` sed ON sed.parent = se.name
            LEFT JOIN `tabWarehouse` w ON w.name = sed.s_warehouse
            LEFT JOIN `tabUser` u ON u.name = se.owner
            WHERE """
			+ where
			+ """
            ORDER BY se.posting_date DESC, se.posting_time DESC, se.name DESC
            LIMIT %(start)s, %(page_length)s
        """,
			values,
			as_dict=True,
		)
		entries = []
		for r in rows:
			entries.append(
				{
					"name": r.name,
					"date": str(r.posting_date or ""),
					"time": frappe.utils.get_time(r.posting_time).strftime("%H:%M") if r.posting_time else "",
					"farm": r.farm or "",
					"greenhouse": r.greenhouse or "",
					"variety": r.variety or "",
					"stems": frappe.utils.flt(r.qty),
					"reason": r.reason or "",
					"recorded_by": r.recorded_by or "",
				}
			)
		frappe.response["data"] = {
			"total": frappe.utils.cint(total[0]),
			"total_stems": frappe.utils.flt(total[1]),
			"entries": entries,
		}
	except Exception as e:
		frappe.log_error("productionListFieldRejects error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListVarieties():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	limit = int(data.get("limit") or 200)
	if limit > 500:
		limit = 500
	try:
		root_groups = [r.item_group for r in _harvest_item_group_configs(["item_group"])]
		# Same mistake item_group_is_under() exists to avoid: real items never
		# sit directly in a bare parent group like "Standard Roses" or "Spray
		# Roses" -- they're in leaf groups underneath it ("Standard Roses -
		# Intermediate", etc). A flat item_group IN (root_groups) filter here
		# matched almost nothing, so the crop-cycle "New" screen's variety
		# picker showed next to no varieties. Resolve each root to its actual
		# descendant groups (nested-set lft/rgt) before filtering Items.
		groups = []
		for root in root_groups:
			bounds = frappe.db.get_value("Item Group", root, ["lft", "rgt"], as_dict=True)
			if not bounds:
				continue
			descendants = frappe.get_all(
				"Item Group", filters={"lft": [">=", bounds.lft], "rgt": ["<=", bounds.rgt]}, pluck="name"
			)
			groups.extend(descendants)
		filters = {"disabled": 0}
		if groups:
			filters["item_group"] = ["in", groups]
		if search:
			filters["item_name"] = ["like", "%" + search + "%"]
		rows = frappe.get_all(
			"Item",
			filters=filters,
			fields=["name", "item_name", "item_group"],
			order_by="item_name asc",
			limit=limit,
		)
		out = []
		for r in rows:
			out.append(
				{
					"name": r.get("name") or "",
					"label": r.get("item_name") or r.get("name") or "",
					"item_group": r.get("item_group") or "",
				}
			)
		frappe.response["data"] = {"count": len(out), "varieties": out}
	except Exception as e:
		frappe.log_error("productionListVarieties error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionRecordReplant():
	data = frappe.request.get_json() or {}
	crop_cycle = (data.get("crop_cycle") or "").strip()
	replanting_date = (data.get("replanting_date") or "").strip()
	from_bed = data.get("from_bed")
	to_bed = data.get("to_bed")
	new_variety = (data.get("new_variety") or "").strip()
	qty_uprooted = data.get("qty_uprooted")
	qty_replanted = data.get("qty_replanted")
	cost_per_plant = data.get("cost_per_plant")
	propagation_batch = (data.get("propagation_batch") or "").strip()
	reason = (data.get("reason") or "").strip()
	remarks = (data.get("remarks") or "").strip()

	if not crop_cycle:
		frappe.response["data"] = {"error": "crop_cycle is required."}
	elif not replanting_date:
		frappe.response["data"] = {"error": "replanting_date is required."}
	elif from_bed is None or to_bed is None:
		frappe.response["data"] = {"error": "from_bed and to_bed are required."}
	elif not new_variety:
		frappe.response["data"] = {"error": "new_variety is required."}
	elif qty_uprooted is None or qty_replanted is None:
		frappe.response["data"] = {"error": "qty_uprooted and qty_replanted are required."}
	elif not reason:
		frappe.response["data"] = {"error": "reason is required."}
	else:
		try:
			cycle = frappe.get_doc("Crop Cycle", crop_cycle)
			house = cycle.greenhouse
			if not frappe.db.exists("Greenhouse", house):
				frappe.response["data"] = {
					"error": "No greenhouse ledger exists for "
					+ house
					+ ". Save the crop cycle once to create it."
				}
			else:
				gh = frappe.get_doc("Greenhouse", house)
				lo = int(from_bed)
				hi = int(to_bed)
				if lo > hi:
					lo, hi = hi, lo

				# Uproot first (same date sorts before the replant), but only if
				# something is actually still standing on those beds.
				standing = 0
				for b in gh.individual_beds or []:
					if b.bed_number and lo <= int(b.bed_number) <= hi:
						if b.status in ["Planted", "Producing", "Harvesting", "Transplanted"]:
							standing = standing + int(b.plant_count or 0)
				if standing > 0:
					reasonmap = {"End of Life": "Age (End of Life)", "Soil Issue": "Other"}
					ghreason = reasonmap.get(reason, reason)
					if ghreason not in [
						"Low Yield",
						"Disease",
						"Variety Change",
						"Age (End of Life)",
						"Storm Damage",
						"Other",
					]:
						ghreason = "Other"
					qty_out = int(qty_uprooted)
					if qty_out > standing:
						qty_out = standing
					urow = gh.append("uprooting_logs", {})
					urow.uproot_date = replanting_date
					urow.from_bed = lo
					urow.to_bed = hi
					urow.qty_uprooted = qty_out
					urow.reason = ghreason

				rrow = gh.append("replanting_logs", {})
				rrow.replant_date = replanting_date
				rrow.from_bed = lo
				rrow.to_bed = hi
				rrow.new_variety = new_variety
				rrow.qty_replanted = int(qty_replanted)
				if cost_per_plant is not None:
					rrow.cost_of_replanting = float(cost_per_plant) * int(qty_replanted)
				if propagation_batch:
					rrow.propagation_batch = propagation_batch
				note = reason
				if remarks:
					note = note + ": " + remarks
				rrow.remarks = note

				# Saving replays the logs and the reverse sync creates the NEW
				# Crop Cycle for the replanted beds automatically.
				gh.save(ignore_permissions=True)
				frappe.db.commit()

				newcycles = frappe.get_all(
					"Crop Cycle",
					filters={"greenhouse": house, "variety": new_variety, "status": ["!=", "Ended"]},
					order_by="creation desc",
					limit=1,
					pluck="name",
				)
				newname = newcycles[0] if newcycles else crop_cycle
				frappe.response["data"] = {
					"status": "success",
					"name": newname,
					"message": "Replant recorded on beds "
					+ str(lo)
					+ "-"
					+ str(hi)
					+ ". New cycle: "
					+ newname
					+ ".",
				}
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error("productionRecordReplant error: " + str(e))
			frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionRecordUproot():
	data = frappe.request.get_json() or {}
	crop_cycle = (data.get("crop_cycle") or "").strip()
	uproot_date = (data.get("uproot_date") or "").strip()
	from_bed = data.get("from_bed")
	to_bed = data.get("to_bed")
	qty_uprooted = data.get("qty_uprooted")
	reason = (data.get("reason") or "").strip()
	notes = (data.get("notes") or "").strip()

	if not crop_cycle:
		frappe.response["data"] = {"error": "crop_cycle is required."}
	elif not uproot_date:
		frappe.response["data"] = {"error": "uproot_date is required."}
	elif from_bed is None or to_bed is None:
		frappe.response["data"] = {"error": "from_bed and to_bed are required."}
	elif qty_uprooted is None:
		frappe.response["data"] = {"error": "qty_uprooted is required."}
	elif not reason:
		frappe.response["data"] = {"error": "reason is required."}
	else:
		try:
			cycle = frappe.get_doc("Crop Cycle", crop_cycle)
			house = cycle.greenhouse
			# App reasons -> Greenhouse Uprooting Log select options.
			reasonmap = {"End of Life": "Age (End of Life)", "Soil Issue": "Other"}
			ghreason = reasonmap.get(reason, reason)
			if ghreason not in [
				"Low Yield",
				"Disease",
				"Variety Change",
				"Age (End of Life)",
				"Storm Damage",
				"Other",
			]:
				ghreason = "Other"

			if frappe.db.exists("Greenhouse", house):
				# Log on the Greenhouse: its reverse sync writes the uproot back
				# onto the owning Crop Cycle, updates the bed ledger and the Bed
				# master statuses, and ends the cycle if nothing is left.
				gh = frappe.get_doc("Greenhouse", house)
				row = gh.append("uprooting_logs", {})
				row.uproot_date = uproot_date
				row.from_bed = int(from_bed)
				row.to_bed = int(to_bed)
				row.qty_uprooted = int(qty_uprooted)
				row.reason = ghreason
				if notes:
					row.remarks = notes
				gh.save(ignore_permissions=True)
			else:
				bedspec = str(int(from_bed))
				if int(to_bed) != int(from_bed):
					bedspec = str(int(from_bed)) + "-" + str(int(to_bed))
				row = cycle.append("uproot_log", {})
				row.uproot_date = uproot_date
				row.bed_range = bedspec
				row.plants = int(qty_uprooted)
				cycle.save(ignore_permissions=True)
			frappe.db.commit()

			cyclestatus = frappe.db.get_value("Crop Cycle", crop_cycle, "status")
			msg = "Uproot recorded for cycle " + crop_cycle + "."
			if cyclestatus == "Ended":
				msg = msg + " Nothing left standing - the cycle is now Ended."
			frappe.response["data"] = {"status": "success", "name": crop_cycle, "message": msg}
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error("productionRecordUproot error: " + str(e))
			frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionSavePlanForm():
	data = frappe.request.get_json() or {}
	name = (data.get("name") or "").strip()
	greenhouse = (data.get("greenhouse") or "").strip()
	plan_year = data.get("plan_year")
	plan_week = data.get("plan_week")
	company = (data.get("company") or "").strip()
	farm = (data.get("farm") or "").strip()
	supervisor = (data.get("supervisor") or "").strip()
	tasks = data.get("tasks") or []
	varieties = data.get("varieties") or []

	try:
		if name:
			doc = frappe.get_doc("Production Plan Form", name)
			created = 0
		else:
			if not greenhouse:
				frappe.response["data"] = {"error": "greenhouse is required."}
				greenhouse = None
			elif not plan_year or not plan_week:
				frappe.response["data"] = {"error": "plan_year and plan_week are required."}
				greenhouse = None
			if greenhouse:
				existing = frappe.get_all(
					"Production Plan Form",
					filters={
						"greenhouse": greenhouse,
						"plan_year": int(plan_year),
						"plan_week": int(plan_week),
						"docstatus": ["<", 2],
					},
					limit=1,
					pluck="name",
				)
				if existing:
					doc = frappe.get_doc("Production Plan Form", existing[0])
					created = 0
				else:
					doc = frappe.new_doc("Production Plan Form")
					doc.greenhouse = greenhouse
					doc.plan_year = int(plan_year)
					doc.plan_week = int(plan_week)
					doc.plan_period = "W" + str(int(plan_week)) + " " + str(int(plan_year))
					doc.company = company or frappe.db.get_single_value("Global Defaults", "default_company")
					created = 1
		if greenhouse is not None or name:
			ensure_plan_editable(doc)
			if not doc.is_new() and not can_edit_plan(doc):
				frappe.throw(
					_("Plan {0} is {1}. Tasks can only change before it is approved.").format(
						doc.name, doc.workflow_state
					)
				)
			if company:
				doc.company = company
			if farm:
				doc.farm = farm
			if supervisor:
				doc.supervisor = supervisor
			# Rows with a 'name' update that row; rows without append. Nothing
			# is ever deleted from here — removing planned work is a desk job.
			taskmap = {}
			for t in doc.tasks or []:
				taskmap[t.name] = t
			for entry in tasks:
				row = taskmap.get(entry.get("name"))
				if not row:
					row = doc.append("tasks", {})
				if entry.get("day") is None and entry.get("day_of_week") is not None:
					entry["day"] = entry.get("day_of_week")
				for f in [
					"task_name",
					"assigned_task",
					"day",
					"purpose",
					"supervisors_remarks",
					"operation",
					"variety",
					"beds",
					"due_date",
					"assigned_to",
					"status",
					"completion_note",
				]:
					if entry.get(f) is not None:
						row.set(f, entry.get(f))
				if entry.get("target") is not None:
					row.target = int(entry.get("target") or 0)
				if entry.get("actual") is not None:
					row.actual = int(entry.get("actual") or 0)
				if not row.greenhouse:
					row.greenhouse = doc.greenhouse
				if not row.status:
					row.status = "Open"
			varmap = {}
			for v in doc.varieties or []:
				varmap[v.name] = v
				varmap[v.variety] = v
			for entry in varieties:
				row = varmap.get(entry.get("name")) or varmap.get(entry.get("variety"))
				if not row:
					row = doc.append("varieties", {})
					row.variety = entry.get("variety")
				if entry.get("planned_stems") is not None:
					row.planned_stems = int(entry.get("planned_stems") or 0)
				if entry.get("notes") is not None:
					row.notes = entry.get("notes")
			doc.save(ignore_permissions=True)
			frappe.db.commit()
			todos = len(
				frappe.get_all(
					"ToDo",
					filters={"reference_type": "Production Plan Form", "reference_name": doc.name},
					pluck="name",
				)
			)
			verb = "created" if created else "updated"
			frappe.response["data"] = {
				"status": "success",
				"name": doc.name,
				"message": "Plan "
				+ doc.name
				+ " "
				+ verb
				+ " with "
				+ str(len(doc.tasks or []))
				+ " task(s).",
				"tasks": len(doc.tasks or []),
				"todos": todos,
			}
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error("productionSavePlanForm error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionSetGreenhouseGrower():
	data = frappe.request.get_json() or {}
	employee = (data.get("employee") or "").strip()
	greenhouse = (data.get("greenhouse") or "").strip()
	action = (data.get("action") or "").strip()
	user = frappe.session.user
	is_admin = user == "Administrator"
	role_rows = frappe.get_all(
		"Has Role", filters={"parent": user, "role": "Production Section Head"}, fields=["name"], limit=1
	)
	try:
		if not (role_rows or is_admin):
			frappe.response["data"] = {"error": "Role 'Production Section Head' required to manage growers."}
		elif not employee or not greenhouse:
			frappe.response["data"] = {"error": "employee and greenhouse are required."}
		elif action not in ("add", "remove"):
			frappe.response["data"] = {"error": "action must be 'add' or 'remove'."}
		elif not frappe.db.exists("Employee", employee):
			frappe.response["data"] = {"error": "Employee not found: " + employee}
		elif not frappe.db.exists("Warehouse", greenhouse):
			frappe.response["data"] = {"error": "Greenhouse not found: " + greenhouse}
		else:
			existing = frappe.get_all(
				"Employee Greenhouse",
				filters={"parent": employee, "parenttype": "Employee", "greenhouse": greenhouse},
				fields=["name"],
				limit=1,
			)
			if action == "add":
				if existing:
					frappe.response["data"] = {
						"status": "exists",
						"message": "Grower already linked to this greenhouse.",
					}
				else:
					row = frappe.get_doc(
						{
							"doctype": "Employee Greenhouse",
							"parenttype": "Employee",
							"parentfield": "custom_greenhouses",
							"parent": employee,
							"greenhouse": greenhouse,
						}
					)
					row.insert(ignore_permissions=True)
					frappe.db.commit()
					frappe.response["data"] = {"status": "added"}
			else:
				if existing:
					frappe.delete_doc("Employee Greenhouse", existing[0].get("name"), ignore_permissions=True)
					frappe.db.commit()
					frappe.response["data"] = {"status": "removed"}
				else:
					frappe.response["data"] = {
						"status": "missing",
						"message": "Grower was not linked to this greenhouse.",
					}
	except Exception as e:
		frappe.db.rollback()
		frappe.log_error("productionSetGreenhouseGrower error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListGrowerCandidates():
	"""Active employees the grower picker offers (upande_agriculture develop a9594e9): those with the
	designation "Grower", or every active employee when the site has no such designation."""
	data = (frappe.request.get_json(silent=True) if frappe.request else None) or {}
	search = (data.get("search") or "").strip()
	limit = min(int(data.get("limit") or 50), 200)
	try:
		filters = {"status": "Active"}
		if frappe.db.exists("Designation", "Grower"):
			filters["designation"] = "Grower"
		if search:
			filters["employee_name"] = ["like", "%" + search + "%"]
		rows = frappe.get_all("Employee", filters=filters, fields=["name", "employee_name"],
			order_by="employee_name asc", limit=limit)
		out = [{"employee": r.name, "employee_name": r.employee_name or r.name} for r in rows]
		frappe.response["data"] = {"count": len(out), "candidates": out}
	except Exception as e:
		frappe.log_error("productionListGrowerCandidates error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionUpdatePlanTask():
	data = frappe.request.get_json() or {}
	plan = (data.get("plan") or "").strip()
	task = (data.get("task") or "").strip()
	status = (data.get("status") or "").strip()
	completion_note = (data.get("completion_note") or "").strip()
	supervisors_remarks = data.get("supervisors_remarks")
	actual = data.get("actual")

	if not plan:
		frappe.response["data"] = {"error": "plan is required."}
	elif not task:
		frappe.response["data"] = {"error": "task is required."}
	elif status not in ["Open", "In Progress", "Done", "Skipped"]:
		frappe.response["data"] = {"error": "status must be one of Open, In Progress, Done, Skipped."}
	else:
		try:
			doc = frappe.get_doc("Production Plan Form", plan)
			row = None
			for t in doc.tasks or []:
				if t.name == task:
					row = t
			if not row:
				frappe.response["data"] = {"error": "Task " + task + " not found on " + plan + "."}
			else:
				ensure_plan_editable(doc)
				if not can_enter_actuals(doc):
					frappe.throw(
						_("Plan {0} is {1}. Actuals can be keyed in once it is approved.").format(
							plan, doc.workflow_state
						)
					)
				row.status = status
				now = frappe.utils.now()
				if status == "In Progress" and not row.started_at:
					row.started_at = now
				if status in ["Done", "Skipped"]:
					row.completed_at = now
				if status == "Open":
					row.completed_at = None
				if completion_note:
					row.completion_note = completion_note
				if supervisors_remarks is not None:
					row.supervisors_remarks = supervisors_remarks
				if actual is not None and actual != "":
					row.actual = int(actual or 0)
				# Finishing tasks never submits the plan: actuals go to the
				# manager through "Submit for Verification". Older app builds
				# still send submit=true with "Mark done"; it is ignored.
				doc.save(ignore_permissions=True)
				frappe.db.commit()
				frappe.response["data"] = {
					"status": "success",
					"name": plan,
					"task": task,
					"docstatus": doc.docstatus,
					"message": (row.task_name or "Task") + " marked " + status + ".",
				}
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error("productionUpdatePlanTask error: " + str(e))
			frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def reportDeviceTelemetry():
	# Server Script (API), api_method = reportDeviceTelemetry
	# Inserts one Device Telemetry record from the posted payload. Fail-safe, no submit.
	# Payload: { "data": { device_id, model, os, app_version, ... , captured_at, is_connected } }
	frappe.response["message"] = {"status": "error", "message": "Script failed"}
	try:
		data = frappe.request.get_json()
		if isinstance(data, dict) and "data" in data:
			data = data.get("data")
		data = data or {}

		fields = [
			"device_id",
			"device_name",
			"model",
			"brand",
			"os",
			"os_version",
			"app_name",
			"app_version",
			"build",
			"ota_update_id",
			"ota_channel",
			"battery_level",
			"battery_state",
			"network_type",
			"cellular_generation",
			"storage_free",
			"storage_total",
			"user",
			"user_full_name",
			"captured_at",
		]
		doc = {"doctype": "Device Telemetry"}
		i = 0
		while i < len(fields):
			f = fields[i]
			doc[f] = data.get(f)
			i = i + 1
		doc["is_connected"] = 1 if data.get("is_connected") else 0
		# Device sends ISO-8601 with a 'Z'/'T' which MySQL Datetime rejects — normalise
		# to 'YYYY-MM-DD HH:MM:SS.ffffff'.
		ts = data.get("captured_at")
		doc["captured_at"] = str(ts).replace("T", " ").replace("Z", "")[:26] if ts else None
		doc["raw_json"] = json.dumps(data)

		d = frappe.get_doc(doc)
		d.insert(ignore_permissions=True)
		frappe.db.commit()
		frappe.response["message"] = {"status": "success", "name": d.name}
	except Exception as e:
		frappe.response["message"] = {"status": "error", "message": str(e)}


@frappe.whitelist()
def submitFieldRejects():
	variety = frappe.form_dict.get("variety")
	no_of_stems = frappe.form_dict.get("no_of_stems")
	rejection_reason = frappe.form_dict.get("rejection_reason")
	farm = frappe.form_dict.get("farm")
	greenhouse = frappe.form_dict.get("greenhouse")

	if not variety or not no_of_stems or not rejection_reason or not farm or not greenhouse:
		frappe.throw("Missing required fields: variety, no_of_stems, rejection_reason, farm, greenhouse")

	qty = frappe.utils.cint(no_of_stems)
	if qty <= 0:
		frappe.throw("Number of stems must be greater than 0")

	# the greenhouse's own company, and that company's rejects store: nothing named per site here
	company = frappe.db.get_value("Warehouse", greenhouse, "company")
	if not company:
		frappe.throw(_("Warehouse {0} not found.").format(greenhouse))
	cost_center = frappe.db.get_value("Warehouse", greenhouse, "custom_cost_center") or frappe.db.get_value(
		"Company", company, "cost_center"
	)
	if not cost_center:
		frappe.throw(_("Set a Cost Center on warehouse {0}.").format(greenhouse))
	rejects_warehouse = frappe.db.get_value(
		"Warehouse", {"company": company, "is_group": 0, "warehouse_name": "Rejects"}
	) or frappe.db.get_value("Warehouse", {"company": company, "is_group": 0, "warehouse_name": ("like", "%Reject%")})
	if not rejects_warehouse:
		frappe.throw(_("Create a Rejects warehouse for {0} first.").format(company))

	doc = frappe.get_doc(
		{
			"doctype": "Stock Entry",
			"stock_entry_type": "Field Rejects",
			"posting_date": frappe.utils.today(),
			"posting_time": frappe.utils.nowtime(),
			"company": company,
			"farm": farm,
			"items": [
				{
					"s_warehouse": greenhouse,
					"t_warehouse": rejects_warehouse,
					"farm": farm,
					"item_code": variety,
					"qty": qty,
					"custom_rejection_reason": rejection_reason,
					"cost_center": cost_center,
				}
			],
		}
	)

	doc.insert()
	doc.submit()

	frappe.response["message"] = {
		"status": "success",
		"name": doc.name,
		"message": "Field rejection recorded successfully",
	}


@frappe.whitelist()
def productionListCompanies():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	limit = int(data.get("limit") or 200)
	if limit > 500:
		limit = 500
	try:
		filters = {}
		if search:
			filters["name"] = ["like", "%" + search + "%"]
		rows = frappe.get_all("Company", filters=filters, fields=["name"], order_by="name asc", limit=limit)
		out = []
		for r in rows:
			out.append({"name": r.get("name"), "label": r.get("name")})
		frappe.response["data"] = {"count": len(out), "companies": out}
	except Exception as e:
		frappe.log_error("productionListCompanies error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListEmployees():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	company = (data.get("company") or "").strip()
	limit = int(data.get("limit") or 500)
	if limit > 5000:
		limit = 5000
	try:
		filters = {"status": "Active"}
		if company:
			filters["company"] = company
		or_filters = None
		if search:
			or_filters = {"employee_name": ["like", "%" + search + "%"], "name": ["like", "%" + search + "%"]}
		rows = frappe.get_all(
			"Employee",
			filters=filters,
			or_filters=or_filters,
			fields=["name", "employee_name", "designation"],
			order_by="employee_name asc",
			limit=limit,
		)
		out = []
		for r in rows:
			out.append(
				{
					"name": r.get("name"),
					"label": r.get("employee_name") or r.get("name"),
					"designation": r.get("designation") or "",
				}
			)
		me = (
			frappe.db.get_value("Employee", {"user_id": frappe.session.user, "status": "Active"}, "name")
			or ""
		)
		my_company = (
			(frappe.db.get_value("Employee", me, "company") if me else None)
			or frappe.defaults.get_user_default("Company")
			or frappe.db.get_single_value("Global Defaults", "default_company")
			or ""
		)
		frappe.response["data"] = {"count": len(out), "employees": out, "me": me, "my_company": my_company}
	except Exception as e:
		frappe.log_error("productionListEmployees error: " + str(e))
		frappe.response["data"] = {"error": str(e)}


@frappe.whitelist()
def productionListTasks():
	data = frappe.request.get_json() or {}
	search = (data.get("search") or "").strip()
	limit = int(data.get("limit") or 500)
	if limit > 5000:
		limit = 5000
	try:
		filters = {"status": ["not in", ["Cancelled", "Template"]]}
		or_filters = None
		if search:
			or_filters = {"subject": ["like", "%" + search + "%"], "name": ["like", "%" + search + "%"]}
		rows = frappe.get_all(
			"Task",
			filters=filters,
			or_filters=or_filters,
			fields=["name", "subject", "project"],
			order_by="subject asc",
			limit=limit,
		)
		out = []
		for r in rows:
			out.append(
				{
					"name": r.get("name"),
					"label": r.get("subject") or r.get("name"),
					"project": r.get("project") or "",
				}
			)
		frappe.response["data"] = {"count": len(out), "tasks": out}
	except Exception as e:
		frappe.log_error("productionListTasks error: " + str(e))
		frappe.response["data"] = {"error": str(e)}
