"""Take over what upande_summer_flowers shipped after the November port.

pre_model_sync, like the first take-over: on a site that ran upande_summer_flowers these rows sit in module
"Summer Flowers" (custom = 1 on a mirror). Moving them to this app's module before the sync lets migrate
adopt the existing tables instead of deleting them as orphans. Nothing is created or dropped; every step is a
no-op when the row is absent or already moved.
"""

import frappe

OLD_MODULE, NEW_MODULE = "Summer Flowers", "Crop Production"
DOCTYPES = ['Summer Flower Protocol Supplier']
CUSTOMISED = ['Seedling Request']


# Crop Type shipped in upande_propagation on live; production ships it now (with description). Its row
# has to move before the sync or migrate deletes it as an orphan of a module with no JSON for it.
FROM_PROPAGATION = ["Crop Type"]


def execute():
	if not frappe.db.has_table("DocType"):
		return
	for name in FROM_PROPAGATION:
		if frappe.db.get_value("DocType", name, "module") in ("Upande Propagation", "Upande Agriculture"):
			frappe.db.set_value("DocType", name, {"module": NEW_MODULE, "custom": 0}, update_modified=False)
	for name in DOCTYPES:
		if frappe.db.get_value("DocType", name, "module") == OLD_MODULE:
			frappe.db.set_value("DocType", name, {"module": NEW_MODULE, "custom": 0}, update_modified=False)
	for dt in CUSTOMISED:
		for doctype, field in (("Custom Field", "dt"), ("Property Setter", "doc_type")):
			frappe.db.sql(
				f"update `tab{doctype}` set module=%s where `{field}`=%s and module=%s",
				(NEW_MODULE, dt, OLD_MODULE),
			)
