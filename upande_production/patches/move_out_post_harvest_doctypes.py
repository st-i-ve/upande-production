"""Production stops owning the post-harvest doctypes: Bucket Reuse Anomaly, Scan Location Mapping (+ Items).

They belong to the post-harvest (packhouse) app, which is not on every site. Production no longer ships their
definitions, so a plain migrate would delete them as orphans. Before the doctype sync this patch makes each one a
custom doctype in a custom "Post Harvest" module: Frappe keeps a custom doctype without code, the table and every
row stay, and uninstalling production does not touch them (the module is not production's). The post-harvest app
adopts them when it is installed (docs/post-harvest-handover.md: flip the module to the app and custom back to 0).

Guarded and idempotent: a doctype that is missing, already moved, or owned by any other module (the post-harvest
app's) is left alone. Never drops a table or deletes a row. Runs before the model sync (patches.txt) and from
before_install (install.py), after the take-over patches.
"""

import frappe

MODULE = "Post Harvest"
DOCTYPES = ("Bucket Reuse Anomaly", "Scan Location Mapping", "Scan Location Mapping Items")
#: Who may have owned them before: this app, or the apps it took them over from.
FROM_MODULES = ("Crop Production", "Upande Agriculture", "Upande Propagation")
#: A custom module is filed under frappe (as the desk does), never under production: an app's uninstall drops the
#: tables of every doctype in its modules.
MODULE_APP = "frappe"


def ensure_module() -> str:
	if not frappe.db.exists("Module Def", MODULE):
		frappe.get_doc({"doctype": "Module Def", "module_name": MODULE, "app_name": MODULE_APP, "custom": 1}).insert(
			ignore_permissions=True, ignore_if_duplicate=True)
	return MODULE


def move_out(commit: bool = True) -> list[str]:
	"""Make each post-harvest doctype production still owns custom, in the "Post Harvest" module. Returns those moved."""
	if not frappe.db.has_table("DocType"):
		return []
	moved = []
	for dt in DOCTYPES:
		row = frappe.db.get_value("DocType", dt, ["module", "custom"], as_dict=True)
		if not row or row.module not in FROM_MODULES:
			continue
		ensure_module()
		frappe.db.set_value("DocType", dt, {"module": MODULE, "custom": 1}, update_modified=False)
		moved.append(dt)
	if moved:
		frappe.clear_cache()
	if commit:
		frappe.db.commit()
	return moved


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("move_out_post_harvest_doctypes"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	move_out()
