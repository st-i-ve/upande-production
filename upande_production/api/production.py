"""Desk API for the production frontend. Every endpoint returns data or {"error": msg}."""

import frappe
from frappe import _
from frappe.utils import flt

from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import crop_groups, crop_properties, field_crops, operation_crops
from upande_production.production.logic import analytics, bands, blockcost, cycle_chain, labourers, plans, plugins, rules, stages, supervisors, work
from upande_production.production.logic import drymatter as drymatter_logic
from upande_production.production.logic import task_schedule
from upande_production.production.logic.settings import (
	PAY_ROLES, can_reschedule, can_see_pay, is_assistant_manager, is_manager, limited_sections,
)
from upande_production.production.logic import past_tasks, progress, schedule, season_totals, task_approval, unit_groups, unit_words
from upande_production.production.logic.units import unit_filter
from upande_production.production.logic.weeks import iso_week_bounds

MANAGE_ROLES = {"Production Manager", "System Manager", "Avocado Production Manager"}


# -- helpers -----------------------------------------------------------------


def _is_admin():
	return frappe.session.user == "Administrator"


def _can_see_flags():
	"""Cycle flags are for managers only."""
	return _is_admin() or bool(MANAGE_ROLES & set(frappe.get_roles()))


def _can_see_pay():
	return can_see_pay()


def _need(doctype, ptype="read"):
	frappe.has_permission(doctype, ptype, throw=True)


def _farm(farm):
	return farm or None


def _save(doctype, data, protected=()):
	"""Insert, or update when data.name is set. Returns the saved doc."""
	data = dict(as_dict(data) or {})
	for k in ("doctype", "docstatus", "modified", "creation", "owner", *protected):
		data.pop(k, None)
	name = data.pop("name", None)
	if name:
		_need(doctype, "write")
		doc = frappe.get_doc(doctype, name)
		doc.update(data)
		doc.save()
	else:
		_need(doctype, "create")
		if "crop" in frappe.get_meta(doctype).get_valid_columns() and not data.get("crop") and data.get("unit"):
			# the cycle's crop group when the record names one, else the block's
			data["crop"] = unit_groups.record_group(data.get("cycle"), data["unit"])
		doc = frappe.get_doc({"doctype": doctype, **data})
		doc.insert()
	return doc


def _unit_rows(crop):
	"""Unit rows for list_units, including current cycle/item and has_geojson. The crop group's units, and the groups
	of units (a pivot) one of them sits in: a pivot growing two crop groups lists only this group's slices."""
	rows = frappe.db.sql(
		"""select name, unit_type, parent_production_unit as parent, is_group, area_ha, plant_count,
		cost_center, status, cleared_on, if(ifnull(geojson, '') = '', 0, 1) as has_geojson
		from `tabProduction Unit` where name in %s and status != 'Retired' order by lft""",
		(tuple(unit_groups.names_in_group(crop)) or ("",),),
		as_dict=True,
	)
	unit_words.mark_primary(rows)  # is_primary: the units the dashboards count when a type is marked primary
	cycles = analytics.current_cycles(crop)
	running = analytics.running_cycles(crop)
	flag_by_cycle = {x["cycle"]: x["flags"] for x in cycle_chain.flag_rows(crop)} if _can_see_flags() else {}
	for r in rows:
		cy = cycles.get(r.name)
		r["current_cycle"] = cy.name if cy else None
		r["item"] = cy.item if cy else None
		r["variety"] = cy.variety if cy else None
		r["field_crop"] = cy.field_crop if cy else None
		r["current_stage"] = cy.current_stage if cy else None
		r["flags"] = flag_by_cycle.get(cy.name, []) if cy else []
		r["cycles"] = [dict(c, flags=flag_by_cycle.get(c.name, [])) for c in running.get(r.name, [])]
	dm = _dry_matter_by_unit(crop)
	replaced = _plants_replaced(crop)
	for r in rows:
		r["dry_matter"] = dm.get(r.name)
		r["plants_replaced"] = replaced.get(r.name, 0)
	return rows


