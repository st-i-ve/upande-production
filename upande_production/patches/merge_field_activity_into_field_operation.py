"""Field Activity (ported from summer flowers: a name and a role) becomes Field Operation.

Every crop now names its field work with one doctype. For each Field Activity a Field Operation on the
Summer Flowers section is found by name, or made, and given the activity's role (Planting, Pinching,
Harvesting, Uprooting); the Crop Field Activity rows of Crop Protocols and their versions are pointed
at it. Field Activity is then dropped. Idempotent; a no-op once the table is gone.
"""

import frappe

SECTION = "Summer Flowers"
# Field Activity.role -> Field Operation.activity_type / category (an empty role is a husbandry step)
ROLE_TYPE = {"Planting": "Planting", "Pinching": "Key activity", "Harvesting": "Harvesting", "Uprooting": "Uprooting"}
TYPE_CATEGORY = {"Planting": "Other", "Key activity": "Pruning", "Harvesting": "Harvesting", "Uprooting": "Other"}


def execute():
	if not frappe.db.table_exists("Field Activity"):
		return
	frappe.reload_doc("production", "doctype", "field_operation")
	# Field Operation needs a section: Summer Flowers where it exists, else the first one
	section = SECTION if frappe.db.exists("Production Section", SECTION) else frappe.db.get_value("Production Section", {}, "name")
	activities = frappe.db.sql("select name, activity_name, role from `tabField Activity`", as_dict=True)
	for fa in activities:
		label = fa.activity_name or fa.name
		role = fa.role or ""
		op = operation_for(label, role, section)
		if frappe.db.table_exists("Crop Field Activity"):
			frappe.db.sql(
				"update `tabCrop Field Activity` set activity = %s, role = %s where activity = %s",
				(op, role, fa.name),
			)
	if frappe.db.exists("DocType", "Field Activity"):
		frappe.delete_doc("DocType", "Field Activity", force=True, ignore_permissions=True, ignore_missing=True)
	frappe.db.sql_ddl("drop table if exists `tabField Activity`")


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
