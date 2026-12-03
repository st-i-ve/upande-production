"""Desk API for the setup wizard and the review screen. Same envelope as api.production: {"error": msg} on failure."""

import frappe

from upande_production.api.envelope import as_dict, run
from upande_production.api.production import _need, labour_term
from upande_production.production.logic import onboarding


@frappe.whitelist(methods=["POST"])
@run
def get_onboarding():
	"""{mode: "wizard"|"review", completed, can_edit, sections, unit_types, primary_unit_types, crop_groups, crops, plugins,
	labour_term}"""
	_need("Production Section")
	return onboarding.get_onboarding(labour_term())


@frappe.whitelist(methods=["POST"])
@run
def save_section(data):
	"""data: {name?, crop_name, layout: "fields"|"beds", parent_unit_label, unit_label, sub_unit_label, accent_color?,
	unit_is_primary?}. Managers only. Missing unit types are created; unit_is_primary ticks (or unticks) the
	unit_label type as the primary production unit the dashboards count and name."""
	return {"name": onboarding.save_section(dict(as_dict(data) or {}))}


@frappe.whitelist(methods=["POST"])
@run
def save_crop(data):
	"""data: {name?, crop_name, crop_group, harvest_uom?}. Managers only."""
	return {"name": onboarding.save_crop(dict(as_dict(data) or {}))}


@frappe.whitelist(methods=["POST"])
@run
def complete_onboarding():
	"""Marks the setup done (Upande Production Settings > Onboarding completed). Managers only."""
	return {"completed": onboarding.complete()}
