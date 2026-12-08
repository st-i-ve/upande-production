"""Each crop gets a forecast method picked from the data it already has (logic/forecast.py default_method):
tree yield model -> Tree model; flushes or a variety with flush data -> Per cut; a variety yield per ha -> Per hectare;
a variety yield per plant -> Per plant; otherwise Manual.

Only a crop whose method is blank is filled, so a second run (or a method a manager picked) changes nothing. Guarded:
a site without the field does nothing. A no-op on a fresh site (no crops yet).
"""

import frappe

FIELD_CROP = "Production Field Crop"


def execute():
	if not (frappe.db.table_exists(FIELD_CROP) and frappe.db.has_column(FIELD_CROP, "forecast_method")):
		return
	from upande_production.production.logic import forecast

	for name in frappe.get_all(FIELD_CROP, filters={"forecast_method": ("in", ["", None])}, pluck="name"):
		method = forecast.default_method(forecast.crop_config(name), forecast.crop_varieties(name))
		frappe.db.set_value(FIELD_CROP, name, "forecast_method", method, update_modified=False)
