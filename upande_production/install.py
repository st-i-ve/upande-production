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

Nothing here creates client records: no companies, farms, sections, varieties, warehouses or users.
Returning None, never False: False from before_install would abort the install.
"""

import frappe

# patches.txt entries a fresh install-app must run itself (set_all_patches_as_completed skips them)
INSTALL_PATCHES = (
	"upande_production.patches.take_over_from_upande_agriculture",
	"upande_production.patches.remove_unowned_crop_scripts",
	"upande_production.patches.cycle_type_season",  # a no-op on a fresh site (nothing to set); kept for the contract
	"upande_production.patches.harvest_containers",  # a no-op on a fresh site (no crate / bucket crops yet)
	"upande_production.patches.forecast_method_defaults",  # a no-op on a fresh site (no crops yet)
	"upande_production.patches.lock_manual_forecasts",  # a no-op on a fresh site (no forecasts yet)
)


def before_install():
	for path in INSTALL_PATCHES:
		frappe.get_attr(path + ".execute")()


def ensure_shared_fields():
	from upande_production.production.setup import shared_fields, silage_fields, stock_entry_fields

	shared_fields.ensure_all()
	stock_entry_fields.ensure_stock_entry_fields()
	silage_fields.ensure_silage_fields()


def after_sync():
	from upande_production.production.setup import bands, workflows
	from upande_production.summer_flowers import protocol_merge, tours

	ensure_shared_fields()
	workflows.ensure_all()
	bands.run(commit=False)
	protocol_merge.after_migrate()
	tours.sync_form_tours()
	setup_unit_types()
	setup_crop_properties()


def after_migrate():
	from upande_production.production.setup import shared_fields

	shared_fields.ensure_all()
	setup_unit_types()
	setup_crop_properties()
	setup_labour_connection()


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
