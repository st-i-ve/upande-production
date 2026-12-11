"""Field Activity (from upande_summer_flowers: a name and a role) becomes Field Operation.

Every crop names its field work with one doctype, Field Operation. For each Field Activity a Field Operation on
the Summer Flowers section is found by name, or made, and given the activity's role (Planting, Pinching,
Harvesting, Uprooting); the Crop Field Activity rows of Crop Protocols and their versions are pointed at it.
Then the Field Activity DocType row goes (this app ships no definition for it). Its table is kept: nothing is
dropped, every activity lives on as a Field Operation.

Guarded: a no-op where there is no `tabField Activity` (a fresh site, Mutara), and it never touches a Field
Activity DocType owned by a module other than the old summer flowers one or this app's (take-over target).
Idempotent: a second run finds the operations by name and the rows already repointed.
"""

import frappe

SECTION = "Summer Flowers"
# The modules the summer flowers Field Activity can carry: its own, or this app's after the take-over.
MODULES = ("Summer Flowers", "Crop Production")
# Field Activity.role -> Field Operation.activity_type / category (an empty role is a husbandry step)
ROLE_TYPE = {"Planting": "Planting", "Pinching": "Key activity", "Harvesting": "Harvesting", "Uprooting": "Uprooting"}
TYPE_CATEGORY = {"Planting": "Other", "Key activity": "Pruning", "Harvesting": "Harvesting", "Uprooting": "Other"}


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("merge_field_activity_into_field_operation"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	if not frappe.db.table_exists("Field Activity") or not frappe.db.table_exists("Field Operation"):
		return
	module = frappe.db.get_value("DocType", "Field Activity", "module")
	if module and module not in MODULES:
		return  # another app's Field Activity: not ours to merge
	cols = set(frappe.db.get_table_columns("Field Activity"))
	name_col = "activity_name" if "activity_name" in cols else "name"
	role_col = "role" if "role" in cols else "''"
	# Field Operation needs a section: Summer Flowers where it exists, else the first one
	section = SECTION if frappe.db.exists("Production Section", SECTION) else frappe.db.get_value("Production Section", {}, "name")
	activities = frappe.db.sql(
		f"select name, `{name_col}` as label, {role_col} as role from `tabField Activity`", as_dict=True
	)
	has_cfa = frappe.db.table_exists("Crop Field Activity")
	cfa_role = has_cfa and frappe.db.has_column("Crop Field Activity", "role")
	for fa in activities:
		role = fa.role or ""
		op = operation_for(fa.label or fa.name, role, section)
		if has_cfa:
			if cfa_role:
				frappe.db.sql("update `tabCrop Field Activity` set activity=%s, role=%s where activity=%s", (op, role, fa.name))
			else:
				frappe.db.sql("update `tabCrop Field Activity` set activity=%s where activity=%s", (op, fa.name))
	if module:
		# the DocType row only (for_reload keeps the table and its rows)
		frappe.delete_doc("DocType", "Field Activity", force=True, ignore_permissions=True, ignore_missing=True,
			for_reload=True)
	print(f"merge_field_activity_into_field_operation: {len(activities)} activities -> Field Operation (section {section})")


def operation_for(label, role, section):
	"""The Field Operation named `label` on the section (made if missing), carrying `role`."""
	filters = {"operation_name": label}
	if section:
		filters["crop"] = section
	op = frappe.db.get_value("Field Operation", filters)
	if op:
		if role and not frappe.db.get_value("Field Operation", op, "role"):
			frappe.db.set_value("Field Operation", op, "role", role, update_modified=False)
		return op
	atype = ROLE_TYPE.get(role, "Key activity")
	doc = frappe.get_doc({
		"doctype": "Field Operation", "crop": section, "operation_name": label, "activity_type": atype,
		"category": TYPE_CATEGORY[atype], "is_harvest": 1 if atype == "Harvesting" else 0, "role": role or None,
	})
	doc.flags.ignore_mandatory = not section  # a site with no section at all keeps the row rather than failing
	doc.insert(ignore_permissions=True)
	return doc.name
