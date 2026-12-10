"""Take ownership of the field-execution doctypes that upande_agriculture used to ship.

On a site that ran upande_agriculture the rows already exist, with module "Upande Agriculture". Flip them to
this app's "Crop Production" module before the JSON sync so the import adopts the existing tables and every
record survives; upande_agriculture can then be uninstalled without taking them with it. Crop Type and
Agriculture Settings may instead carry "Upande Propagation" (propagation shipped its own copies).

Runs from before_install (install-app marks patches.txt as done without running it) and as a patch on
migrate. No-op on a fresh site: nothing matches, nothing is touched.

Crop Type is not taken over: this app ships no definition for it, so a taken-over Crop Type would be removed
as an orphan on the next migrate. Where upande_agriculture still runs it keeps owning its Crop Type list, and
Crop Protocol's crop_type keeps its values (summer_flowers/crop_type_map.py).
"""

import frappe

NEW_MODULE = "Crop Production"
OLD_MODULES = ("Upande Agriculture", "Upande Propagation")
OLD_APP, NEW_APP = "upande_agriculture", "upande_production"

DOCTYPES = [
	"Greenhouse", "Greenhouse Bed", "Greenhouse Bed Range", "Bed Range", "Greenhouse Variety",
	"Greenhouse Replanting Log", "Greenhouse Uprooting Log", "Replanting Log", "Uprooting Log",
	"Employee Greenhouse", "Item Greenhouses",
	"Crop Cycle", "Crop Cycle Bed", "Crop Cycle Uproot", "Crop Cycle Variety",
	"Crop Protocol", "Crop Protocol Flush", "Crop Protocol Grade Mix", "Crop Protocol Growth Stage",
	"Crop Protocol Length Distribution",
	# Bucket Reuse Anomaly and Scan Location Mapping (+ Items) are the post-harvest app's: never taken over here
	# (move_out_post_harvest_doctypes leaves them custom in the "Post Harvest" module, data kept)
	"Cut Stage",
	"Production Plan Form", "Production Plan Task", "Production Plan Variety",
	"Irrigation Plan Task", "Crop Protection Plan Task",
	"Agriculture Settings",
	# head size on harvests (upande_agriculture develop); its rules stay in upande_quality's Production Settings
	"Head Size",
]
# Rows of these doctypes that were exported with the roses workspaces.
WORKSPACES = ["Agriculture", "Roses Production"]
SIDEBARS = ["Roses Production"]


def _flip(doctype: str, names, with_app: bool = False, old_modules=OLD_MODULES, new_module=NEW_MODULE,
	extra: dict | None = None) -> list[str]:
	"""Give each named row of `doctype` whose module is one of old_modules the new module (and this app, and
	`extra`). `names` is a list (one new module) or a {name: new module} dict. Never deletes. Returns the names
	flipped. Shared with take_over_from_upande_summer_flowers."""
	if not names or not frappe.db.has_table(doctype) or not frappe.db.has_column(doctype, "module"):
		return []
	targets = names if isinstance(names, dict) else dict.fromkeys(names, new_module)
	flipped = []
	for name, module in targets.items():
		if frappe.db.exists(doctype, name) and frappe.db.get_value(doctype, name, "module") in old_modules:
			values = {"module": module or new_module, **(extra or {})}
			if with_app and frappe.db.has_column(doctype, "app"):
				values["app"] = NEW_APP
			frappe.db.set_value(doctype, name, values, update_modified=False)
			flipped.append(name)
	return flipped


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("take_over_from_upande_agriculture"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	take_over()


def take_over(commit: bool = True):
	_flip("DocType", DOCTYPES)
	_flip("Workspace", WORKSPACES, with_app=True)
	_flip("Workspace Sidebar", SIDEBARS, with_app=True)
	# Reports and Pages attached to the ported doctypes (none today, kept for completeness).
	if frappe.db.has_table("Report"):
		for name in frappe.get_all("Report", filters={"ref_doctype": ("in", DOCTYPES),
		                                              "module": ("in", OLD_MODULES)}, pluck="name"):
			frappe.db.set_value("Report", name, "module", NEW_MODULE, update_modified=False)
	if commit:
		frappe.db.commit()
