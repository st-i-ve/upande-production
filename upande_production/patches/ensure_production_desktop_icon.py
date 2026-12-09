"""Make sure the Production and Summer Flowers tiles exist, as same-tab Workspace Sidebar icons.

Frappe only creates desktop icons when a site is built, not when an app is installed later, and the Desktop
Icon fixture can load before its sidebar exists (the error is swallowed). Frappe's desktop.js builds a
relative /desk/<workspace> route only for an icon whose link_type is "Workspace Sidebar"; an External icon
opens in a new tab. Creates what is missing; never unhides a tile someone hid. Idempotent.
"""

import frappe

TILES = (("Production", "App"), ("Summer Flowers", "Link"))


def execute():
	ensure_tiles("upande_production", TILES)


def ensure_tiles(app, tiles):
	for label, icon_type in tiles:
		if not frappe.db.exists("Workspace Sidebar", label):
			continue
		values = {"icon_type": icon_type, "link_type": "Workspace Sidebar", "link_to": label, "link": None, "app": app}
		if frappe.db.exists("Desktop Icon", label):
			frappe.db.set_value("Desktop Icon", label, values, update_modified=False)
			continue
		icon = frappe.new_doc("Desktop Icon")
		icon.update(dict(values, label=label, hidden=0))
		icon.insert(ignore_permissions=True, ignore_if_duplicate=True)
