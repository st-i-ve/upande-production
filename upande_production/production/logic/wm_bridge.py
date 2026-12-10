"""Production sends its plan tasks to Work Management and reads back what Work Management did with them.

Only when labour is connected to Work Management (WM; labour.connected(): a manager chose "Connect", WM is
installed and has work_management.inbound). Production does two things and no more:

    send   a plan's tasks, on the plan's save (and on a manager's forward), through WM's
           inbound.receive_tasks, tagged as Production: source_app "Production", source_doctype "Work Plan",
           source_name the plan, source_row the task row. WM makes each one a Draft planner through its own
           submit action, so its rules apply as for a plan typed in WM. From Draft on, everything is WM's:
           its users submit, approve, assign the crew, record and approve the actuals and pay, on its screens
           and its app. Sending a row again is safe (WM answers unchanged / updated / refused).
    read   inbound.task_status: the planner's state, fulfilled quantity, confirmed quantity and person-days, and
           what WM paid. Read on page load and on a light schedule; the state and quantities are kept on the task
           row (production's own fields), money is never stored.

A task removed from a plan takes its planner with it only while that planner is still a Draft no crew was
assigned to; otherwise the plan says so and WM's users close it there. Nothing here moves a WM record along
its steps, writes WM's activities or touches its actuals.

Nothing here imports work_management at module load: the hooks are harmless when WM is not installed.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from upande_production.production.logic import labour, settings
from upande_production.production.logic.weeks import iso_week_bounds

PLANNER = "Work Management Planner"
ASSIGNER = "Work Management Assigner"
ACTUALS = "Work Management Actuals"
CLW = "Casual Labour Work"
TAG = "Work Management: "
SOURCE_APP = "Production"
SOURCE_DOCTYPE = "Work Plan"
# the only planner state production may still delete (when a task leaves its plan)
DROPPABLE = ("Draft",)
DELIVERED = ("created", "updated", "unchanged")
# answers that need no resend while the row does not change (a refusal stands until the task changes)
SETTLED = (*DELIVERED, "refused")
# statuses WM may answer with on receive_tasks
STATUSES = ("created", "updated", "unchanged", "refused", "error")


class WMError(frappe.ValidationError):
	"""Production cannot say what Work Management needs for a task (a setup gap)."""


def active() -> bool:
	return labour.connected()


def _inbound(fn):
	return frappe.get_attr(f"{labour.INBOUND}.{fn}")


# -- mapping ------------------------------------------------------------------------------------------------


def warehouse_for(unit) -> str:
	wh = frappe.db.get_value("Production Unit", unit, "warehouse")
	if not wh:
		raise WMError(_("Production Unit {0} has no warehouse. Work Management plans against a block "
			"(warehouse): set the unit's warehouse first.").format(unit))
	return wh


def farm_for(plan_farm=None, unit=None) -> str:
	farm = plan_farm or (unit and frappe.db.get_value("Production Unit", unit, "farm"))
	if not farm:
		raise WMError(_("No farm for {0}: set the plan's or the unit's farm.").format(unit or _("this work")))
	return farm


def farm_projects() -> dict:
	"""{farm: project} from the farms table on Work Management Settings."""
	if not frappe.db.exists("DocType", "WM Farm"):
		return {}
	return {r.farm: r.project for r in frappe.get_all("WM Farm",
		filters={"parenttype": "Work Management Settings"}, fields=["farm", "project"]) if r.farm and r.project}


def task_for(operation, farm) -> str:
	"""The WM activity (ERPNext Task) for an operation: Field Operation.wm_task, else the Task of the operation's
	name under the farm's WM project (remembered on the operation). Read only: WM's activities are made and
	priced in WM."""
	op = frappe.db.get_value("Field Operation", operation, ["operation_name", "crop", "wm_task"], as_dict=True)
	if not op:
		raise WMError(_("No such operation {0}.").format(operation))
	if op.wm_task and frappe.db.exists("Task", op.wm_task):
		return op.wm_task
	project = farm_projects().get(farm)
	task = None
	if project:
		for subject in (op.operation_name, f"{op.operation_name} ({op.crop})"):
			task = frappe.db.get_value("Task", {"project": project, "subject": subject})
			if task and not frappe.db.exists("Field Operation", {"wm_task": task, "name": ("!=", operation)}):
				break
			task = None
	if not task:
		raise WMError(_("Operation {0} has no Work Management activity. Create it in Work Management (under farm "
			"{1}'s project) or set the operation's Work Management activity.").format(op.operation_name, farm))
	frappe.db.set_value("Field Operation", operation, "wm_task", task, update_modified=False)
	return task


def requested_by(plan, row) -> str | None:
	"""Who asked for the work: the task's supervisor's user, else whoever made the plan."""
	user = row.get("supervisor") and frappe.db.get_value("Employee", row.supervisor, "user_id")
	return user or plan.get("owner") or None


# -- pure ---------------------------------------------------------------------------------------------------


def task_payload(plan_name, row_name, farm, block, task, qty, start, end, by=None) -> dict:
	"""One task as receive_tasks takes it. Pure."""
	out = {"source_doctype": SOURCE_DOCTYPE, "source_name": plan_name, "source_row": row_name, "farm": farm,
		"block": block, "task": task, "quantity": flt(qty), "from_date": str(start), "to_date": str(end)}
	if by:
		out["requested_by"] = by
	return out


def row_update(result) -> dict:
	"""What one receive_tasks result writes on its task row. Pure. A planner WM named is kept; an error or a
	refusal keeps the planner the row already had (the caller leaves wm_planner out when none is named)."""
	status = str((result or {}).get("status") or "error")
	if status not in STATUSES:
		status = "error"
	out = {"wm_delivery_status": status, "wm_delivery_message": (result or {}).get("message") or None}
	if result and result.get("planner"):
		out["wm_planner"] = result["planner"]
	if result and result.get("workflow_state"):
		out["wm_state"] = result["workflow_state"]
	return out


def is_legacy(row) -> bool:
	"""A planner the earlier bridge raised (no delivery on record): WM does not know it came from production, so
	sending the row would raise a second planner. Left alone; it is changed in WM."""
	return bool(row.get("wm_planner")) and not row.get("wm_delivery_status")


def needs_delivery(prev, row, forced=False) -> bool:
	"""Whether a plan save sends this row. Pure: rows with no quantity, unit or operation never go; legacy
	planners never go; otherwise new or changed rows go, and so do rows that never got through (or were forced).
	A refused row goes again only once it changes."""
	if flt(row.get("planned_qty")) <= 0 or not row.get("unit") or not row.get("operation"):
		return False
	if cint(row.get("past_planned")):  # past its planned date: a read-only record, never sent
		return False
	if is_legacy(row):
		return False
	if forced or row.get("wm_delivery_status") not in SETTLED:
		return True
	if not prev:
		return True
	return (any(prev.get(k) != row.get(k) for k in ("unit", "operation"))
		or flt(prev.get("planned_qty")) != flt(row.get("planned_qty")))


def status_update(t) -> dict:
	"""What one task_status entry writes on its task row (state and quantities; no money). Pure."""
	confirmed = t.get("confirmed") or {}
	state = t.get("workflow_state")
	if t.get("close_state"):
		state = f"{state} ({t['close_state']})" if state else t["close_state"]
	return {"wm_planner": t.get("planner"), "wm_state": state, "wm_fulfilled_qty": flt(t.get("fulfilled_qty")),
		"wm_confirmed_qty": flt(confirmed.get("quantity")), "wm_person_days": cint(confirmed.get("person_days"))}


def with_wm_qty(done, pending, row) -> tuple:
	"""Done and pending quantity of a task: production's own approved and pending work plus what WM confirmed and
	what it has recorded but not confirmed yet. Pure."""
	confirmed, fulfilled = flt(row.get("wm_confirmed_qty")), flt(row.get("wm_fulfilled_qty"))
	return flt(done) + confirmed, flt(pending) + max(fulfilled - confirmed, 0)


# -- send ---------------------------------------------------------------------------------------------------


def _set_row(row, **values):
	"""Write on a Work Plan Task row without saving its plan (we are inside its on_update)."""
	for k, v in values.items():
		row.set(k, v)
	frappe.db.set_value("Work Plan Task", row.name, values, update_modified=False)


def _clean_notes(notes):
	"""Drop the earlier bridge's notes from rule_notes (delivery has its own fields now)."""
	kept = [ln for ln in (notes or "").split("\n") if ln and not ln.startswith(TAG)]
	return "\n".join(kept) or None