def _dry_matter_by_unit(crop):
	"""Latest dry matter per unit: generic Dry Matter Test, and the tree yield model's projection for a section whose
	crops follow one."""
	from upande_production.api import drymatter

	out = drymatter.latest_by_unit(crop)
	if crop_properties.has_property(crop, "tree_yield_model"):
		try:
			from upande_production.api import avocado_model, avocadoapi

			model = avocado_model.load_model(crop)
			for blk, p in avocadoapi.dm_projection(avocadoapi._samples(model), model,
					minimums=avocadoapi.block_minimums(model)).items():
				out.setdefault(blk, {"pct": p["dry_matter_pct"], "target": p["minimum_pct"],
					"ready": bool(p["ready"]), "date": p["sample_date"]})
		except Exception:
			frappe.log_error(title="upande_production: avocado dry matter on blocks")
	return out


def _plants_replaced(crop):
	"""Approved Gap filling work (uom Plant) per unit."""
	rows = frappe.db.sql(
		"""select w.unit, sum(w.qty) from `tabCasual Labour Work` w
		join `tabField Operation` o on o.name = w.operation
		where w.crop = %s and w.docstatus < 2 and w.approval_status = 'Approved' and w.uom = 'Plant'
		and o.operation_name = 'Gap filling' group by w.unit""",
		(crop,),
	)
	return {u: int(q or 0) for u, q in rows}


# -- bootstrap ---------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def get_bootstrap():
	roles = set(frappe.get_roles())
	admin = _is_admin()
	crops = frappe.get_all(
		"Production Section",
		filters={"enabled": 1},
		fields=[
			"name", "crop_key", "accent_color", "icon_key", "unit_label", "parent_unit_label",
			"sub_unit_label", "yield_uom", "uses_crop_cycles", "desk_launcher", "dry_matter_testing", "dry_matter_on", "dry_matter_target_pct",
			"grown_for_silage",
		],
		order_by="sort_order asc, name asc",
	)
	only = limited_sections()
	if only is not None:  # a role limited to some sections (Settings, "Sections a role may see") sees those only
		crops = [c for c in crops if c["name"] in only]
	# the farms each crop has blocks on: pages default to these, not to any farm (a site can carry farms of other
	# apps or test leftovers with none of this crop's blocks)
	farms_of = {}
	for r in frappe.get_all("Production Unit", filters={"status": ("!=", "Retired"), "farm": ("is", "set")},
			fields=["crop", "farm"], distinct=True, order_by="farm asc"):
		farms_of.setdefault(r.crop, []).append(r.farm)
	for c in crops:
		c["farms"] = farms_of.get(c["name"], [])
	for c in crops:  # the page gate: the crop's default is on, or one of its varieties says Yes
		c["dry_matter_testing"] = int(drymatter_logic.crop_tests_dry_matter(c["name"]))
	for c in crops:  # a section with Field Crops (Fruits & Vegetables): Cabbage, Maize ... each with its harvest unit
		has = bool(field_crops.crops_of(c["name"]))  # list_for falls back to every crop; the bootstrap wants the section's own
		c["field_crops"] = field_crops.list_for(c["name"], enabled_only=True) if has else []
		c["has_field_crops"] = int(field_crops.has_field_crops(c["name"]))
	for c in crops:  # layout, properties and the section's crops with theirs (what the sidebar and crop switcher read)
		c.update(crop_properties.section_payload(c["name"]))
	# unit_label / parent_unit_label / sub_unit_label from the section's primary units (the typed labels are the
	# fallback), plus unit_label_plural and primary_unit_type
	unit_words.apply_words(crops)
	return {
		"crops": crops,
		"crop_groups": crop_groups.tree(),
		"farms": frappe.get_all("Farm", pluck="name", order_by="name asc"),
		"can_see_pay": _can_see_pay(),
		"can_plan": admin or bool(PAY_ROLES & roles),
		"can_manage": admin or bool(MANAGE_ROLES & roles),
		"can_reschedule": can_reschedule(),
		"can_log_progress": bool(frappe.has_permission("Task Progress Log", "create")),
		"is_manager": is_manager(),
		"is_assistant_manager": is_assistant_manager(),
		"assistant_step": True,  # always on; kept one release for older bundles and the phone app
		"can_read_cycle_requests": bool(frappe.has_permission("Production Cycle Change Request", "read")),
		"labour_term": labour_term(),
		"plugin_nav": plugin_nav(crops),
		"onboarding": onboarding_state(admin or bool(MANAGE_ROLES & roles)),
	}


