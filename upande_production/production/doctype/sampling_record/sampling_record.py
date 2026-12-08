# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from upande_production.production.logic import sampling, unit_groups


class SamplingRecord(Document):
	"""A sample of any type that has no document of its own (bed sampling, fruit sampling ...). The method decides how
	each value is obtained: computed from wet and dry weights, or taken as entered."""

	def validate(self):
		if self.unit or self.cycle:  # the cycle's crop group, else the block's
			self.crop = unit_groups.record_group(self.cycle, self.unit, None if self.unit else self.crop)
		if self.sub_crop and not self.field_crop:
			self.field_crop = frappe.db.get_value("Production Sub Crop", self.sub_crop, "field_crop")
		if not self.sampling_method:
			types, methods = sampling.catalog()
			resolved = sampling.sampling_of(self.field_crop, self.sub_crop, (types, methods)) if self.field_crop else []
			hit = next((e["method"] for e in resolved if e["sampling_type"] == self.sampling_type), None)
			self.sampling_method = hit or sampling.default_method_of(self.sampling_type, types, methods)
		m = sampling.method_info(self.sampling_method)
		if self.sampling_method and (not m or m.sampling_type != self.sampling_type):
			frappe.throw(_("Method {0} is not a method of {1}.").format(self.sampling_method, self.sampling_type),
				frappe.ValidationError)
		self.calculation = m.calculation if m else sampling.DIRECT
		self.result_uom = (m.result_uom if m else None) or None
		if self.calculation != sampling.DIRECT:
			self.instrument = None
		elif not self.instrument and m:
			self.instrument = m.instrument
		self.recorded_by = self.recorded_by or frappe.session.user
		if not self.samples:
			frappe.throw(_("Add at least one sample."), frappe.ValidationError)
		percent = (self.result_uom or "").strip() == "%"
		for i, row in enumerate(self.samples, start=1):
			row.sample_no = row.sample_no or i
			try:
				row.value = sampling.sample_value(self.calculation, {"value": row.value, "wet_g": row.wet_g, "dry_g": row.dry_g,
					"tare_g": row.tare_g}, percent=percent)
			except sampling.SamplingError as e:
				frappe.throw(_("Sample {0}: {1}").format(row.sample_no, str(e)), frappe.ValidationError)
		self.average = sampling.average(r.value for r in self.samples)