def payload_for(plan, row) -> dict:
	farm = farm_for(plan.farm, row.unit)
	start, end = iso_week_bounds(plan.plan_year, plan.plan_week)
	return task_payload(plan.name, row.name, farm, warehouse_for(row.unit), task_for(row.operation, farm),
		row.planned_qty, start, end, requested_by(plan, row))


def deliver(plan, rows) -> list:
	"""Send rows of a plan to WM in one receive_tasks call and record each answer on its row. A setup gap or a
	refusal becomes the row's message, never a failed plan save. Returns the results."""
	payloads, results = [], {}
	for row in rows:
		try:
			payloads.append(payload_for(plan, row))
		except WMError as e:
			frappe.clear_last_message()
			results[row.name] = {"status": "error", "message": str(e)}
	if payloads:
		sp = "wm_" + frappe.generate_hash(length=8)
		frappe.db.savepoint(sp)
		try:
			out = _inbound("receive_tasks")(SOURCE_APP, payloads) or {}
			for r in out.get("results") or []:
				results[r.get("source_row")] = r
		except Exception as e:
			frappe.db.rollback(save_point=sp)
			frappe.clear_last_message()
			if not isinstance(e, (frappe.ValidationError, frappe.PermissionError)):
				frappe.log_error(title="upande_production: sending tasks to Work Management")
			for p in payloads:
				results[p["source_row"]] = {"status": "error", "message": str(e) or e.__class__.__name__}
	for row in rows:
		res = results.get(row.name) or {"status": "error", "message": _("Work Management did not answer for this task.")}
		values = row_update(res)
		notes = _clean_notes(row.rule_notes)
		if notes != (row.rule_notes or None):
			values["rule_notes"] = notes
		_set_row(row, **values)
	return [results.get(r.name) for r in rows]


