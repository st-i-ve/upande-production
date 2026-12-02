# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


class ProductionFieldCrop(Document):
	def before_insert(self):
		# a crop made now has its properties chosen by hand: the setup step no longer fills them from section flags
		self.properties_set = 1

	def validate(self):
		self.crop_name = (self.crop_name or "").strip()
		if not self.crop_name:
			frappe.throw(_("Enter the crop name."), frappe.ValidationError)
		target, top = flt(self.get("dry_matter_target_pct")), flt(self.get("dry_matter_max_pct"))
		if target and top and target > top:
			frappe.throw(_("The dry matter target ({0}%) cannot be above the dry matter maximum ({1}%).").format(target, top),
				frappe.ValidationError)

	def on_update(self):
		from upande_production.production.logic import field_crops

		field_crops.align_items(self.name)
