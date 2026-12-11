"""Remove leftover Client Scripts and Server Scripts on Crop Cycle / Crop Protocol that this app replaces.

Sites that ran upande_agriculture carry desk scripts, written by hand, that redo in the browser or on save what
this app's Crop Cycle and Crop Protocol controllers now do (dates, source and bay, derived protocol figures).
Left in place they fight the controllers. Only the exact names below go, and only when the script is on the
doctype named here and belongs to no app: its module is empty or a module no installed app ships. A script an
app owns, or one with another name, is never touched. Runs from before_install too (install-app skips
patches.txt), and is a no-op on a site without them.
"""

import frappe

CLIENT_SCRIPTS = {
	"Crop Cycle Automation": "Crop Cycle",
	"Crop Cycle - Source & Bay Manager": "Crop Cycle",
	"Updated Crop Cycle": "Crop Cycle",
}
SERVER_SCRIPTS = {
	"Crop Cycle date auto-fetch": "Crop Cycle",
	"crop_protocol_compute_derived": "Crop Protocol",
}


def app_modules() -> set[str]:
	modules = set()
	for app in frappe.get_installed_apps():
		try:
			modules.update(frappe.get_module_list(app))
		except Exception:
			continue
	return modules


def _remove(doctype: str, doctype_field: str, wanted: dict[str, str], owned: set[str]) -> list[str]:
	removed = []
	if not frappe.db.table_exists(doctype):
		return removed
	for name, target in wanted.items():
		row = frappe.db.get_value(doctype, name, ["name", "module", doctype_field], as_dict=True)
		if not row or row.get(doctype_field) != target:
			continue
		if row.module and row.module in owned:
			continue
		frappe.delete_doc(doctype, row.name, force=True, ignore_permissions=True)
		removed.append(name)
	return removed


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("remove_unowned_crop_scripts"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	owned = app_modules()
	removed = _remove("Client Script", "dt", CLIENT_SCRIPTS, owned)
	removed += _remove("Server Script", "reference_doctype", SERVER_SCRIPTS, owned)
	if removed:
		print(f"remove_unowned_crop_scripts: removed {removed}")
	return removed
