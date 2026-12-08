# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class FieldOperation(Document):
	def validate(self):
		# an operation narrowed to some crops may only name crops in its own crop group
		from upande_production.production.logic.crop_properties import group_of

		seen = set()
		for row in self.get("field_crops") or []:
			if row.field_crop in seen:
				frappe.throw(_("{0} is listed twice.").format(row.field_crop), frappe.ValidationError)
			seen.add(row.field_crop)
			group = group_of(row.field_crop)
			if self.crop and group and group != self.crop:
				frappe.throw(_("{0} is in the {1} crop group, not {2}.").format(row.field_crop, group, self.crop),
					frappe.ValidationError)