def onboarding_state(can_manage) -> dict:
	"""needed: a manager on a site with no enabled section (the first-run wizard); completed: the wizard was finished."""
	completed = False
	if frappe.get_meta("Upande Production Settings").has_field("onboarding_completed"):
		completed = bool(frappe.db.get_single_value("Upande Production Settings", "onboarding_completed"))
	needed = bool(can_manage) and not frappe.db.exists("Production Section", {"enabled": 1})
	return {"needed": needed, "completed": completed}


@frappe.whitelist(methods=["POST"])
@run
def section_properties(section):
	"""{properties: {key: 0|1}, layout} of a section (the Production Section form shows its fallback fields by them)."""
	if not section or not frappe.db.exists("Production Section", section):
		frappe.throw(_("Crop group {0} not found.").format(section or ""), frappe.DoesNotExistError)
	frappe.has_permission("Production Section", "read", doc=section, throw=True)
	return {"properties": crop_properties.section_properties(section), "layout": crop_properties.section_layout(section)}


def plugin_nav(crops):
	"""Sidebar entries that installed plug-in apps add to production (e.g. UpandeCNP's Crop Nutrition).

	A plug-in declares them in its hooks.py:
		production_nav = [{"group": "Crop Nutrition", "label": "Programmes", "icon": "sprout",
			"url": "/app/fertilizer-programme", "doctype": "Fertilizer Programme",
			"section_flag": "uses_crop_nutrition"}]
	frappe.get_hooks reads installed apps only, so an entry exists exactly when its app is installed.
	Dropped when the user cannot read `doctype` (hidden, not greyed). With `section_flag` (a Check the
	plug-in adds to Production Section) the entry shows only on sections that have it on. `url` may hold
	{crop_key} and {section}, filled per section by the app.
	"""
	out = []
	for item in frappe.get_hooks("production_nav") or []:
		if not isinstance(item, dict) or not item.get("label") or not item.get("url"):
			continue
		dt = item.get("doctype")
		if dt and not (frappe.db.exists("DocType", dt) and frappe.has_permission(dt, "read")):
			continue
		sections = None
		flag = item.get("section_flag")
		if flag:
			if not frappe.db.has_column("Production Section", flag):
				continue
			on = set(frappe.get_all("Production Section", filters={flag: 1}, pluck="name"))
			sections = [c["name"] for c in crops if c["name"] in on]
			if not sections:
				continue
		out.append({"group": item.get("group") or "More", "label": item["label"], "icon": item.get("icon") or "",
			"url": item["url"], "sections": sections})
	return out


# the farm's word for its casual workers (Upande Production Settings > Labour Term, free text), plural and singular
def labour_term():
	from upande_production.production.logic.labour import term

	return term()


# -- overview, units, cycles -------------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def get_overview(crop):
	_need("Production Unit")
	return analytics.overview(crop)


@frappe.whitelist(methods=["POST"])
@run
def list_units(crop):
	_need("Production Unit")
	return {"units": _unit_rows(crop)}


@frappe.whitelist(methods=["POST"])
@run
def get_unit(name):
	_need("Production Unit")
	doc = frappe.get_doc("Production Unit", name)
	unit = doc.as_dict()
	unit["parent"] = doc.parent_production_unit
	cycles = frappe.get_all(
		"Production Crop Cycle", filters={"unit": name}, fields=_CYCLE_FIELDS, order_by="start_date desc"
	)
	cur = next((c for c in cycles if c.status in ("Active", "Harvesting")), None)
	unit["current_cycle"] = cur.name if cur else None
	unit["item"] = cur.item if cur else None
	work_rows = frappe.get_all(
		"Casual Labour Work",
		filters={"unit": name, "docstatus": 1},
		fields=["name", "work_date", "employee", "employee_name", "operation", "qty", "uom"],
		order_by="work_date desc, creation desc",
		limit=20,
	)
	# what installed plug-in apps recorded on this unit (production_unit_activity hook); [] with none installed
	return {"unit": unit, "cycles": cycles, "recent_work": work_rows, "plugin_activity": plugins.unit_activity(name),
		"season_totals": season_totals.summary(season_totals.rows_for_units([name]))}


@frappe.whitelist(methods=["POST"])
@run
def season_discrepancies(crop, farm=None, tolerance_pct=None):
	"""Per unit and season: a typed season total beside the recorded picks (logic/season_totals). Retired units are
	listed too: their seasons are still history."""
	_need("Production Unit")
	_need("Production Harvest")
	filters = {"crop": crop, "is_group": 0}
	if farm:
		filters["farm"] = farm
	units = frappe.get_all("Production Unit", filters=filters, pluck="name", limit_page_length=0)
	tol = flt(tolerance_pct) if tolerance_pct not in (None, "") else season_totals.TOLERANCE_PCT
	return season_totals.summary(season_totals.rows_for_units(units, tol), tol)


