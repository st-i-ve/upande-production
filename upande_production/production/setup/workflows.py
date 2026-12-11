"""The approval workflows a site needs, made from code after install and on every migrate (they used to be
fixtures and patches).

Each workflow is created only when the site has none of that name, so a site that already runs one (from the
old fixture, from upande_agriculture, or edited by hand) keeps it exactly as it is. A role the site does not
have (Farm Manager on a site without it) is left out of the states and transitions rather than failing.
"""

import frappe

USER, MANAGER, FARM_MANAGER = "Agriculture User", "Agriculture Manager", "Farm Manager"

# name -> (doctype, state field, states [(state, edit role)], transitions [(state, action, next, role, condition)])
WORKFLOWS = {
	"Planting Calendar Approval": (
		"Planting Calendar",
		"workflow_state",
		[
			("Draft", USER), ("Draft", MANAGER), ("Draft", FARM_MANAGER),
			("Pending Approval", USER), ("Pending Approval", MANAGER), ("Pending Approval", FARM_MANAGER),
			("Approved", FARM_MANAGER), ("Approved", MANAGER),
			("Planted", USER), ("Uprooted", USER),
			("Cancelled", FARM_MANAGER), ("Cancelled", MANAGER),
		],
		[
			("Draft", "Submit for Approval", "Pending Approval", USER, None),
			("Draft", "Submit for Approval", "Pending Approval", MANAGER, None),
			("Pending Approval", "Approve", "Approved", MANAGER, None),
			("Pending Approval", "Reject", "Draft", MANAGER, None),
			("Approved", "Mark Planted", "Planted", USER, None),
			("Approved", "Mark Planted", "Planted", MANAGER, None),
			("Planted", "Mark Uprooted", "Uprooted", USER, None),
			("Planted", "Mark Uprooted", "Uprooted", MANAGER, None),
			("Approved", "Cancel Planting", "Cancelled", MANAGER, None),
		],
	),
	"Crop Protocol Approval": (
		"Crop Protocol",
		"custom_sf_protocol_status",
		[("Draft", USER), ("Draft", MANAGER), ("Pending Approval", MANAGER), ("Approved", MANAGER)],
		[
			("Draft", "Submit for Approval", "Pending Approval", USER, "doc.custom_is_summer_flower"),
			("Draft", "Submit for Approval", "Pending Approval", MANAGER, "doc.custom_is_summer_flower"),
			("Pending Approval", "Approve", "Approved", MANAGER, "doc.custom_is_summer_flower"),
			("Pending Approval", "Reject", "Draft", MANAGER, "doc.custom_is_summer_flower"),
			("Approved", "Revise", "Draft", USER, "doc.custom_is_summer_flower"),
			("Approved", "Revise", "Draft", MANAGER, "doc.custom_is_summer_flower"),
		],
	),
}


def _ensure_masters(states, actions):
	for state in states:
		if not frappe.db.exists("Workflow State", state):
			frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": state}).insert(ignore_permissions=True)
	for action in actions:
		if not frappe.db.exists("Workflow Action Master", action):
			frappe.get_doc({"doctype": "Workflow Action Master", "workflow_action_name": action}).insert(
				ignore_permissions=True
			)


def ensure_workflow(name: str) -> bool:
	"""Create the named workflow when the site has none of that name. Returns True when it was made."""
	from upande_production.production.logic import coexistence

	doctype, state_field, states, transitions = WORKFLOWS[name]
	if frappe.db.exists("Workflow", name) or not frappe.db.exists("DocType", doctype):
		return False
	if coexistence.coexisting() and coexistence.legacy_owns(doctype):
		return False  # the old app's doctype: its workflows are its own until the take-over
	if not frappe.get_meta(doctype).has_field(state_field) and state_field != "workflow_state":
		return False  # the state field is a custom field that is not on this site
	has_role = lambda role: frappe.db.exists("Role", role)  # noqa: E731
	_ensure_masters({s for s, _r in states}, {a for _s, a, _n, _r, _c in transitions})
	frappe.get_doc({
		"doctype": "Workflow",
		"workflow_name": name,
		"document_type": doctype,
		"workflow_state_field": state_field,
		"is_active": 1,
		"send_email_alert": 0,
		"states": [{"state": s, "doc_status": "0", "allow_edit": r} for s, r in states if has_role(r)],
		"transitions": [
			{"state": s, "action": a, "next_state": n, "allowed": r, "condition": c, "allow_self_approval": 1}
			for s, a, n, r, c in transitions if has_role(r)
		],
	}).insert(ignore_permissions=True)
	return True


def ensure_all():
	from upande_production import plan_workflow
	from upande_production.crop_production.doctype.production_plan_form.production_plan_form import APPROVAL_WORKFLOW

	from upande_production.production.logic import coexistence

	made = [name for name in WORKFLOWS if ensure_workflow(name)]
	# the plan workflow: made when missing, its missing states / transitions added (never replaced). Not on the old
	# app's Production Plan Form while coexisting (it is not submittable there).
	if coexistence.coexisting() and coexistence.legacy_owns(plan_workflow.DOCTYPE):
		return made
	if plan_workflow.ensure():
		made.append(APPROVAL_WORKFLOW)
	return made
