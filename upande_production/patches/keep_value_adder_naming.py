import frappe

OLD, NEW = "Value Adder Work", "Casual Labour Work"


def execute():
	"""Margin Par keeps "Value Adders": undo the Mutara rename (rename_value_adder_to_casual_labour)
	on sites where it already ran. A no-op on sites that never had it (e.g. live Margin Par).

	The rename leaves an empty orphan `tabValue Adder Work` table behind on some sites; it blocks
	renaming back, so it is dropped when it is empty and has no DocType row. If it has rows, stop."""
	if frappe.db.exists("DocType", NEW) and not frappe.db.exists("DocType", OLD):
		if frappe.db.table_exists(OLD):
			rows = frappe.db.sql(f"select count(*) from `tab{OLD}`")[0][0]
			if rows:
				frappe.throw(f"`tab{OLD}` has {rows} rows but no DocType; resolve by hand before renaming {NEW} back.")
			frappe.db.sql_ddl(f"drop table `tab{OLD}`")
		frappe.rename_doc("DocType", NEW, OLD, force=True, show_alert=False)
	if frappe.db.exists("DocType", "Designation") and frappe.db.exists("Designation", "Casual Labourer") \
			and not frappe.db.exists("Designation", "Value Adder"):
		frappe.rename_doc("Designation", "Casual Labourer", "Value Adder", force=True, show_alert=False)
	frappe.db.commit()