def drop_planner(plan, name):
	"""A task left the plan: delete its planner while it is still a Draft with no crew assigned; otherwise say so
	on the plan (WM's users close or cancel it there)."""
	state = frappe.db.get_value(PLANNER, name, "workflow_state")
	if not state:
		return
	if state in DROPPABLE and not frappe.db.exists(ASSIGNER, {"planner_request": name}):
		frappe.delete_doc(PLANNER, name, ignore_permissions=True, force=True)
		return
	plan.add_comment("Info", _("A task was removed from this plan, but Work Management planner {0} is {1}. Close "
		"or cancel it in Work Management.").format(name, state))


def on_plan_update(doc, method=None):
	"""doc_events: Production Work Plan.on_update. New and changed tasks are sent (and ones that never got
	through); tasks removed from the plan drop their planner while it is a Draft."""
	if not active() or doc.flags.get("wm_skip"):
		return
	before = doc.get_doc_before_save()
	old = {r.name: r for r in (before.tasks if before else [])}
	forced = doc.flags.get("wm_force_sync") or ()
	todo = [r for r in doc.tasks
		if not r.get("awaiting_approval")  # the manager's forward sends it
		and needs_delivery(old.get(r.name), r, r.name in forced)]
	if todo:
		deliver(doc, todo)
	current = {r.name for r in doc.tasks}
	for name, prev in old.items():
		if name not in current and prev.wm_planner:
			drop_planner(doc, prev.wm_planner)


def on_plan_trash(doc, method=None):
	if not active():
		return
	for row in doc.tasks:
		if row.wm_planner:
			drop_planner(doc, row.wm_planner)


def send_plan(plan_name) -> dict:
	"""Send every task of a plan that was never sent or whose sending failed. A manager's retry."""
	if not active():
		frappe.throw(_("Labour is not connected to Work Management."), frappe.ValidationError)
	doc = frappe.get_doc("Production Work Plan", plan_name)
	# a row compared with itself is unchanged: only rows not sent yet, or whose sending failed, go
	todo = [r for r in doc.tasks if not r.get("awaiting_approval") and needs_delivery(r, r)]
	results = deliver(doc, todo) if todo else []
	return {"sent": len(todo), "results": results}


# -- read back ----------------------------------------------------------------------------------------------