_CYCLE_FIELDS = [
	"name", "title", "unit", "item", "cycle_type", "harvest_pattern", "start_date", "expected_harvest_start",
	"expected_harvest_end", "protocol", "status", "area_ha", "previous_cycle", "variety", "current_stage",
	"cycle_no", "expected_flowering_date", "actual_flowering_date", "actual_harvest_start", "actual_harvest_end",
	"due_for_uprooting", "proposed_next_cycle", "protocol_flags", "flowering_season", "juvenile",
	"plant_count", "existing_cycle", "planting_date", "last_harvest_date", "last_season_yield_kg", "field_crop",
]


@frappe.whitelist(methods=["POST"])
@run
def list_cycles(crop, unit=None, status=None):
	_need("Production Crop Cycle")
	filters = {"crop": crop}
	if unit:
		filters["unit"] = unit
	else:
		filters = unit_filter(filters)
	if status:
		filters["status"] = status
	cycles = frappe.get_all("Production Crop Cycle", filters=filters, fields=_CYCLE_FIELDS, order_by="start_date desc")
	see = _can_see_flags()
	pending = {r.cycle: {"name": r.name, "action": r.action, "requested_by": r.requested_by, "changes": frappe.parse_json(r.changes) or {}}
		for r in frappe.get_all(
			"Production Cycle Change Request", filters={"status": "Pending", "cycle": ("in", [c["name"] for c in cycles] or [""])},
			fields=["name", "cycle", "action", "requested_by", "changes"])}
	patterns = {v.name: v.harvest_pattern or "Once" for v in frappe.get_all(
		"Production Variety", filters={"name": ("in", list({c["variety"] for c in cycles if c.get("variety")}) or [""])},
		fields=["name", "harvest_pattern"])}
	for c in cycles:
		c["harvest_pattern"] = patterns.get(c.get("variety"))
		c["stage_bands"] = _stage_bands(c)
		fl = c.pop("protocol_flags", None) or ""
		c["flags"] = [f for f in fl.split("\n") if f] if see else []
		c["pending_request"] = pending.get(c["name"])
	return {"cycles": cycles}


@frappe.whitelist(methods=["POST"])
@run
def cycle_flags(crop):
	"""Open cycles that are off protocol: {"rows": [{cycle, unit, variety, flags: [str]}]}."""
	_need("Production Crop Cycle")
	return {"rows": cycle_chain.flag_rows(crop) if _can_see_flags() else []}


@frappe.whitelist(methods=["POST"])
@run
def cycle_key_events(crop, farm=None, frm=None, to=None):
	"""Protocol key activities of the section's cycles between two dates, with the projected next cycles' (see
	production/logic/key_events.py): {"events": [{cycle, unit, cycle_no, week, operation, operation_name, date, kind:
	key|cutback, status: actual|assumed|proposed, row, task_status, projected, from_cycle}]}."""
	from upande_production.production.logic import key_events
	from upande_production.production.logic.settings import crop_allowed

	_need("Production Crop Cycle")
	if not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)
	return {"events": key_events.crop_events(crop, _farm(farm), frm or None, to or None)}


@frappe.whitelist(methods=["POST"])
@run
def cycle_expiry(crop, farm=None):
	"""Running cycles with when they should end and whether they are past it (production/logic/cycle_expiry.py):
	{"rows": [{cycle, unit, variety, protocol, status, expected_end, source: cutback|harvest_end|weeks_in_ground|
	harvest_window|lifespan, overdue_days, level: ok|due_soon|overdue, missing, due_for_uprooting}]}."""
	from upande_production.production.logic import cycle_expiry as expiry
	from upande_production.production.logic.settings import crop_allowed

	_need("Production Crop Cycle")
	if not crop_allowed(crop):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)
	return {"rows": expiry.crop_expiry(crop, _farm(farm))}


