# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt

from upande_production.production.logic import field_crops

# Key activities may start this many weeks before planting (bed making, mulch, poles): week 0 is the week
# before planting, -1 the week before that.
MIN_KEY_WEEK = -12
LOCKED = ("Active", "Superseded", "Pending Approval", "Rejected", "Retired")


def _row(r, key):
	return r.get(key) if hasattr(r, "get") else getattr(r, key, None)


def _types(rows):
	ops = {_row(r, "operation") for r in rows if _row(r, "operation")}
	if not ops:
		return {}
	return dict(frappe.get_all("Field Operation", filters={"name": ["in", list(ops)]},
		fields=["name", "activity_type"], as_list=True))


def validate_practice(doc) -> None:
	"""Harvest split shares add up to no more than 100%. (Feeding is not on the protocol: it is crop nutrition's
	Fertigation Programme, shown on the protocol through the production_protocol_feeding hook.)"""
	split = doc.get("harvest_split") or []
	if sum(flt(r.share_pct) for r in split) > 100.5:
		frappe.throw(_("The harvest split adds up to more than 100%."), frappe.ValidationError)


def validate_tables(doc) -> None:
	"""Check the key and cultural tables (the old `steps` table is not checked). Capital costs are budgeted
	on the block, so a protocol holds no capital rows."""
	err = lambda msg: frappe.throw(msg, frappe.ValidationError)
	key = doc.get("key_activities") or []
	cultural = doc.get("cultural_activities") or []
	if doc.get("capital_activities"):
		err(_("A protocol holds no capital activities; budget capital costs on the block."))
	types = _types(list(key) + list(cultural))

	prev = None
	for i, r in enumerate(key, 1):
		if _row(r, "week") in (None, ""):
			err(_("Key activities row {0}: week must be set").format(i))
		week = cint(_row(r, "week"))
		if week < MIN_KEY_WEEK:
			err(_("Key activities row {0}: week must be {1} or more (weeks of 0 or less are before planting)")
				.format(i, MIN_KEY_WEEK))
		later = _row(r, "later_cycle_week")
		if later not in (None, "") and cint(later) < 0:
			err(_("Key activities row {0}: the week in later cycles counts from the cutback and must be 1 or more; "
				"leave it empty to use the week").format(i))
		if prev and week < prev[1]:
			err(_("Row {0} (week {1}) comes after row {2} (week {3}). List key activities in the order of their week.")
				.format(i, week, prev[0], prev[1]))
		prev = (i, week)
		if types.get(_row(r, "operation")) == "Capital":
			err(_("Key activities row {0}: {1} is a Capital activity").format(i, _row(r, "operation")))

	if doc.get("version_status") in (None, "", "Draft"):  # versions already approved show it in the rule check
		_check_cutback(key, err)

	for i, r in enumerate(cultural, 1):
		interval = cint(_row(r, "interval_weeks"))
		if _row(r, "schedule") == "Interval" and interval < 1:
			err(_("Cultural activities row {0}: an Interval activity needs Interval (weeks)").format(i))
		if _row(r, "schedule") == "As needed" and interval:
			err(_("Cultural activities row {0}: an As needed activity cannot have an interval").format(i))
		times = _row(r, "times_per_week")
		if not cint(times):  # left empty: once a week
			if isinstance(r, dict):
				r["times_per_week"] = 1
			else:
				r.times_per_week = 1
		elif not 1 <= cint(times) <= 7:
			err(_("Cultural activities row {0}: Times per week must be between 1 and 7").format(i))
		if types.get(_row(r, "operation")) == "Capital":
			err(_("Cultural activities row {0}: {1} is a Capital activity").format(i, _row(r, "operation")))
		for f, label in (("later_cycle_establishment_weeks", _("Establishment in later cycles")),
				("later_cycle_occurrences", _("Occurrences in later cycles"))):
			if cint(_row(r, f)) < 0:
				err(_("Cultural activities row {0}: {1} cannot be negative").format(i, label))



def _check_cutback(key, err) -> None:
	"""A cutback (an operation with Field Role Cutback) ends the cycle in its week: one row at most, every cycle."""
	ops = {_row(r, "operation") for r in key if _row(r, "operation")}
	if not ops:
		return
	cut = set(frappe.get_all("Field Operation", filters={"name": ["in", list(ops)], "role": "Cutback"}, pluck="name"))
	rows = [(i, r) for i, r in enumerate(key, 1) if _row(r, "operation") in cut]
	if len(rows) > 1:
		err(_("Key activities rows {0}: a protocol has one cutback, the week that ends the cycle.")
			.format(", ".join(str(i) for i, _r in rows)))
	for i, r in rows:
		if (_row(r, "repeats") or "Every cycle") != "Every cycle":
			err(_("Key activities row {0}: the cutback ends every cycle, so it repeats Every cycle.").format(i))


class ProductionProtocol(Document):
	def validate(self):
		validate_tables(self)
		validate_practice(self)
		if not self.protocol_family:
			self.protocol_family = self.protocol_name
		if self.is_new() and frappe.flags.in_demo_seed and not self.previous_version:
			self.version_status = "Active"  # the demo's base protocols are v1 Active
		if self.variety:
			vcrop, vitem = frappe.db.get_value("Production Variety", self.variety, ["crop", "item"]) or (None, None)
			if vcrop and self.crop and vcrop != self.crop:
				frappe.throw(_("Variety {0} belongs to {1}, not {2}").format(self.variety, vcrop, self.crop),
					frappe.ValidationError)
			if not self.item:
				self.item = vitem
		if not self.field_crop and (self.is_new() or not self.get_doc_before_save() or self.get_doc_before_save().version_status not in LOCKED):
			self.field_crop = field_crops.from_variety(self.variety) or field_crops.from_item(self.item, self.crop)
		if self.variety and not self.get("sub_crop"):
			self.sub_crop = frappe.db.get_value("Production Variety", self.variety, "sub_crop")
		field_crops.check_variety(self)
		if not self.version:
			self.version = 1
		if self.is_new():
			return
		# Only Drafts are editable; status moves are made by production/logic/protocols.py.
		if frappe.flags.in_patch or frappe.flags.in_demo_seed or self.flags.protocol_transition:
			return
		before = self.get_doc_before_save()
		if before and before.version_status in LOCKED:
			frappe.throw(
				_("{0} is {1} and cannot be edited. Create a new version instead.").format(
					self.name, before.version_status
				),
				frappe.ValidationError,
			)