def read_status(plan_names) -> dict:
	"""{task row name: task_status entry} for the plans' delivered tasks. Read only."""
	plan_names = [p for p in dict.fromkeys(plan_names or []) if p]
	if not plan_names or not active():
		return {}
	out = _inbound("task_status")(SOURCE_APP, [{"source_doctype": SOURCE_DOCTYPE, "source_name": p}
		for p in plan_names]) or {}
	return {t.get("source_row"): t for t in out.get("tasks") or [] if t.get("source_row")}


def refresh_plans(plan_names) -> dict:
	"""Read WM's state for the plans' delivered tasks and keep it on their rows (state, quantities, person-days),
	with each task's done / pending quantity and deviation. Writes production's rows only. Returns the entries."""
	from upande_production.production.logic.deviation import task_deviation
	from upande_production.production.logic.work import pending_qty, submitted_qty

	found = read_status(plan_names)
	if not found:
		return {}
	tol = settings.get_tolerance_days()
	now = now_datetime()
	rows = frappe.get_all("Work Plan Task", filters={"name": ("in", list(found)), "parenttype": "Production Work Plan"},
		fields=["name", "parent", "status", "due_date", "completed_at", "planned_qty", "postpone_count", "wm_state",
			"wm_fulfilled_qty", "wm_confirmed_qty", "wm_person_days", "done_qty", "pending_qty"])
	for r in rows:
		values = status_update(found[r.name])
		done, pending = with_wm_qty(submitted_qty(r.parent, r.name), pending_qty(r.parent, r.name), values)
		values.update(done_qty=done, pending_qty=pending)
		values["deviation"] = task_deviation(r.status, r.due_date, r.completed_at, r.planned_qty, done, tol) or (
			"Late" if r.postpone_count else "")
		changed = {k: v for k, v in values.items() if r.get(k) != v}
		if changed:
			changed["wm_synced_on"] = now
			frappe.db.set_value("Work Plan Task", r.name, changed, update_modified=False)
	return found


def plan_status(plan_names, show_pay=None) -> dict:
	"""For the plan and labour pages: {task row: {planner, state, quantity, fulfilled_qty, confirmed:{quantity,
	person_days, amount?}, paid:{person_days, amount?}}}. Refreshes the rows on the way; money only for viewers
	who may see pay. Never raises: an unreadable WM gives {}."""
	if show_pay is None:
		show_pay = settings.can_see_pay()
	try:
		found = refresh_plans(plan_names)
	except Exception:
		frappe.log_error(title="upande_production: reading Work Management task status")
		return {}
	out = {}
	for row, t in found.items():
		confirmed, paid = dict(t.get("confirmed") or {}), dict(t.get("paid") or {})
		if not show_pay:
			confirmed.pop("amount", None)
			paid.pop("amount", None)
		out[row] = {"planner": t.get("planner"), "state": status_update(t)["wm_state"],
			"quantity": flt(t.get("quantity")), "fulfilled_qty": flt(t.get("fulfilled_qty")),
			"confirmed": confirmed, "paid": paid, "team_leader": t.get("team_leader")}
	return out


def scheduled_refresh():
	"""Light schedule: read back the plans of this week and the last two that have delivered tasks."""
	if not active():
		return
	since = frappe.utils.add_days(frappe.utils.today(), -21)
	plans = frappe.get_all("Production Work Plan", filters={"week_end": (">=", since)}, pluck="name")
	plans = [p for p in plans if frappe.db.exists("Work Plan Task", {"parent": p, "wm_delivery_status": ("in", DELIVERED)})]
	try:
		refresh_plans(plans)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()
		frappe.log_error(title="upande_production: Work Management read-back")


def person_day_rows(units, frm, to) -> list:
	"""[{unit, operation, day, person_days}]: person-days WM confirmed on plan tasks of these units due in the
	range, as last read back (production's own rows; WM is not called). Labour recorded in WM has no Casual
	Labour Work, so this is how it counts beside production's own approved work."""
	if not units:
		return []
	return frappe.db.sql("""select t.unit, t.operation, ifnull(t.due_date, p.week_start) day, t.wm_person_days person_days
		from `tabWork Plan Task` t join `tabProduction Work Plan` p on p.name = t.parent
		where t.parenttype = 'Production Work Plan' and t.unit in %(u)s and ifnull(t.wm_person_days, 0) > 0
		and ifnull(t.due_date, p.week_start) between %(f)s and %(t)s""", {"u": tuple(units), "f": frm, "t": to},
		as_dict=True)