@frappe.whitelist(methods=["POST"])
@run
def cycle_outlook(cycle):
	"""Where a cycle is, what is next and when the next cycle starts (the cycle dialog): key_events.outlook."""
	from upande_production.production.logic import key_events
	from upande_production.production.logic.settings import crop_allowed

	_need("Production Crop Cycle")
	if not crop_allowed(frappe.db.get_value("Production Crop Cycle", cycle, "crop")):
		frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)
	return key_events.outlook(cycle)


def _stage_bands(c):
	"""The variety's stages with real dates (actuals applied) for the Gantt; [] without a variety."""
	if not c.get("variety"):
		return []
	try:
		return [
			{"stage": b["stage"], "start": str(b["start"]), "end": str(b["end"]), "is_harvest": int(b["is_harvest"]),
				"actual": bool(b["actual"])}
			for b in stages.timeline(c["name"])
		]
	except Exception:
		return []


@frappe.whitelist(methods=["POST"])
@run
def save_cycle(data):
	before = None
	name = as_dict(data).get("name") if as_dict(data) else None
	if name:
		before = frappe.db.get_value("Production Crop Cycle", name, "proposed_next_cycle")
	doc = _save("Production Crop Cycle", data)
	after = doc.get("proposed_next_cycle")
	return {"name": doc.name, "proposed_next_cycle": after if after and after != before else None}


# -- weekly plan -------------------------------------------------------------

_TASK_EDITABLE = ("unit", "cycle", "operation", "planned_qty", "uom", "due_date", "supervisor", "note")


@frappe.whitelist(methods=["POST"])
@run
def get_plan(crop, farm, year, week):
	_need("Production Work Plan")
	year, week = int(year), int(week)
	start, end = iso_week_bounds(year, week)
	filters = {"crop": crop, "plan_year": year, "plan_week": week}
	filters["farm"] = farm if farm else ("in", ["", None])
	name = frappe.db.get_value("Production Work Plan", filters)
	out = {"plan": name, "week_start": start, "week_end": end, "tasks": []}
	if not name:
		return out
	tasks = frappe.get_all(
		"Work Plan Task",
		filters=unit_filter({"parent": name, "parenttype": "Production Work Plan", **task_approval.visible_filter()}),
		fields=[
			"name", "unit", "cycle", "operation", "operation_name", "planned_qty", "done_qty", "pending_qty", "uom",
			"due_date", "supervisor", "status", "deviation", "protocol_ref", "note",
			"rule_status", "rule_notes", "override_reason", "times_per_week",
			"original_due_date", "postpone_count", "postpone_reason", "postponed_by", "postponed_on",
			"assigned_by", "awaiting_approval", "forwarded_by", "forwarded_on", "past_planned",
			# connected to Work Management: what it answered and did, as last read back (read-only)
			"wm_planner", "wm_delivery_status", "wm_delivery_message", "wm_state", "wm_fulfilled_qty",
			"wm_confirmed_qty", "wm_person_days", "wm_synced_on",
		],
		order_by="idx asc",
	)
	task_approval.annotate_teams(tasks)
	by_task = {}
	for w in frappe.get_all(
		"Casual Labour Work",
		filters={"plan": name, "docstatus": ("<", 2)},
		fields=["name", "plan_task", "employee", "employee_name", "qty", "uom", "operation", "work_date",
			"approval_status", "review_note"],
		order_by="creation asc",
	):
		by_task.setdefault(w.pop("plan_task"), []).append(w)
	labourers.annotate_work([w for ws in by_task.values() for w in ws])
	sup = [t.supervisor for t in tasks if t.supervisor]
	sup_names = (
		dict(frappe.get_all("Employee", filters={"name": ("in", sup)}, fields=["name", "employee_name"], as_list=True))
		if sup
		else {}
	)
	colors = dict(frappe.get_all("Field Operation", fields=["name", "color"], as_list=True))
	labourers.attach_operation_targets(tasks)
	field_crops.annotate_cycles(tasks)
	last_log = progress.latest_by_task(name)
	for t in tasks:
		t["last_progress_on"] = last_log.get(t.name)
		t["color"] = colors.get(t.operation) or None
		t["deviation"] = t.deviation or None
		t["supervisor_name"] = sup_names.get(t.supervisor)
		t["work"] = by_task.get(t.name, [])
		t["is_key"] = schedule.is_key_ref(t.protocol_ref)  # from a protocol key activity
	out["tasks"] = tasks
	return out


