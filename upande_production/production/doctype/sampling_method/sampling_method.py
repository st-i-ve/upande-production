# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from upande_production.production.logic import sampling


class SamplingMethod(Document):
	"""How a sampling type's value is obtained (user master); see production/logic/sampling.py."""

	def validate(self):
		self.method_name = (self.method_name or "").strip()
		if not self.method_name:
			frappe.throw(_("Give the method a name."), frappe.ValidationError)
		if self.calculation not in sampling.CALCULATIONS:
			frappe.throw(_("Choose how the value is obtained."), frappe.ValidationError)
		if self.calculation == sampling.WEIGHTS and not self.result_uom:
			self.result_uom = "%"
		if self.calculation != sampling.DIRECT:
			self.instrument = None
		clash = frappe.db.exists("Sampling Method", {"sampling_type": self.sampling_type, "method_name": self.method_name,
			"name": ("!=", self.name or "")})
		if clash:
			frappe.throw(_("{0} already has a method called {1}.").format(self.sampling_type, self.method_name),
				frappe.ValidationError)
		for f in ("sample_size", "frequency_days"):
			if (self.get(f) or 0) < 0:
				frappe.throw(_("{0} cannot be negative.").format(self.meta.get_label(f)), frappe.ValidationError)

	def on_trash(self):
		# a type whose default this was falls back to its first method
		for t in frappe.get_all("Sampling Type", filters={"default_method": self.name}, pluck="name"):
			frappe.db.set_value("Sampling Type", t, "default_method", None, update_modified=False)