def person_days_by(units, frm, to, key) -> dict:
	"""person_day_rows summed by key(row)."""
	out = {}
	for r in person_day_rows(units, frm, to):
		k = key(r)
		out[k] = out.get(k, 0) + cint(r.person_days)
	return out


# -- for UpandeCNP only -----------------------------------------------------------------------------------------
# The crop nutrition plug-in still raises its own planners through WM's planner screen action with these helpers.
# Production itself no longer calls them; they go once UpandeCNP sends through work_management.inbound too.

PLANNER_EDITABLE = ("Draft", "Rejected", "Pending Approval")
ENDPOINTS = {"planner": "work_management.api.planner.wm_planner"}


def project_for(farm) -> str:
	project = farm_projects().get(farm)
	if not project:
		raise WMError(TAG + _("Farm {0} has no project in Work Management Settings (Farms table). Add one so its "
			"activities can be found.").format(farm))
	return project


def call(screen, action, **params) -> frappe._dict:
	"""Run one WM screen action in-process (UpandeCNP's planner submit). form_dict and ignore_permissions are put
	back afterwards."""
	fn = frappe.get_attr(ENDPOINTS[screen])
	saved_form, saved_ip = frappe.local.form_dict, frappe.flags.ignore_permissions
	frappe.local.form_dict = frappe._dict(
		{"action": action, **{k: v for k, v in params.items() if v is not None and v != ""}})
	try:
		out = fn() or {}
	finally:
		frappe.local.form_dict = saved_form
		frappe.flags.ignore_permissions = saved_ip
	return frappe._dict(out)


def stage_role(key):
	try:
		from work_management.api.config import get_config

		return next((r.get("role") for r in get_config()["stage_rows"] if r["key"] == key), None)
	except Exception:
		return None


def may(key) -> bool:
	roles = frappe.get_roles()
	return "System Manager" in roles or stage_role(key) in roles


# -- legacy ---------------------------------------------------------------------------------------------------


def wm_row_of(name) -> str | None:
	"""The WM actuals the earlier bridge put a work row on, while that record still exists (such a row is
	decided in WM, not here)."""
	actuals = frappe.db.get_value(CLW, name, "wm_actuals")
	return actuals if actuals and labour.wm_installed() and frappe.db.exists(ACTUALS, actuals) else None


# -- setup check ----------------------------------------------------------------------------------------------


def gaps() -> dict:
	"""What production cannot yet say for WM: farms with no WM project (so their activities cannot be found),
	units with no warehouse (WM's block), operations with no WM activity. A dry check: nothing is written."""
	installed = labour.wm_installed()
	units = frappe.get_all("Production Unit", filters={"is_group": 0, "status": ("!=", "Retired")},
		fields=["name", "unit_name", "farm", "warehouse"])
	projects = farm_projects() if installed else {}
	farms = sorted({u.farm for u in units if u.farm})
	ops = frappe.get_all("Field Operation", fields=["name", "operation_name", "crop", "wm_task"], order_by="operation_name")
	tasks = set(frappe.get_all("Task", filters={"name": ("in", [o.wm_task for o in ops if o.wm_task])}, pluck="name")) \
		if installed and any(o.wm_task for o in ops) else set()
	subjects = set()
	if installed and projects:
		subjects = set(frappe.get_all("Task", filters={"project": ("in", list(set(projects.values())))}, pluck="subject"))
	missing_ops = [{"name": o.name, "operation_name": o.operation_name, "crop": o.crop} for o in ops
		if not (o.wm_task in tasks or o.operation_name in subjects or f"{o.operation_name} ({o.crop})" in subjects)]
	return {
		"farms_mapped": [{"farm": f, "project": p} for f, p in sorted(projects.items())],
		"farms_unmapped": [f for f in farms if f not in projects],
		"units_without_warehouse": [{"unit": u.name, "unit_name": u.unit_name, "farm": u.farm}
			for u in units if not u.warehouse],
		"operations_without_task": missing_ops,
	}


def status() -> dict:
	"""The connection and, where WM is installed, the setup gaps."""
	out = labour.state()
	if out["wm_installed"]:
		out.update(gaps())
	return out