def _task_rules(vals, override_reason=None, exclude_task=None) -> dict:
	"""Activity rules for a task being added or moved: Block refuses, Warn needs override_reason. An operation kept
	for other crops than the unit grows is refused first (no override)."""
	operation_crops.refuse_if_wrong_crop(vals.get("operation"), vals.get("unit"), vals.get("cycle") or None)
	if not (vals.get("operation") and vals.get("unit") and vals.get("due_date")):
		return {}
	breaches = rules.check(cycle=vals.get("cycle") or None, unit=vals["unit"], operation=vals["operation"],
		on_date=vals["due_date"], exclude_task=exclude_task)
	return rules.enforce(breaches, override_reason)


@frappe.whitelist(methods=["POST"])
@run
def save_plan_tasks(crop, farm, year, week, tasks, override_reason=None):
	_need("Production Work Plan", "write")
	tasks = as_dict(tasks) or []
	plan = plans.get_or_create_plan(crop, _farm(farm), int(year), int(week))
	reawait = is_assistant_manager()
	plan.flags.approval_fields_ok = bool(reawait)  # only the re-await below may rewrite the approval fields
	for t in tasks:
		name = t.get("name")
		if t.get("_delete"):
			task_schedule.require_reschedule()
			if name and task_schedule.has_work(name):
				frappe.throw(_("Work is recorded against this task; mark it Skipped instead."), frappe.ValidationError)
			if name:
				progress.refuse_if_logged(name)
			for r in plan.tasks:
				if r.name == name:
					task_schedule._drop_ref(plan, r.protocol_ref)
			plan.tasks = [r for r in plan.tasks if r.name != name]
			continue
		vals = {k: t.get(k) for k in _TASK_EDITABLE if k in t}
		if name:
			row = next((r for r in plan.tasks if r.name == name), None)
			if not row:
				frappe.throw(_("Task {0} not found on this plan").format(name), frappe.ValidationError)
			if past_tasks.is_past(row):
				if past_tasks.changed(row, {**row.as_dict(), **vals}):
					past_tasks.refuse_if_past(row)
				continue  # sent back unchanged: nothing to do
			if "due_date" in vals and str(vals["due_date"] or "") != str(row.get("due_date") or ""):
				task_schedule.require_reschedule()
				if not row.get("original_due_date"):
					vals["original_due_date"] = row.get("due_date")
			if any(k in vals and vals[k] != row.get(k) for k in ("unit", "operation", "due_date")):
				vals.update(_task_rules({**row.as_dict(), **vals}, override_reason, exclude_task=row.name))
			if "supervisor" in vals and (vals["supervisor"] or None) != row.supervisor:
				vals["supervisor_from_plan"] = 0  # a manager's own choice, so the supervisor plan leaves it alone
			changed = any(
				k in vals and (flt(vals[k]) != flt(row.get(k)) if k == "planned_qty" else (vals[k] or None) != (row.get(k) or None))
				for k in task_approval.REAWAIT_FIELDS
			)
			row.update(vals)
			if reawait and changed and not row.awaiting_approval:
				row.awaiting_approval = 1  # a forwarded task an assistant changed goes back to the manager
				row.forwarded_by = None
				row.forwarded_on = None
		else:
			if vals.get("operation") and not vals.get("uom"):
				vals["uom"] = frappe.db.get_value("Field Operation", vals["operation"], "work_uom")
			vals.update(_task_rules(vals, override_reason))
			plan.append("tasks", {**vals, "status": "Open"})
	for i, r in enumerate(plan.tasks, 1):
		r.idx = i
	plan.save()
	return {"name": plan.name}


@frappe.whitelist(methods=["POST"])
@run
def forward_plan_tasks(plan, tasks=None, confirm_other_team=0):
	_need("Production Work Plan", "write")
	return task_approval.forward(plan, as_dict(tasks) or None, confirm_other_team)


@frappe.whitelist()
@run
def awaiting_tasks(crop=None, all_teams=0):
	_need("Production Work Plan", "read")
	return task_approval.awaiting_tasks(crop or None, all_teams)


@frappe.whitelist(methods=["POST"])
@run
def move_plan_task(plan, task, new_date, override_reason=None):
	_need("Production Work Plan", "write")
	return task_schedule.move_task(plan, task, new_date, override_reason)


@frappe.whitelist(methods=["POST"])
@run
def postpone_plan_task(plan, task, new_date, reason, override_reason=None):
	_need("Production Work Plan", "write")
	return task_schedule.postpone_task(plan, task, new_date, reason, override_reason)


