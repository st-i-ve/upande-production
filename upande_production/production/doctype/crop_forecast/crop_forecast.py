# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document
from frappe.utils import cint, flt

from upande_production.production.logic import unit_groups
from upande_production.production.logic.weeks import iso_of


def effective_qty(row, source=None) -> float:
	"""A week's figure: the override when the week is overridden, else the generated figure on a generated (Model)
	forecast, else what was typed. Every report reads expected_qty, so validate keeps it at this figure."""
	if cint(row.get("overridden")):
		return flt(row.get("override_qty"))
	if source == "Model":
		return flt(row.get("generated_qty"))
	return flt(row.get("expected_qty"))


class CropForecast(Document):
	def validate(self):
		unit_groups.stamp_record(self)  # the cycle's crop group, else the one given, else the block's
		if not self.farm:
			self.farm = frappe.db.get_value("Production Unit", self.unit, "farm")
		total = 0.0
		for row in self.weeks:
			row.iso_year, row.iso_week = iso_of(row.week_start)
			row.expected_qty = effective_qty(row, self.source)
			total += float(row.expected_qty or 0)
		self.total_expected = total
