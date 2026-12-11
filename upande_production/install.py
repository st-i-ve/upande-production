"""Install and migrate hooks.

`frappe.installer.install_app` runs before_install, THEN sync_for (the JSON doctype import), marks every
patches.txt entry as done without running it (set_all_patches_as_completed), runs after_install, and only
then syncs fixtures and customisations and runs after_sync. So:

* before_install runs the patches an install needs before the doctype import. On a site that already
  carries Crop Cycle, Crop Protocol and the rest under upande_agriculture, the take-over flips them to this
  app's module first, so the import adopts the existing tables and every record survives. The leftover
  Crop Cycle / Crop Protocol scripts are removed in the same pass. Both are no-ops on a clean site.
* after_sync makes what a fresh site needs and no fixture can carry (the fields this app puts on shared
  doctypes, the approval workflows, the default KPI bands). It runs after fixtures and customisations, so
  roles and the Crop Protocol state field exist by then.
* after_migrate keeps the shared fields in step (a field pointing at another app's doctype appears once
  that app is installed and the site migrated).
* both make the standard unit types that are missing and mark an unambiguous primary type once
  (production/setup/unit_types.py; no longer a fixture, which a migrate would re-import over a site's flags).
* both run the crop properties setup (production/setup/crop_properties.py): it copies today's section flags
  onto the crops and fills each section's crop table, only where values are unset, so it is safe on every
  migrate. A failure there is logged and never stops the install or migrate. Then the sampling setup
  (production/setup/sampling.py: the generic starting sampling types, made once, and each dry matter crop's
  sampling row from its dry_matter_method), logged the same way. Then the role table
  (production/setup/role_sections.py) is seeded once.

* before_install also takes over what upande_summer_flowers owned (take_over_from_upande_summer_flowers) and notes
  the site's DocPerm rows of the doctypes it already has; after_sync runs the patches that need this app's
  doctypes (AFTER_SYNC_PATCHES: the Field Activity merge, retire_crop_type, the flower protocol links), grants
  those DocPerm rows back, then both after_sync and after_migrate grant the roles this app needs ADDITIVELY and
  make / complete the approval workflows (setup_permissions_and_workflows). No permission row is ever removed.
* before_app_uninstall: uninstalling upande_summer_flowers or upande_agriculture runs the take-over first.

Coexistence (production/logic/coexistence.py): installed on a site where upande_agriculture / upande_summer_flowers
still own Crop Cycle, Crop Protocol, Planting Calendar ..., before_install first puts the sync guard in place
(coexistence_sync.install: production's JSON, fixtures and customisation files never import over the old apps'
records) and then takes NOTHING over: the DEFERRED_PATCHES (the take-overs, the post-harvest move, the script
removal, the data patches on the old records) are skipped here and in after_sync, as are the shared custom fields,
the workflows on the old doctypes, the protocol merge and the form tours. production/logic/takeover.py runs all of it
when a System Manager takes over; after_migrate finishes it if an old app was uninstalled first.

Nothing here creates client records: no companies, farms, sections, varieties, warehouses or users.
Returning None, never False: False from before_install would abort the install.
"""

import frappe

