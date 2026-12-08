"""Desk API for the crop setup wizard ("Add a crop", frontend #/crop-setup). Same envelope as api.production:
{"error": msg} on failure, and a failed create_crop is rolled back whole (envelope.run).

* get_crop_setup: what the wizard offers. The property catalog with the settings each tick unlocks (described from
  a blank Production Field Crop, as Settings > Crop properties describes a saved one), the crop groups, crop
  categories, unit types, the blocks a crop can go on and the forecast methods.
* create_crop: makes the crop and everything around it in one go (logic/crop_setup.create). Managers only.
"""

import frappe
from frappe import _

from upande_production.api.crop_properties import describe_properties
from upande_production.api.envelope import as_dict, run
from upande_production.production.logic import crop_groups, crop_setup, forecast as F, onboarding
from upande_production.production.logic.settings import is_manager

FIELD_CROP = "Production Field Crop"


@frappe.whitelist(methods=["POST"])
@run
def get_crop_setup():
	"""{can_edit, properties: [{key, label, value, settings, tables}], sections: [onboarding section rows + uses_crop_cycles],
	crop_categories: [{name, parent, sort_order}], crops: [names], unit_types: [names], units: [{name, crop, farm,
	unit_type, area_ha, plant_count, status, running_group}], methods: [names], patterns: [names]}"""
	if not frappe.has_permission(FIELD_CROP, "read"):
		frappe.throw(_("You are not permitted to see {0}.").format(FIELD_CROP), frappe.PermissionError)
	blank = frappe.new_doc(FIELD_CROP)
	units = frappe.get_all("Production Unit", filters={"status": ("!=", "Retired"), "is_group": 0},
		fields=["name", "crop", "farm", "unit_type", "area_ha", "plant_count", "status"], order_by="crop asc, name asc",
		limit_page_length=0)
	running = {}
	for c in frappe.get_all("Production Crop Cycle", filters={"status": ("in", crop_setup.LIVE), "crop": ("is", "set")},
			fields=["unit", "crop"], limit_page_length=0):
		running.setdefault(c.unit, c.crop)
	for u in units:
		u["running_group"] = running.get(u.name)
	cycles = dict(frappe.get_all("Production Section", fields=["name", "uses_crop_cycles"], as_list=True))
	sections = onboarding.sections()
	for s in sections:
		s["uses_crop_cycles"] = 1 if cycles.get(s["name"]) is None else int(cycles[s["name"]] or 0)
	return {
		"can_edit": bool(is_manager()),
		"properties": describe_properties(blank),
		"sections": sections,
		"crop_categories": crop_groups.tree(),
		"crops": frappe.get_all(FIELD_CROP, pluck="name", order_by="name asc", limit_page_length=0),
		"unit_types": frappe.get_all("Production Unit Type", pluck="name", order_by="name asc", limit_page_length=0),
		"units": units,
		"methods": list(F.METHODS),
		"patterns": list(crop_setup.PATTERNS),
	}


@frappe.whitelist(methods=["POST"])
@run
def create_crop(payload):
	"""Make a crop from the wizard's payload, all or nothing. Managers only.

	payload = {
	  crop: {crop_name, crop_group | new_crop_group: {group_name, parent?}, harvest_uom, product?, color?},
	  group: {section} | {new: {crop_name, layout: "fields"|"beds", parent_unit_label?, unit_label, sub_unit_label?,
	    accent_color?}},
	  properties: {key: 0|1}, values: {setting: value}, tables: {setting: [row]},   (settings of ticked properties only)
	  forecast: {method, losses_pct?, samples_correct?, expected_yield_per_ha?, expected_yield_per_plant?, plants_per_ha?,
	    stems_per_cut?, total_flushes?, weeks_to_first_harvest?, harvest_pattern?, harvest_window_weeks?,
	    harvest_interval_weeks?, yield_by_age?: [{age_years, kg_per_plant}]},
	  varieties: [{variety_name, item?, expected_yield_per_ha?, expected_yield_per_plant?, plants_per_ha?, stems_per_cut?,
	    total_flushes?}],
	  units: [Production Unit],
	  first_cycle?: {start_date, status: "Planned"|"Active", variety?},
	}
	Returns {crop, crop_name, crop_group, crop_key, category, product, varieties, units, cycles}."""
	return crop_setup.create(as_dict(payload) or {})
