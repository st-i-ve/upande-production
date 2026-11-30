"""Bees (Apiary) and fish (Aquaculture) left this app: drop their doctypes, records, sections and links.

Idempotent and safe where none of it exists. A section, unit, variety or other record that still has
linked transactions is not deleted: it is logged, and a section that stays is disabled so no page shows it.
"""

import frappe

DOCTYPES = (
	"Hive Inspection Log",
	"Honey Harvest Log",
	"Pond Stocking",
	"Pond Feeding Log",
	"Fish Sampling Log",
	"Fish Mortality Log",
	"Water Quality Reading",
	"Production Feed Type",
	"Production Water Band",
)
SECTION_KEYS = ("apiary", "aquaculture")
UNIT_TYPES = ("Pond", "Hive Group", "Hive")
BAND_SETS = ("Fish survival", "Queen status", "Grade A share")
# records that hang off a section, deleted in this order (a rule needs its operation, a protocol its variety)
SECTION_CHILDREN = (
	("Production Activity Rule", "crop"),
	("Production Protocol", "crop"),
	("Production Variety", "crop"),
	("Field Operation", "crop"),
	("Production Unit", "crop"),
)


def _log(msg):
	print(f"remove_apiary_aquaculture: {msg}")


def _try_delete(doctype, name) -> bool:
	"""Delete one record with the usual link checks; on any error roll back to before it and log."""
	frappe.db.savepoint("remove_bees_fish")
	try:
		frappe.delete_doc(doctype, name, ignore_permissions=True, ignore_missing=True)
		return True
	except Exception as e:
		frappe.db.rollback(save_point="remove_bees_fish")
		_log(f"kept {doctype} {name}: {type(e).__name__}: {frappe.utils.strip_html(str(e))[:200]}")
		return False


def _drop_doctypes():
	for dt in DOCTYPES:
		if frappe.db.table_exists(dt):
			frappe.db.delete(dt)
		for ref in (("Report", "ref_doctype"), ("Number Card", "document_type"), ("Dashboard Chart", "document_type")):
			for name in frappe.get_all(ref[0], filters={ref[1]: dt}, pluck="name"):
				frappe.delete_doc(ref[0], name, force=True, ignore_permissions=True, ignore_missing=True)
		if frappe.db.exists("DocType", dt):
			frappe.delete_doc("DocType", dt, force=True, ignore_permissions=True, ignore_missing=True)
			_log(f"deleted doctype {dt}")
		frappe.db.sql_ddl(f"drop table if exists `tab{dt}`")


def _drop_links():
	"""Desk links to the removed doctypes: workspace and sidebar rows, plus the retired band sets."""
	for child, field in (
		("Workspace Link", "link_to"),
		("Workspace Shortcut", "link_to"),
		("Workspace Quick List", "document_type"),
		("Workspace Sidebar Item", "link_to"),
	):
		if frappe.db.table_exists(child):
			frappe.db.delete(child, {field: ("in", DOCTYPES)})
	if frappe.db.table_exists("Production Band"):
		frappe.db.delete("Production Band", {"band_set": ("in", BAND_SETS)})
	if frappe.db.table_exists("Production Variety") and frappe.db.has_column("Production Variety", "stage_anchor"):
		frappe.db.set_value("Production Variety", {"stage_anchor": "Stocking"}, "stage_anchor", "Planting",
			update_modified=False)


def _drop_sections():
	sections = set(frappe.get_all("Production Section", filters={"crop_key": ("in", SECTION_KEYS)}, pluck="name"))
	sections |= {n for n in ("Apiary", "Aquaculture") if frappe.db.exists("Production Section", n)}
	for section in sorted(sections):
		for dt, field in SECTION_CHILDREN:
			if not frappe.db.table_exists(dt):
				continue
			for name in frappe.get_all(dt, filters={field: section}, pluck="name"):
				_try_delete(dt, name)
		if _try_delete("Production Section", section):
			_log(f"deleted section {section}")
		else:
			frappe.db.set_value("Production Section", section, "enabled", 0, update_modified=False)
			_log(f"disabled section {section}: it still has linked records")


def _drop_unit_types():
	for name in UNIT_TYPES:
		if not frappe.db.exists("Production Unit Type", name):
			continue
		if frappe.db.exists("Production Unit", {"unit_type": name}):
			_log(f"kept unit type {name}: a Production Unit still uses it")
			continue
		_try_delete("Production Unit Type", name)


def execute():
	_drop_doctypes()
	_drop_links()
	_drop_sections()
	_drop_unit_types()
	frappe.clear_cache()