# patches.txt entries a fresh install-app must run itself (set_all_patches_as_completed skips them)
INSTALL_PATCHES = (
	"upande_production.patches.take_over_from_upande_agriculture",
	"upande_production.patches.take_over_from_upande_summer_flowers",
	# the post-harvest doctypes stay custom in "Post Harvest" (data kept), never production's
	"upande_production.patches.move_out_post_harvest_doctypes",
	"upande_production.patches.remove_unowned_crop_scripts",
	"upande_production.patches.merge_field_activity_into_field_operation",
	"upande_production.patches.retire_crop_type",
	"upande_production.patches.link_flower_protocols_to_production",
	"upande_production.patches.cycle_type_season",  # a no-op on a fresh site (nothing to set); kept for the contract
	"upande_production.patches.harvest_containers",  # a no-op on a fresh site (no crate / bucket crops yet)
	"upande_production.patches.forecast_method_defaults",  # a no-op on a fresh site (no crops yet)
	"upande_production.patches.lock_manual_forecasts",  # a no-op on a fresh site (no forecasts yet)
	"upande_production.patches.harvest_batch_entry_mode",  # a no-op on a fresh site (no harvest batches yet)
	"upande_production.patches.cycle_crop_groups",  # a no-op on a fresh site (no cycles yet)
	"upande_production.patches.production_supervisor_follow_employee_rename",  # a no-op on a fresh site
	"upande_production.patches.retire_avocado_doctypes",  # a no-op on a fresh site (no avocado module)
	"upande_production.patches.silage_cycle_field_crop",  # a no-op on a fresh site (no silage cycles yet)
	"upande_production.patches.section_label_unit_types",  # a no-op on a fresh site (standard words only)
	"upande_production.patches.align_protocol_version_workflow_state",  # a no-op on a fresh site (no versions)
	"upande_production.patches.losses_onto_ways",  # a no-op on a fresh site (no protocol-wide losses)
	# greenhouse convergence, phase 1 (copy): no-ops on a fresh site (no Blocks, Crop Cycles or Crop Protocols)
	"upande_production.patches.flower_crop_groups",
	"upande_production.patches.greenhouse_units",
	"upande_production.patches.copy_crop_protocols",
	"upande_production.patches.copy_flower_cycles",
	"upande_production.patches.crews_to_production_teams",  # a no-op on a fresh site (no crews yet)
)
# ... of which these need this app's doctypes (Field Operation, Production Section): after_sync runs them.
AFTER_SYNC_PATCHES = INSTALL_PATCHES[4:]
# Held back while production coexists with upande_agriculture / upande_summer_flowers (production/logic/coexistence.py):
# they move the old apps' ownership, delete their desk scripts or write to their records. The take-over
# (production/logic/takeover.py) runs them. The rest only touch production's own doctypes and run as usual.
DEFERRED_PATCHES = (
	"upande_production.patches.take_over_from_upande_agriculture",
	"upande_production.patches.take_over_from_upande_summer_flowers",
	"upande_production.patches.move_out_post_harvest_doctypes",
	"upande_production.patches.remove_unowned_crop_scripts",
	"upande_production.patches.merge_field_activity_into_field_operation",
	"upande_production.patches.retire_crop_type",
	"upande_production.patches.link_flower_protocols_to_production",
	"upande_production.patches.align_protocol_version_workflow_state",
	"upande_production.patches.losses_onto_ways",
)


def patches_to_run(paths, coexisting: bool) -> list[str]:
	"""`paths` without the DEFERRED_PATCHES while coexisting (pure)."""
	return [p for p in paths if not (coexisting and p in DEFERRED_PATCHES)]


def _coexisting() -> bool:
	from upande_production.production.logic import coexistence

	return coexistence.coexisting()


def before_install():
	from upande_production.production.logic import coexistence_sync, takeover

	from upande_production.production.logic import coexistence

	preserve_site_perms()
	# beside the old apps: guard the sync that follows, take nothing over (production/logic/coexistence_sync.py)
	if coexistence_sync.install() and coexistence.coexisting():
		takeover.mark_coexisting()
		print(f"upande_production: installed beside {', '.join(coexistence.legacy_apps())}: coexisting, nothing "
			"taken over. Take over from Upande Production Settings when ready (go-live runbook, Coexistence).")
	for path in patches_to_run(INSTALL_PATCHES, coexistence.coexisting()):
		if path not in AFTER_SYNC_PATCHES:
			frappe.get_attr(path + ".execute")()


def ensure_shared_fields():
	from upande_production.production.setup import budget_fields, shared_fields, silage_fields, stock_entry_fields

	shared_fields.ensure_all()
	stock_entry_fields.ensure_stock_entry_fields()
	silage_fields.ensure_silage_fields()
	budget_fields.ensure_budget_fields()


def after_sync():
	from upande_production.production.logic import coexistence_hooks
	from upande_production.production.setup import bands, workflows

	ensure_shared_fields()
	run_after_sync_patches()
	workflows.ensure_all()
	bands.run(commit=False)
	# both skipped while coexisting: upande_summer_flowers runs its own
	coexistence_hooks.protocol_merge_after_migrate()
	coexistence_hooks.sync_form_tours()
	setup_unit_types()
	setup_crop_properties()
	setup_permissions_and_workflows()


def after_migrate():
	from upande_production.production.logic import takeover
	from upande_production.production.setup import shared_fields

	# an old app uninstalled without the take-over: finish it (a no-op on every other migrate)
	takeover.finish_if_needed()
	shared_fields.ensure_all()
	setup_unit_types()
	setup_crop_properties()
	setup_labour_connection()
	setup_permissions_and_workflows()