@frappe.whitelist(methods=["POST"])
@run
def delete_plan_task(plan, task, reason):
	_need("Production Work Plan", "write")
	return task_schedule.delete_task(plan, task, reason)


@frappe.whitelist(methods=["POST"])
@run
def get_supervisor_options(crop=None, current=None):
	"""Active Production Supervisors for a supervisor dropdown: [{name (Employee id), employee_name, user, image,
	phone, farm, active, status}], narrowed to `crop` when given; `current` (an Employee id) is added when
	it is an old value the picker must still show."""
	_need("Production Supervisor")
	return supervisors.supervisor_options(crop or None, [current] if current else ())


@frappe.whitelist(methods=["POST"])
@run
def get_supervisor_plan(crop, farm, year, week):
	"""The week's supervisor <-> block assignment: blocks, candidate supervisors, this and last week's rows."""
	_need("Production Supervisor Assignment")
	return supervisors.get_week(crop, _farm(farm), int(year), int(week))


@frappe.whitelist(methods=["POST"])
@run
def save_supervisor_plan(crop, farm, year, week, assignments=None):
	"""Replace the week's assignments ([{unit, supervisor, category}], category blank = overseer, order = sharing order); plan tasks of those blocks follow. Managers only."""
	_need("Production Supervisor Assignment", "write")
	res = supervisors.save_week(crop, _farm(farm), int(year), int(week), as_dict(assignments) or [])
	return {**supervisors.get_week(crop, _farm(farm), int(year), int(week)), **res}


@frappe.whitelist(methods=["POST"])
@run
def copy_supervisor_plan(crop, farm, year, week):
	"""Copy last week's assignments into an empty week. Managers only."""
	_need("Production Supervisor Assignment", "write")
	res = supervisors.copy_week(crop, _farm(farm), int(year), int(week))
	return {**supervisors.get_week(crop, _farm(farm), int(year), int(week)), **res}


@frappe.whitelist(methods=["POST"])
@run
def generate_plan_week(crop, farm, year, week):
	_need("Production Work Plan", "create")
	plan = plans.get_or_create_plan(crop, _farm(farm), int(year), int(week))
	res = plans.generate_week_detail(plan.name)
	return {"name": plan.name, "created": res["created"], "skipped": res["skipped"], "past_week": res["past_week"]}


@frappe.whitelist(methods=["POST"])
@run
def log_task_progress(plan, task, notes=None, qty=None, log_date=None, files=None):
	"""A progress log (notes, quantity done today, uploaded file URLs) on a task. Any number a day."""
	return progress.log_progress(plan, task, notes=notes, qty=qty, log_date=log_date or None, files=as_dict(files))


@frappe.whitelist(methods=["POST"])
@run
def list_task_progress(plan, task):
	"""A task's progress logs, newest first."""
	return progress.list_progress(plan, task)


@frappe.whitelist(methods=["POST"])
@run
def record_task_work(plan, task, status, entries=None, note="", work_date=None, override_reason=None):
	_need("Production Work Plan", "write")
	entries = as_dict(entries) or []
	if entries:
		_need("Casual Labour Work", "create")
	res = work.record_task_work(plan, task, status, entries, note or "", work_date or None,
		override_reason=override_reason or None)
	return res


# -- casual labourers ------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def list_casual_labourers():
	_need("Casual Labour Work")
	return {"people": labourers.pickable_people()}


@frappe.whitelist(methods=["POST"])
@run
def casual_labourer_summary(crop, from_date=None, to_date=None, group_by="employee"):
	_need("Casual Labour Work")
	return analytics.casual_labourer_summary(crop, from_date, to_date, group_by)


# -- costs, deviations, forecast ---------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def block_costs(crop, from_date=None, to_date=None):
	_need("Production Unit")
	return analytics.block_costs(crop, from_date, to_date)


@frappe.whitelist(methods=["POST"])
@run
def block_links(crop):
	_need("Production Unit")
	return {"rows": blockcost.links(crop)}


@frappe.whitelist(methods=["POST"])
@run
def deviations(crop, from_date=None, to_date=None):
	_need("Production Work Plan")
	return analytics.deviations(crop, from_date, to_date)


