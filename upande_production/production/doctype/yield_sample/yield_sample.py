# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

from upande_production.production.logic import sampling, unit_groups


class YieldSample(Document):
	def validate(self):
		unit_groups.stamp_record(self)  # the cycle's crop group, else the one given, else the block's
		if not self.sampling_method and sampling.installed():
			# the crop's default yield sampling method (by the cycle's variety when the crop is not stamped yet)
			variety = frappe.db.get_value("Production Crop Cycle", self.cycle, "variety") if self.cycle else None
			self.sampling_method = sampling.default_method(sampling.YIELD_SAMPLE, field_crop=self.get("field_crop"),
				sub_crop=self.get("sub_crop"), variety=None if self.get("field_crop") else variety)
		if not self.unit_population:
			area, plants = frappe.db.get_value("Production Unit", self.unit, ["area_ha", "plant_count"])
			if self.sample_basis == "Square Metres":
				self.unit_population = (area or 0) * 10000
			else:
				self.unit_population = plants or 0
		size = float(self.sample_size or 0)
		self.est_unit_yield = (
			float(self.sampled_yield or 0) / size * float(self.unit_population or 0) if size else 0
		)
