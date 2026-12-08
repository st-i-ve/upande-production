"""Forecasts typed in by hand (Crop Forecast source Manual) are locked, so the forecast generator never overwrites
them. Guarded on the column; idempotent. A no-op on a fresh site."""

import frappe


def execute():
	if not (frappe.db.table_exists("Crop Forecast") and frappe.db.has_column("Crop Forecast", "locked")):
		return
	frappe.db.sql("update `tabCrop Forecast` set locked = 1 where source = 'Manual' and ifnull(locked, 0) = 0")
