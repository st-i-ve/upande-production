"""Take over from upande_agriculture and upande_summer_flowers: the end of coexistence (production/logic/coexistence.py).

Run once, by a System Manager, while BOTH old apps are still installed: Upande Production Settings > "Take over from
the old apps", or in the System Console:

    from upande_production.production.logic import takeover; takeover.run()

It is the install-time take-over production would have done without coexistence, in the same order:

1. ownership: the DocTypes, Reports, Workspaces, Sidebars, custom fields and property setters production ships move
   out of the old apps' modules (take_over_from_upande_agriculture, take_over_from_upande_summer_flowers, plus any
   other DocType production ships still in an old module), the post-harvest doctypes become custom
   (move_out_post_harvest_doctypes). Ownership only: no row is touched, no table dropped.
2. definitions: production's JSON for those doctypes, then its customisation files and fixtures (frappe's own sync for
   the app; tables keep their rows, a column production's JSON lacks stays in the table).
3. the install patches that were held back while coexisting (install.DEFERRED_PATCHES): the old desk scripts on
   Crop Cycle / Crop Protocol go, Field Activity becomes Field Operation, flower protocols link to the production
   sections ...
4. what after_sync does on the shared doctypes: the shared custom fields and form connections, the approval
   workflows, the protocol merge, the form tours, the permissions (only added).

Idempotent: a second run finds nothing to move and the patches find nothing to do. After it, uninstall the old apps
(go-live runbook, "Coexistence"); their uninstall finds nothing of production's in their modules.

after_migrate finishes a take-over by itself when an old app was uninstalled without it (before_app_uninstall moved
the ownership; the definitions and the held-back patches follow on the next migrate): finish_if_needed().
"""

import frappe

from upande_production.production.logic import coexistence

DONE_KEY = "upande_production_taken_over_on"
COEXISTED_KEY = "upande_production_coexisted"


def mark_coexisting():
	"""Remember that this site installed production beside the old apps (install.before_install)."""
	frappe.db.set_default(COEXISTED_KEY, 1)


def _flip_ownership() -> dict:
	from upande_production.patches import move_out_post_harvest_doctypes as post_harvest
	from upande_production.patches import take_over_from_upande_agriculture as agri
	from upande_production.patches import take_over_from_upande_summer_flowers as sf
	from upande_production.production.setup import ownership

	out = {}
	agri.take_over(commit=False)
	out["summer_flowers"] = {k: v for k, v in sf.take_over(commit=False, verbose=False).items() if v}
	# anything production ships that an old module still holds (the agriculture list is explicit)
	shipped = ownership.shipped()["DocType"]
	legacy_mods = coexistence.legacy_modules(coexistence.LEGACY_APPS)
	rest = {dt: shipped[dt] for dt in frappe.get_all("DocType", filters={"name": ("in", list(shipped)),
		"module": ("in", legacy_mods)}, pluck="name")}
	out["other"] = agri._flip("DocType", rest, old_modules=tuple(legacy_mods), extra={"custom": 0})
	out["post_harvest"] = post_harvest.move_out(commit=False)
	return out


def _sync_definitions():
	from frappe.model.sync import sync_for
	from frappe.modules.utils import sync_customizations
	from frappe.utils.fixtures import sync_fixtures

	sync_for(coexistence.APP)
	sync_customizations(coexistence.APP)
	sync_fixtures(coexistence.APP)


def _after_sync_steps():
	from upande_production import install
	from upande_production.production.setup import shared_fields, workflows
	from upande_production.summer_flowers import protocol_merge, tours

	shared_fields.ensure_all()
	# all of them: the take-overs and the post-harvest move find nothing left, the others do their work
	for path in install.DEFERRED_PATCHES:
		frappe.get_attr(path + ".execute")()
	workflows.ensure_all()
	protocol_merge.after_migrate()
	tours.sync_form_tours()
	install.setup_permissions_and_workflows()


def run(commit: bool = True) -> dict:
	"""Take over now (see the module). Returns what moved."""
	report = {"legacy_apps": list(coexistence.legacy_apps()), "was_coexisting": coexistence.coexisting(),
		"legacy_owned_before": coexistence.legacy_owned()}
	report["ownership"] = _flip_ownership()
	frappe.db.commit()
	coexistence.clear()
	frappe.clear_cache()
	_sync_definitions()
	frappe.clear_cache()
	_after_sync_steps()
	coexistence.clear()
	report["legacy_owned_after"] = coexistence.legacy_owned()
	frappe.db.set_default(DONE_KEY, frappe.utils.now())
	if commit:
		frappe.db.commit()
	frappe.clear_cache()
	return report


JOB_ID = "upande_production_take_over"


@frappe.whitelist(methods=["POST"])
def take_over_now() -> dict:
	"""Upande Production Settings > Take over from the old apps (System Manager). Queued on the long queue (the
	doctype imports outlast a web request); one at a time."""
	frappe.only_for("System Manager")
	if not coexistence.legacy_apps():
		frappe.throw(frappe._("Neither upande_agriculture nor upande_summer_flowers is installed: nothing to take "
			"over. A migrate finishes an interrupted take-over."))
	frappe.enqueue("upande_production.production.logic.takeover.run", queue="long", timeout=3600,
		job_id=JOB_ID, deduplicate=True, enqueue_after_commit=True)
	return {"queued": True, "legacy_owned": coexistence.legacy_owned()}


def finish_if_needed() -> bool:
	"""after_migrate: an old app was uninstalled without the take-over (or one ran half-way). Finish it once no old
	app is coexisting. True when it ran."""
	if coexistence.coexisting():
		return False
	if not frappe.db.get_default(COEXISTED_KEY) or frappe.db.get_default(DONE_KEY):
		return False
	run()
	return True
