# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class SamplingType(Document):
	"""What a farm samples (user master). Its methods are Sampling Method records; see production/logic/sampling.py."""

	def validate(self):
		self.sampling_type_name = (self.sampling_type_name or "").strip()
		if self.default_method and frappe.db.get_value("Sampling Method", self.default_method, "sampling_type") != self.name:
			frappe.throw(_("The default method must be one of this sampling type's methods."), frappe.ValidationError)

	def on_trash(self):
		# its methods go with it; a method a crop or a record still uses stops the delete (Frappe's link check)
		self.db_set("default_method", None, update_modified=False)
		for name in frappe.get_all("Sampling Method", filters={"sampling_type": self.name}, pluck="name"):
			frappe.delete_doc("Sampling Method", name, ignore_permissions=bool(self.flags.ignore_permissions))