@frappe.whitelist(methods=["POST"])
@run
def forecast_summary(crop, from_date=None, to_date=None, farm=None, block=None):
	"""Forecast against harvest and commitments; `farm` and `block` narrow the forecast and harvest figures."""
	_need("Crop Forecast")
	return {**analytics.forecast_summary(crop, from_date, to_date, farm or None, block or None), "bands": bands.get_bands()}


@frappe.whitelist()
@run
def get_bands():
	"""{band_set: [{label, metric, min, max, severity}]}: the colour thresholds every page uses.
	A row covers min <= value < max; max null means no upper limit."""
	_need("Upande Production Settings")
	return bands.get_bands()


@frappe.whitelist(methods=["POST"])
@run
def save_bands(rows):
	"""Replace all band rows (Production Manager)."""
	_need("Upande Production Settings", "write")
	if not is_manager():
		frappe.throw(_("Only a Production Manager can change bands."), frappe.PermissionError)
	bands.save_bands(as_dict(rows) if not isinstance(rows, list) else rows)
	return bands.get_bands()


# -- records -----------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
@run
def list_samples(crop, unit=None):
	_need("Yield Sample")
	filters = {"crop": crop}
	if unit:
		filters["unit"] = unit
	else:
		filters = unit_filter(filters)
	return {"rows": frappe.get_all("Yield Sample", filters=filters, fields=["*"], order_by="sample_date desc", limit=500)}


@frappe.whitelist(methods=["POST"])
@run
def save_sample(data):
	return {"name": _save("Yield Sample", data, protected=("est_unit_yield",)).name}


@frappe.whitelist(methods=["POST"])
@run
def save_harvest(data):
	return {"name": _save("Production Harvest", data, protected=("value",)).name}


@frappe.whitelist(methods=["POST"])
@run
def list_harvests(crop, from_date=None, to_date=None):
	_need("Production Harvest")
	frm, to = analytics._range(from_date, to_date)
	return {
		"rows": frappe.get_all(
			"Production Harvest",
			filters=unit_filter({"crop": crop, "harvest_date": ("between", [frm, to])}),
			fields=["*"],
			order_by="harvest_date desc",
			limit=1000,
		)
	}


@frappe.whitelist(methods=["POST"])
@run
def list_commitments(crop):
	_need("Buyer Commitment")
	return {
		"rows": frappe.get_all(
			"Buyer Commitment", filters={"crop": crop}, fields=["*"], order_by="week_start desc", limit=1000
		)
	}


@frappe.whitelist(methods=["POST"])
@run
def save_commitment(data):
	return {"name": _save("Buyer Commitment", data).name}


@frappe.whitelist(methods=["POST"])
@run
def list_operations(crop):
	_need("Field Operation")
	rows = frappe.get_all("Field Operation", filters={"crop": crop}, fields=["*"], order_by="operation_name asc")
	narrowed = operation_crops.crops_by_operation([r.name for r in rows])
	for r in rows:
		r["field_crops"] = narrowed.get(r.name, [])  # empty: every crop in the group
	return {"rows": rows}


@frappe.whitelist(methods=["POST"])
@run
def save_operation(data):
	data = dict(as_dict(data) or {})
	if "field_crops" in data:  # a plain list of crop names from the app, as list_operations sends it
		data["field_crops"] = [c if isinstance(c, dict) else {"field_crop": c} for c in (data["field_crops"] or [])]
	return {"name": _save("Field Operation", data).name}


@frappe.whitelist(methods=["POST"])
@run
def list_protocols(crop):
	_need("Production Protocol")
	rows = frappe.get_all("Production Protocol", filters={"crop": crop, "version_status": "Active"}, fields=["*"], order_by="protocol_name asc")
	for r in rows:
		for table, doctype, fields in (
			("key_activities", "Production Protocol Key Activity", ["name", "operation", "week", "later_cycle_week", "repeats", "planned_qty",
				"description"]),
			("cultural_activities", "Production Protocol Cultural Activity", ["name", "operation", "schedule", "interval_weeks", "times_per_week",
				"establishment_period_weeks", "pre_harvest_interval_days", "occurrences", "later_cycle_timing",
				"later_cycle_establishment_weeks", "later_cycle_occurrences", "planned_qty", "description"]),
		):
			r[table] = frappe.get_all(doctype, filters={"parent": r.name, "parenttype": "Production Protocol", "parentfield": table},
				fields=fields, order_by="idx asc")
	return {"rows": rows}
