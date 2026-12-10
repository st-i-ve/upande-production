"""Link what arrived after the take-over, on every migrate.

The take-over runs the linking patches once. Records that come in later -- a sync from the old site, a restore
of a backup taken before cutover, rows written straight to the tables -- still carry the old links: a Crop Field
Activity naming the old Field Activity "Planting" instead of its Field Operation, a protocol with no Production
Section, a way with no losses while its protocol still holds them, a version whose workflow_state reads Draft
though it is Active. The stress load of live's records showed exactly these (319 field-activity rows).

Link validation runs before any hook on save, so such a row is refused rather than repaired when someone opens
and saves it; the repair has to be done to the data. Each step here is one of those patches, idempotent (a
second run finds nothing left to move), and the whole is skipped while production coexists with the old apps,
which own the records until the take-over. A step that fails is logged and the migrate goes on.
"""

import frappe

STEPS = (
	"upande_production.patches.merge_field_activity_into_field_operation",
	"upande_production.patches.link_flower_protocols_to_production",
	"upande_production.patches.align_protocol_version_workflow_state",
	"upande_production.patches.losses_onto_ways",
)


def after_migrate():
	from upande_production.production.logic import coexistence

	if coexistence.coexisting():
		return
	for path in STEPS:
		step = path.rsplit(".", 1)[-1]
		frappe.db.savepoint("late_links")
		try:
			frappe.get_attr(path + ".execute")()
		except Exception:
			# Only this step's writes are undone; what earlier hooks did stands.
			frappe.db.rollback(save_point="late_links")
			frappe.log_error(title=f"late_links: {step} failed")
