"""Crop Type goes where nothing needs it: Crop Protocol's crop_type is the form's Roses / Summer Flowers switch (a
Select) and what a protocol is about is its Production Section (summer_flowers/production_bridge.py).

Guarded, idempotent, never drops data:
* a no-op where there is no Crop Type DocType (a fresh site, Mutara);
* kept while an installed app still ships a Crop Type (upande_agriculture where it still runs, an older
  upande_propagation): that app owns its list;
* kept while any other field still links it;
* otherwise only the DocType row goes (the same as frappe's orphan clean-up on migrate); `tabCrop Type` and its
  rows stay in the database.
"""

import os

import frappe


def _shipped_by_installed_app() -> str | None:
	module = frappe.db.get_value("DocType", "Crop Type", "module")
	app = module and frappe.db.get_value("Module Def", module, "app_name")
	if not app or app not in frappe.get_installed_apps():
		return None
	try:
		path = frappe.get_module_path(module, "doctype", "crop_type", "crop_type.json")
	except Exception:
		return None
	return app if os.path.exists(path) else None


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("retire_crop_type"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	if not frappe.db.exists("DocType", "Crop Type"):
		return
	app = _shipped_by_installed_app()
	if app:
		print(f"Crop Type kept: {app} ships it")
		return
	linked = frappe.db.sql(
		"""select parent, fieldname from `tabDocField` where fieldtype = 'Link' and options = 'Crop Type'
		union all
		select dt, fieldname from `tabCustom Field` where fieldtype = 'Link' and options = 'Crop Type'"""
	)
	# a property setter may still type Crop Protocol.crop_type as a Link to it on an old site
	still = [(p, f) for p, f in linked if (p, f) != ("Crop Protocol", "crop_type")]
	if still:
		print(f"Crop Type kept: still linked from {still}")
		return
	frappe.delete_doc("DocType", "Crop Type", force=True, ignore_permissions=True, ignore_missing=True, for_reload=True)
	print("Crop Type retired (DocType row only; tabCrop Type kept)")
