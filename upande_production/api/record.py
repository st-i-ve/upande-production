"""One record, as the app's own modal needs it.

The flower pages used to send a click on a row to the ERPNext desk form. The React app now opens its
own modal instead, and this module is what that modal talks to:

  record(doctype, name)  the document, the form's layout (tabs, sections, labelled fields, child tables),
                         what the user may do with it, its workflow transitions, its operations (the buttons
                         the desk form had) and the records related to it
  act(doctype, name, action, args)  one of those operations

Saving is not here: the modal sends the whole document, `modified` included, to `frappe.client.save`, so the
framework's own conflict check ("someone else changed this") applies unchanged. Workflow transitions go to
`frappe.model.workflow.apply_workflow`.

Everything is permission-checked by the framework (`frappe.has_permission`, `doc.check_permission`,
field-level read levels). Only the doctypes in RECORD_DOCTYPES can be asked for, and an operation can only be
one registered below; the controllers keep doing their own role and state checks, so the modal cannot do
anything the desk form would refuse.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

# The doctypes the flower pages open in the modal.
RECORD_DOCTYPES = (
	"Crop Protocol", "Crop Protocol Version", "Planting Calendar", "Crop Cycle", "Block", "Bed", "Greenhouse",
	"Bed Work Order", "Block Change Request", "Stock Entry", "Production Plan Form", "Cut Stage",
	# a harvest (entered or scanned): the Record harvest dialog's list opens it here
	"Harvest Batch",
)

# Production's own records in that list; the others belong to upande_agriculture / upande_summer_flowers on a site
# where production still coexists with them (production/logic/coexistence.py): the modal shows those read-only,
# without operations or workflow actions, until the take-over (the old app's screens edit them meanwhile).
OWN_DOCTYPES = ("Harvest Batch", "Stock Entry")

LAYOUT = ("Section Break", "Column Break", "Tab Break")
# What never travels: the form's buttons, images and HTML (the desk fills those with JS).
SKIP = ("Button", "Image", "Fold", "Heading")


def _guard():
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in."), frappe.PermissionError)


def record_doctypes():
	"""The doctypes the modal may open: production's own, plus what installed plug-in apps add through their
	hooks.py `production_record_doctypes` (e.g. UpandeCNP's programmes and applications). frappe.get_hooks
	reads installed apps only."""
	return set(RECORD_DOCTYPES) | {d for d in (frappe.get_hooks("production_record_doctypes") or []) if isinstance(d, str)}


def _check_doctype(doctype):
	if doctype not in record_doctypes():
		frappe.throw(_("{0} is not opened from here."), frappe.PermissionError)
	if not frappe.db.exists("DocType", doctype):
		frappe.throw(_("{0} is not installed on this site.").format(doctype))


# ---------------------------------------------------------------------------------------------- field meta

def _field(df, doc=None):
	out = {
		"fieldname": df.fieldname,
		"label": _(df.label) if df.label else None,
		"fieldtype": df.fieldtype,
		"options": df.options if isinstance(df.options, str) else None,
		"reqd": cint(df.reqd),
		"read_only": cint(df.read_only),
		"hidden": cint(df.hidden),
		"depends_on": df.depends_on or None,
		"mandatory_depends_on": df.mandatory_depends_on or None,
		"read_only_depends_on": df.read_only_depends_on or None,
		"description": _(df.description) if df.description else None,
		"precision": df.precision or None,
		"in_list_view": cint(df.in_list_view),
		"columns": cint(df.columns),
		"collapsible": cint(df.collapsible),
		"permlevel": cint(df.permlevel),
		"default": df.default,
	}
	if df.fieldtype == "Select":
		out["choices"] = [o for o in (df.options or "").split("\n")]
	if doc is not None and df.fieldtype not in LAYOUT:
		# A field above level 0 is editable only to a user with write at that level.
		if cint(df.permlevel) and not doc.has_permlevel_access_to(df.fieldname, df, "write"):
			out["read_only"] = 1
	return out


def _meta_payload(doc):
	meta = frappe.get_meta(doc.doctype)
	fields = [_field(df, doc) for df in meta.fields if df.fieldtype not in SKIP]
	tables = {}
	for df in meta.get_table_fields():
		cm = frappe.get_meta(df.options)
		tables[df.fieldname] = {
			"doctype": df.options,
			"fields": [_field(c, None) for c in cm.fields if c.fieldtype not in LAYOUT + SKIP],
		}
	return {
		"title_field": meta.title_field,
		"is_submittable": cint(meta.is_submittable),
		"fields": fields,
		"tables": tables,
	}


def _titles(doc, meta):
	"""{"Item::110402": "Carzan St"}: what to show for a Link value (an item's name, a titled doctype's title)."""
	wanted = set()
	for f in meta["fields"]:
		if f["fieldtype"] == "Link" and f["options"] and doc.get(f["fieldname"]):
			wanted.add((f["options"], doc.get(f["fieldname"])))
	for tname, t in meta["tables"].items():
		links = [c for c in t["fields"] if c["fieldtype"] == "Link" and c["options"]]
		for row in doc.get(tname) or []:
			for c in links:
				if row.get(c["fieldname"]):
					wanted.add((c["options"], row.get(c["fieldname"])))
	out = {}
	for dt, name in list(wanted)[:600]:
		title = _link_title(dt, name)
		if title and title != name:
			out[f"{dt}::{name}"] = title
	return out


def _link_title(dt, name):
	try:
		if dt == "Item":
			return frappe.get_cached_value("Item", name, "item_name")
		m = frappe.get_meta(dt)
		tf = m.title_field
		if tf and (m.show_title_field_in_link or dt in record_doctypes()):
			return frappe.get_cached_value(dt, name, tf)
	except Exception:
		pass
	return None


def _perms(doc):
	return {p: bool(doc.has_permission(p)) for p in ("read", "write", "create", "delete", "submit", "cancel")}


def _workflow(doc):
	"""{state_field, state, transitions[{action, next_state}]} for a workflow-driven doctype, else None."""
	from frappe.model.workflow import get_transitions, get_workflow_name

	wf_name = get_workflow_name(doc.doctype)
	if not wf_name:
		return None
	field = frappe.db.get_value("Workflow", wf_name, "workflow_state_field")
	state = doc.get(field)
	try:
		transitions = [{"action": t.action, "next_state": t.next_state} for t in get_transitions(doc)] if state else []
	except Exception:
		transitions = []
	# The same action can be listed twice (one per role): show it once.
	seen, uniq = set(), []
	for t in transitions:
		if t["action"] not in seen:
			seen.add(t["action"])
			uniq.append(t)
	return {"name": wf_name, "state_field": field, "state": state, "transitions": uniq}


# ---------------------------------------------------------------------------------------------- operations

class Op:
	"""One button: what it is called, when it shows, what it asks for, and what it runs."""

	def __init__(self, key, label, run, when=None, fields=None, tone="default", confirm=None, perm="write",
	             about=None):
		self.key, self.label, self.run, self.when = key, label, run, when
		self.fields, self.tone, self.confirm, self.perm, self.about = fields or [], tone, confirm, perm, about

	def spec(self, doc):
		fields = self.fields(doc) if callable(self.fields) else self.fields
		return {"key": self.key, "label": self.label, "tone": self.tone, "confirm": self.confirm, "fields": fields,
		        "about": self.about}


def _p(fieldname, label, fieldtype="Data", reqd=0, default=None, options=None, description=None):
	return {"fieldname": fieldname, "label": label, "fieldtype": fieldtype, "reqd": reqd, "default": default,
	        "options": options, "description": description}


def _planning_installed():
	return "upande_crop_material_planning" in frappe.get_installed_apps() and frappe.db.exists(
		"DocType", "Production Projection")


def _sf(doc):
	return cint(doc.get("custom_is_summer_flower_cycle"))


def _arg(args, key, default=None):
	v = (args or {}).get(key)
	return default if v in (None, "") else v


def _op_calibrate(doc, a):
	if cint(_arg(a, "apply", 0)) and not doc.has_permission("write"):
		frappe.throw(_("You may not change this protocol."), frappe.PermissionError)
	# Planning is a separate app (production never imports it): reached by dotted path, only where installed.
	calibrate_variety = frappe.get_attr("upande_crop_material_planning.budget.calibrate_variety")
	return calibrate_variety(doc.get("variety_item") or doc.get("variety"), _arg(a, "greenhouse"),
	                         apply=cint(_arg(a, "apply", 0)))


def _op_end_cycle(doc, a):
	return {"message": _("Uprooting recorded."), "result": doc.end_cycle(_arg(a, "date", nowdate()), _arg(a, "reason"))}


def _unharvested_flushes(doc):
	rows = [r for r in (doc.get("custom_flush_schedule") or []) if not cint(r.get("is_harvested"))]
	return [{"value": str(cint(r.flush_number)), "label": _("Flush {0}").format(cint(r.flush_number))} for r in rows]


def _op_record_harvest(doc, a):
	return {"message": _("Harvest recorded."), "result": doc.record_harvest(
		cint(_arg(a, "flush_number")), cint(_arg(a, "actual_stems", 0)), _arg(a, "harvest_date"))}


def _op_uproot_cycle(doc, a):
	doc.cycle_end_date = getdate(_arg(a, "date", nowdate()))
	doc.status = "Ended"
	doc.save()
	return {"message": _("Uprooted. Regenerate the budget to stop production here.")}


def _op_uproot_beds(doc, a):
	doc.append("uproot_log", {"uproot_date": getdate(_arg(a, "date", nowdate())), "bed_range": _arg(a, "bed_range"),
	                          "plants": cint(_arg(a, "plants"))})
	doc.save()
	return {"message": _("Logged. {0} plants removed from {1}.").format(cint(_arg(a, "plants")), _arg(a, "bed_range"))}


def _op_generate_budget(doc, a):
	generate_budget = frappe.get_attr("upande_crop_material_planning.budget.generate_budget")
	r = generate_budget(doc.greenhouse, doc.variety, cint(_arg(a, "year", getdate(nowdate()).year)),
	                    overwrite_manual=cint(_arg(a, "overwrite_manual", 0)))
	return {"message": _("Budget built: {0} stems across {1} week(s), from {2} crop cycle(s).").format(
		cint(r.get("total_stems")), r.get("weeks_written"), r.get("cycles_used")), "result": r}


def _op_calendar_uproot_bed(doc, a):
	return {"message": _("Bed uprooted."), "result": doc.uproot_bed(_arg(a, "bed"), _arg(a, "date", nowdate()),
	                                                                _arg(a, "reason"))}


def _calendar_beds(doc):
	rows = [r for r in (doc.get("bed_allocation") or []) if r.get("bed_status") != "Uprooted"]
	return [{"value": r.bed, "label": r.bed} for r in rows]


def _op_dispatch(doc, a):
	from upande_production.summer_flowers.plant_issue import dispatch_to_block

	return {"message": _("The plants have been moved."), "result": dispatch_to_block(doc.name)}


def _op_issue(doc, a):
	from upande_production.summer_flowers.plant_issue import issue_plants

	return {"message": _("The plants have been taken out of stock."), "result": issue_plants(doc.name)}


def _op_cancel_harvest(doc, a):
	doc.cancel()
	return {"message": _("Harvest cancelled: its stock entry, harvest record and picker work drafts are reversed.")}


def _op_revise_area(doc, a):
	from upande_production.summer_flowers.block import revise_area

	return {"message": _("Area revision added."), "result": revise_area(
		doc.name, _arg(a, "effective_from", nowdate()), flt(_arg(a, "net_area_ha", 0)), _arg(a, "total_beds"),
		_arg(a, "reason"))}


def _m(method, message, *argnames):
	"""An operation that is just a whitelisted controller method, called with some of the prompt's values."""

	def run(doc, a):
		out = getattr(doc, method)(*[_arg(a, n) for n in argnames])
		return {"message": message, "result": out if isinstance(out, (str, int, float, dict, list)) else None}

	return run


def _bwo_progress(doc, a):
	out = doc.log_progress(flt(_arg(a, "beds_done", 0)), _arg(a, "work_date"), _arg(a, "workers"),
	                       _arg(a, "labour_hours"), _arg(a, "notes"))
	return {"message": out.get("summary") if isinstance(out, dict) else _("Progress recorded."), "result": out}


def _in(field, *values):
	return lambda d: d.get(field) in values


OPERATIONS = {
	"Harvest Batch": [
		Op("cancel_harvest", _("Cancel harvest"), _op_cancel_harvest, when=lambda d: d.docstatus == 1, perm="cancel",
		   tone="danger", confirm=_("Reverse this harvest's stock entry, harvest record and picker work drafts?")),
	],
	"Crop Protocol": [
		Op("calibrate", _("Calibrate from Actuals"), _op_calibrate, perm="read",
		   when=lambda d: _planning_installed() and frappe.has_permission("Production Projection", "read"),
		   fields=[_p("greenhouse", _("Greenhouse"), "Link", options="Warehouse",
		              description=_("Leave blank to read every house together.")),
		           _p("apply", _("Write the grade mix back"), "Check", default=0,
		              description=_("Yield figures are only ever reported; they need your eye."))],
		   about=_("Reads the harvest history and reports what it implies for this protocol.")),
	],
	"Crop Protocol Version": [
		Op("create_amendment", _("Amend (new draft)"), _m("create_amendment", _("A new draft version was made."),
		                                                  "change_reason", "effective_from"),
		   when=_in("version_status", "Active"),
		   fields=[_p("change_reason", _("Reason for the change"), "Small Text", reqd=1),
		           _p("effective_from", _("Effective from"), "Date")]),
	],
	"Crop Cycle": [
		Op("end_cycle", _("Record uprooting"), _op_end_cycle,
		   when=lambda d: _sf(d) and not d.get("custom_actual_uproot_date"),
		   fields=[_p("date", _("Uprooted on"), "Date", reqd=1, default=nowdate()),
		           _p("reason", _("Why it differs from plan"), "Small Text")]),
		Op("record_harvest", _("Record harvest"), _op_record_harvest,
		   when=lambda d: _sf(d) and bool(_unharvested_flushes(d)),
		   fields=lambda d: [_p("flush_number", _("Flush"), "Select", reqd=1, options=_unharvested_flushes(d)),
		                     _p("actual_stems", _("Stems cut"), "Int", reqd=1),
		                     _p("harvest_date", _("Cut on"), "Date", default=nowdate())]),
		Op("record_cuttings", _("Record cuttings taken"), _m("record_cuttings", _("Cuttings recorded."), "quantity",
		                                                      "taken_on"),
		   when=_sf, fields=[_p("quantity", _("Cuttings"), "Int", reqd=1), _p("taken_on", _("Taken on"), "Date",
		                                                                      default=nowdate())]),
		Op("submit_targets", _("Submit targets for validation"), _m("submit_targets_for_validation",
		                                                            _("Targets sent for validation.")),
		   when=lambda d: _sf(d) and bool(d.get("custom_weekly_targets"))
		   and d.get("custom_targets_status") not in ("Pending Validation", "Validated")),
		Op("validate_targets", _("Validate targets"), _m("validate_targets", _("Targets validated.")),
		   when=lambda d: _sf(d) and d.get("custom_targets_status") == "Pending Validation"),
		Op("reject_targets", _("Reject targets"), _m("reject_targets", _("Targets rejected."), "reason"), tone="danger",
		   when=lambda d: _sf(d) and d.get("custom_targets_status") == "Pending Validation",
		   fields=[_p("reason", _("Reason"), "Small Text", reqd=1)]),
		Op("approve_override", _("Approve protocol override"), _m("approve_protocol_override",
		                                                           _("Override approved.")),
		   when=lambda d: _sf(d) and cint(d.get("custom_has_protocol_override"))
		   and not d.get("custom_override_approved_by")),
		Op("approve_uproot_deviation", _("Approve uprooting deviation"), _m("approve_uproot_deviation",
		                                                                    _("Deviation approved.")),
		   when=lambda d: _sf(d) and bool(d.get("custom_uproot_deviation_reason"))
		   and not d.get("custom_uproot_approved_by")),
		Op("uproot", _("Uproot block"), _op_uproot_cycle, tone="danger",
		   when=lambda d: not _sf(d) and d.get("status") != "Ended",
		   fields=[_p("date", _("Uprooted on"), "Date", reqd=1, default=nowdate())]),
		Op("uproot_beds", _("Uproot beds"), _op_uproot_beds,
		   when=lambda d: not _sf(d) and d.get("status") != "Ended",
		   fields=[_p("date", _("Uprooted on"), "Date", reqd=1, default=nowdate()),
		           _p("bed_range", _("Beds"), "Data", reqd=1, description=_("e.g. 12-18, or 12-18.5 for a half bed.")),
		           _p("plants", _("Plants removed"), "Int", reqd=1)]),
		Op("generate_budget", _("Generate budget"), _op_generate_budget, perm="read",
		   when=lambda d: _planning_installed() and bool(d.get("greenhouse")) and bool(d.get("variety")),
		   fields=[_p("year", _("Budget year"), "Int", reqd=1, default=getdate(nowdate()).year),
		           _p("overwrite_manual", _("Overwrite locked and hand-edited weeks"), "Check", default=0)]),
	],
	"Planting Calendar": [
		Op("dispatch", _("Send plants from propagation"), _op_dispatch,
		   when=lambda d: d.docstatus != 2 and not d.get("stock_entry") and d.get("seedling_source") == "In-house Propagation"
		   and not d.get("dispatch_entry")),
		Op("issue", _("Issue plants from stock"), _op_issue,
		   when=lambda d: d.docstatus != 2 and not d.get("stock_entry") and bool(d.get("actual_planting_date"))),
		Op("create_cycle", _("Create crop cycle"), _m("create_crop_cycle", _("Crop cycle created.")),
		   when=lambda d: d.get("calendar_status") in ("Approved", "Planted") and not d.get("crop_cycle")),
		Op("uproot_bed", _("Uproot a bed early"), _op_calendar_uproot_bed, tone="danger",
		   when=lambda d: bool(_calendar_beds(d)),
		   fields=lambda d: [_p("bed", _("Bed"), "Select", reqd=1, options=_calendar_beds(d)),
		                     _p("date", _("Uprooted on"), "Date", reqd=1, default=nowdate()),
		                     _p("reason", _("Reason"), "Small Text", reqd=1)]),
	],
	"Block": [
		Op("revise_area", _("Revise net area"), _op_revise_area,
		   when=lambda d: cint(d.get("custom_is_summer_flower_block")) or d.meta.has_field("custom_area_history"),
		   fields=[_p("effective_from", _("Effective from"), "Date", reqd=1, default=nowdate()),
		           _p("net_area_ha", _("Net area (ha)"), "Float", reqd=1),
		           _p("total_beds", _("Total beds"), "Int"),
		           _p("reason", _("Reason"), "Small Text", reqd=1)],
		   about=_("Adds a dated net-area revision. Needs a Farm Manager.")),
	],
	"Bed Work Order": [
		Op("log_progress", _("Log progress"), _bwo_progress, when=_in("status", "Not Started", "In Progress"),
		   fields=[_p("beds_done", _("Beds done"), "Float", reqd=1, description=_("Fractions are fine: 2.5 beds.")),
		           _p("work_date", _("Date"), "Date", default=nowdate()), _p("workers", _("Workers"), "Int"),
		           _p("labour_hours", _("Labour hours"), "Float"), _p("notes", _("Notes"), "Small Text")]),
		Op("pause", _("Pause"), _m("pause", _("Job paused."), "reason"), when=_in("status", "Not Started", "In Progress"),
		   fields=[_p("reason", _("Reason"), "Small Text")]),
		Op("resume", _("Resume"), _m("resume", _("Job resumed.")), when=_in("status", "Paused")),
		Op("cancel_job", _("Cancel job"), _m("cancel_job", _("Job cancelled."), "reason"), tone="danger",
		   when=_in("status", "Not Started", "In Progress", "Paused"),
		   confirm=_("Cancel this job and hand back the plants it took off the cycle?"),
		   fields=[_p("reason", _("Reason"), "Small Text", reqd=1)]),
	],
	"Block Change Request": [
		Op("submit_for_approval", _("Submit for approval"), _m("submit_for_approval", _("Submitted for approval.")),
		   when=_in("status", "Draft", "Rejected")),
		Op("approve", _("Approve"), _m("approve", _("Approved.")), when=_in("status", "Pending Approval")),
		Op("reject", _("Reject"), _m("reject", _("Rejected."), "reason"), tone="danger",
		   when=_in("status", "Pending Approval"), fields=[_p("reason", _("Rejection reason"), "Small Text", reqd=1)]),
		Op("execute", _("Execute"), _m("execute", _("Block change executed.")), when=_in("status", "Approved"),
		   confirm=_("Create or resize the resulting blocks and retire the sources?")),
	],
}


def _operations(doc):
	out = []
	for op in OPERATIONS.get(doc.doctype, []):
		try:
			if op.when and not op.when(doc):
				continue
			if not doc.has_permission(op.perm):
				continue
			out.append(op.spec(doc))
		except Exception:
			continue
	return out


# ---------------------------------------------------------------------------------------------- related

def _related(doc):
	"""Records that belong with this one: shown in the modal as lists and counts, each openable in turn."""
	dt = doc.doctype
	rel = {}
	if dt == "Crop Protocol":
		if frappe.has_permission("Crop Protocol Version", "read"):
			rel["versions"] = frappe.get_list(
				"Crop Protocol Version", filters={"crop_protocol": doc.name},
				fields=["name", "version", "version_status", "workflow_state", "is_current", "effective_from"],
				order_by="version desc", limit_page_length=50)
		if frappe.has_permission("Crop Cycle", "read") and frappe.get_meta("Crop Cycle").has_field("crop_protocol"):
			cycles = frappe.get_list("Crop Cycle", filters={"crop_protocol": doc.name},
			                         fields=["name", "status", "farm"], order_by="modified desc", limit_page_length=0)
			by_status = {}
			for c in cycles:
				by_status[c.status or "Not set"] = by_status.get(c.status or "Not set", 0) + 1
			rel["cycles"] = {"count": len(cycles), "by_status": by_status, "rows": cycles[:20]}
	elif dt == "Crop Protocol Version":
		if doc.get("crop_protocol") and frappe.has_permission("Planting Calendar", "read"):
			rel["calendars"] = frappe.get_list(
				"Planting Calendar", filters={"crop_protocol_version": doc.name},
				fields=["name", "block", "calendar_status", "planting_date"], order_by="planting_date desc",
				limit_page_length=20)
	elif dt == "Block":
		meta = frappe.get_meta("Crop Cycle")
		if frappe.has_permission("Crop Cycle", "read") and meta.has_field("custom_block"):
			rel["cycles"] = {"rows": frappe.get_list(
				"Crop Cycle", filters={"custom_block": doc.name}, fields=["name", "status", "variety"],
				order_by="modified desc", limit_page_length=30)}
		if frappe.has_permission("Planting Calendar", "read"):
			rel["calendars"] = frappe.get_list(
				"Planting Calendar", filters={"block": doc.name},
				fields=["name", "variety", "calendar_status", "planting_date"], order_by="planting_date desc",
				limit_page_length=20)
	return rel


# ---------------------------------------------------------------------------------------------- endpoints

def read_only(doctype) -> bool:
	"""True while an old app runs this doctype (coexisting): the modal shows it and changes nothing."""
	if doctype in OWN_DOCTYPES:
		return False
	from upande_production.production.logic import coexistence

	return coexistence.coexisting()


def _refuse_while_coexisting(doctype):
	if read_only(doctype):
		frappe.throw(_("{0} is still run by the old app on this site: use its screens until production takes over.")
			.format(_(doctype)), title=_("Not yet taken over"))


@frappe.whitelist()
def record(doctype, name):
	"""The document and everything the modal needs to show and operate on it."""
	_guard()
	_check_doctype(doctype)
	if not name or name == "new":
		_refuse_while_coexisting(doctype)
		# a blank document with its defaults, for the modal to fill in; saving it (frappe.client.save) inserts it
		doc = frappe.new_doc(doctype)
		doc.check_permission("create")
	else:
		doc = frappe.get_doc(doctype, name)
		doc.check_permission("read")
		doc.apply_fieldlevel_read_permissions()
	meta = _meta_payload(doc)
	locked = read_only(doctype)
	perms = _perms(doc)
	workflow = None if doc.is_new() else _workflow(doc)
	if locked:
		perms = {p: (p == "read" and v) for p, v in perms.items()}
		if workflow:
			workflow["transitions"] = []
	return {
		"doctype": doctype,
		"name": doc.name,
		"doc": doc.as_dict(),
		"meta": meta,
		"titles": _titles(doc, meta),
		"perms": perms,
		"workflow": workflow,
		"operations": [] if doc.is_new() or locked else _operations(doc),
		"related": {} if doc.is_new() else _related(doc),
		"is_new": doc.is_new(),
		"read_only": locked,
	}


@frappe.whitelist(methods=["POST"])
def act(doctype, name, action, args=None):
	"""Run one registered operation on one record. The controller's own checks still apply."""
	_guard()
	_check_doctype(doctype)
	_refuse_while_coexisting(doctype)
	args = frappe.parse_json(args) if isinstance(args, str) else (args or {})
	op = next((o for o in OPERATIONS.get(doctype, []) if o.key == action), None)
	if not op:
		frappe.throw(_("{0} is not an operation on {1}.").format(action, doctype))
	doc = frappe.get_doc(doctype, name)
	doc.check_permission(op.perm)
	if op.when and not op.when(doc):
		frappe.throw(_("{0} is not available on this record right now.").format(op.label))
	for f in (op.fields(doc) if callable(op.fields) else op.fields):
		if f.get("reqd") and _arg(args, f["fieldname"]) is None:
			frappe.throw(_("{0} is required.").format(f["label"]))
	out = op.run(doc, args)
	if not isinstance(out, dict) or ("message" not in out and "result" not in out):
		out = {"result": out}
	out.setdefault("message", _("{0}: done.").format(op.label))
	out["action"] = action
	return out
