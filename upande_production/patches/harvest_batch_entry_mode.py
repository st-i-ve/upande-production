"""Harvest Batch "Recorded By" (entry_mode): batches made before harvest became data entry were all scanned.

A batch with a scanned container row is "Scan"; every other batch (weighed ones) is "Entry". Idempotent; nothing is
deleted.
"""

import frappe


def execute():
	if not (frappe.db.has_column("Harvest Batch", "entry_mode") and frappe.db.has_table("Harvest Batch Crate")):
		return
	frappe.db.sql("""update `tabHarvest Batch` b set b.entry_mode = 'Scan'
		where exists (select 1 from `tabHarvest Batch Crate` c where c.parent = b.name and c.parenttype = 'Harvest Batch'
			and ifnull(c.crate_scan, '') != '')""")
	frappe.db.sql("""update `tabHarvest Batch` set entry_mode = 'Entry' where ifnull(entry_mode, '') = ''""")
	frappe.db.sql("""update `tabHarvest Batch Crate` set containers = 1
		where parenttype = 'Harvest Batch' and ifnull(crate_scan, '') != '' and ifnull(containers, 0) = 0""")
