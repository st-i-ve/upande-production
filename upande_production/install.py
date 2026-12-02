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

Nothing here creates client records: no companies, farms, sections, varieties, warehouses or users.
Returning None, never False: False from before_install would abort the install.
"""

import frappe

# patches.txt entries a fresh install-app must run itself (set_all_patches_as_completed skips them)
INSTALL_PATCHES = (
	"upande_production.patches.take_over_from_upande_agriculture",
	"upande_production.patches.remove_unowned_crop_scripts",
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


def after_migrate():
	from upande_production.production.setup import shared_fields

	shared_fields.ensure_all()
