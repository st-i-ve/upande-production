"""A Production Supervisor is named after its Employee (autoname field:employee). Employees renamed after their
record was made (MO-003 -> MOP-003 on Mutara, 2026-11-29) left the record on the old id while its `employee` link
moved on, so the supervisor pickers offered MO-003 and every task save failed "Could not find Supervisor: MO-003".
Rename each such record to its Employee id. Idempotent."""

import frappe

from upande_production.production.doctype.production_supervisor.production_supervisor import follow_rename


def execute():
	if not frappe.db.table_exists("Production Supervisor"):
		return
	for r in frappe.get_all("Production Supervisor", fields=["name", "employee"]):
		if r.employee and r.name != r.employee and frappe.db.exists("Employee", r.employee):
			follow_rename(r.name, r.employee)
