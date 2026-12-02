"""Production Settings became Upande Production Settings.

upande_quality (live Kaitet) ships its own single doctype called "Production Settings" (packhouse,
allocation, bucket and head-size rules), so production's settings take a name that cannot clash and
both apps can be installed on one site.

Runs before the JSON sync, so the sync finds the renamed doctype instead of making a second, empty one.
Guarded: only a "Production Settings" whose module is Production (this app's) is renamed; another app's
doctype of that name is never touched. A no-op where the work is done.
"""

import frappe

from upande_production.patches.rename_production_crop_to_section import fix_stored_names

OLD, NEW = "Production Settings", "Upande Production Settings"


def _move_single_values(old=OLD, new=NEW) -> None:
	"""Values of a single doctype live in tabSingles keyed by the doctype name. DocType.after_rename moves
	them; this covers a half-done rename (new doctype already synced) by moving what is still under `old`,
	never overwriting a value already set under `new`."""
	Singles = frappe.qb.DocType("Singles")
	have = set(frappe.qb.from_(Singles).select(Singles.field).where(Singles.doctype == new).run(pluck=True))
	for field, value in frappe.qb.from_(Singles).select(Singles.field, Singles.value).where(Singles.doctype == old).run():
		if field in have:
			continue
		frappe.qb.into(Singles).columns(Singles.doctype, Singles.field, Singles.value).insert(new, field, value).run()
	frappe.qb.from_(Singles).delete().where(Singles.doctype == old).run()


def _move_child_rows(old=OLD, new=NEW) -> None:
	"""Child rows of a single doctype carry parent = the doctype name. rename_doc moves parenttype only."""
	children = frappe.get_all(
		"DocField",
		filters={"parent": new, "fieldtype": ["in", ["Table", "Table MultiSelect"]]},
		pluck="options",
	)
	for child in set(children):
		if not frappe.db.table_exists(child):
			continue
		t = frappe.qb.DocType(child)
		frappe.qb.update(t).set(t.parent, new).set(t.parenttype, new).where(
			(t.parent == old) & ((t.parenttype == old) | (t.parenttype == new))
		).run()


def execute():
	rename(OLD, NEW)


def rename(old: str, new: str, module: str = "Production") -> None:
	"""Rename this app's single settings doctype `old` to `new`, values and child rows included."""
	current = frappe.db.get_value("DocType", old, "module")
	if current and current != module:
		# another app's doctype (upande_quality's on Kaitet): leave it alone
		return
	if current and not frappe.db.exists("DocType", new):
		frappe.rename_doc("DocType", old, new, force=True, show_alert=False)
	elif current:
		# the new one was synced first: keep its record, carry the values and rows over, drop the old record
		_move_single_values(old, new)
		_move_child_rows(old, new)
		frappe.delete_doc("DocType", old, force=True, ignore_permissions=True, delete_permanently=True)
	if frappe.db.exists("DocType", new):
		_move_single_values(old, new)
		_move_child_rows(old, new)
		fix_stored_names(old, new)
	frappe.db.commit()