def setup_labour_connection():
	"""A pre-opt-in labour mode becomes Built-in or Work Management (production/logic/labour.py). Idempotent;
	logged, never raised."""
	frappe.db.savepoint("upande_labour_connection")
	try:
		from upande_production.production.logic import labour

		labour.settle_legacy()
	except Exception:
		frappe.db.rollback(save_point="upande_labour_connection")
		frappe.log_error(title="upande_production: labour connection setup")


def setup_unit_types():
	"""The standard unit types (missing ones only) and the primary flag (production/setup/unit_types.py).
	Logged, never raised: install and migrate go on."""
	frappe.db.savepoint("upande_unit_types")
	try:
		from upande_production.production.setup import unit_types

		unit_types.run(commit=False)
	except Exception:
		frappe.db.rollback(save_point="upande_unit_types")
		frappe.log_error(title="upande_production: unit types setup")


def setup_crop_properties():
	"""Copy section flags onto crops (idempotent). Logged, never raised: install and migrate go on."""
	# a savepoint, so a failure undoes only this step and keeps what the earlier steps wrote
	frappe.db.savepoint("upande_crop_properties")
	try:
		from upande_production.production.setup import crop_properties

		crop_properties.run(commit=False)
	except Exception:
		frappe.db.rollback(save_point="upande_crop_properties")
		frappe.log_error(title="upande_production: crop properties setup")
	# then the sampling types (made once) and each dry matter crop's sampling row, which read the properties
	frappe.db.savepoint("upande_sampling")
	try:
		from upande_production.production.setup import sampling

		sampling.run(commit=False)
	except Exception:
		frappe.db.rollback(save_point="upande_sampling")
		frappe.log_error(title="upande_production: sampling setup")
	# then the role table, which reads the properties just set up
	frappe.db.savepoint("upande_role_sections")
	try:
		from upande_production.production.setup import role_sections

		role_sections.run(commit=False)
	except Exception:
		frappe.db.rollback(save_point="upande_role_sections")
		frappe.log_error(title="upande_production: role sections setup")


def preserve_site_perms():
	"""install-app imports this app's DocTypes with reset_permissions: note the DocPerm rows of those the site
	already has (Crop Cycle, Greenhouse ... from upande_agriculture), for after_sync to grant back."""
	from upande_production.production.setup import ownership, permissions

	frappe.flags.upande_production_perms = permissions.snapshot(ownership.shipped()["DocType"])


def run_after_sync_patches():
	"""The patches.txt entries that need this app's doctypes: install-app marks them done without running them.
	While coexisting the DEFERRED_PATCHES among them wait for the take-over."""
	for path in patches_to_run(AFTER_SYNC_PATCHES, _coexisting()):
		frappe.get_attr(path + ".execute")()


def setup_permissions_and_workflows():
	"""Additive role grants (production/setup/permissions.py) and the approval workflows: made when missing, the
	plan workflow's missing states and transitions added (plan_workflow.ensure). Logged, never raised."""
	frappe.db.savepoint("upande_perms_workflows")
	try:
		from upande_production.production.setup import permissions, workflows

		permissions.restore(frappe.flags.pop("upande_production_perms", None) or {})
		permissions.ensure_all()
		workflows.ensure_all()
	except Exception:
		frappe.db.rollback(save_point="upande_perms_workflows")
		frappe.log_error(title="upande_production: permissions and workflows setup")


def before_app_uninstall(app_name):
	"""Before upande_summer_flowers or upande_agriculture is uninstalled, make sure nothing this app ships is
	still in their modules (the uninstall deletes every record of those modules and drops their tables). Not
	committed here: a dry run rolls back, a real uninstall commits it with the removal. Ownership only: after an
	uninstall that skipped the take-over, the next migrate finishes it (takeover.finish_if_needed)."""
	if app_name == "upande_summer_flowers":
		from upande_production.patches import take_over_from_upande_summer_flowers as sf

		sf.take_over(commit=False)
	elif app_name == "upande_agriculture":
		from upande_production.patches import move_out_post_harvest_doctypes as post_harvest
		from upande_production.patches import take_over_from_upande_agriculture as agri

		agri.take_over(commit=False)
		post_harvest.move_out(commit=False)  # its bucket / scan-mapping doctypes: kept as custom, not dropped
