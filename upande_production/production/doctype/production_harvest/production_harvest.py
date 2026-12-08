# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from upande_production.production.logic import field_crops, unit_groups
from upande_production.production.logic.harvest import valuation_rate


class ProductionHarvest(Document):
	def validate(self):
		unit_groups.stamp_record(self)  # the cycle's crop group, else the one given, else the block's
		field_crops.stamp(self, with_uom=True)
		if self.cycle and not self.flowering_season:  # the crop this harvest is of: the cycle's flowering season
			self.flowering_season = frappe.db.get_value("Production Crop Cycle", self.cycle, "flowering_season")
		if self.harvest_to and getdate(self.harvest_to) < getdate(self.harvest_date):
			frappe.throw(_("Harvested until cannot be before the harvest date."), frappe.ValidationError)
		if not self.price_per_uom:
			self.price_per_uom = valuation_rate(self.item, self.crop, self.field_crop)
		self.value = (self.qty or 0) * (self.price_per_uom or 0)

	def on_update(self):
		if not self.cycle:
			return
		cur = frappe.db.get_value("Production Crop Cycle", self.cycle, "actual_harvest_start")
		if not cur or getdate(cur) > getdate(self.harvest_date):
			cycle = frappe.get_doc("Production Crop Cycle", self.cycle)
			cycle.actual_harvest_start = self.harvest_date
			cycle.flags.ignore_permissions = True
			cycle.save()
