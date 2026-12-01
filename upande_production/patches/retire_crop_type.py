"""Crop Type goes: Crop Protocol's crop_type is the form's Roses / Summer Flowers switch (a Select), and what
the protocol is about is its Production Section now (summer_flowers/production_bridge.py). Nothing else links
Crop Type. Dropped only when no field anywhere still links it; idempotent."""

import frappe


def execute():
	if not frappe.db.exists("DocType", "Crop Type"):
		frappe.db.sql_ddl("drop table if exists `tabCrop Type`")
		return
	linked = frappe.db.sql(
		"""select parent, fieldname from `tabDocField` where fieldtype = 'Link' and options = 'Crop Type'
		union all
		select dt, fieldname from `tabCustom Field` where fieldtype = 'Link' and options = 'Crop Type'""")
	# a property setter may still type Crop Protocol.crop_type as a Link to it on an old site
	still = [(p, f) for p, f in linked if (p, f) != ("Crop Protocol", "crop_type")]
	if still:
		print(f"Crop Type kept: still linked from {still}")
		return
	frappe.delete_doc("DocType", "Crop Type", force=True, ignore_permissions=True, ignore_missing=True)
	frappe.db.sql_ddl("drop table if exists `tabCrop Type`")
