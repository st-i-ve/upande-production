"""Crop Protocol Version: workflow_state follows version_status on the approved rows. Idempotent.

Every version on a site that ran the retired version workflow (Margin Par: all of them) carries workflow_state
"Draft", also the Active and Superseded ones. version_status is the truth; the stale state only misled reports
and filters (and, before CropProtocolVersion.sync_status stopped it, demoted the version on its next save).

Held back while coexisting: the versions are upande_summer_flowers' records until the take-over runs it.
"""

import frappe

STATES = ("Active", "Superseded")


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("align_protocol_version_workflow_state"):  # beside upande_summer_flowers: the take-over runs it
		return
	if not frappe.db.table_exists("Crop Protocol Version") or not frappe.db.has_column(
		"Crop Protocol Version", "workflow_state"
	):
		return
	stale = frappe.get_all("Crop Protocol Version", filters={"version_status": ("in", STATES),
		"workflow_state": ("is", "set")}, fields=["name", "version_status", "workflow_state"])
	stale = [r for r in stale if r.workflow_state != r.version_status]
	if not stale:
		return
	# workflow_state is a Link to Workflow State: the states must exist for the next save's link check
	from upande_production.production.setup.workflows import _ensure_masters

	_ensure_masters({r.version_status for r in stale}, set())
	for r in stale:
		frappe.db.set_value("Crop Protocol Version", r.name, "workflow_state", r.version_status,
			update_modified=False)
	print(f"align_protocol_version_workflow_state: {len(stale)} version(s) aligned")
