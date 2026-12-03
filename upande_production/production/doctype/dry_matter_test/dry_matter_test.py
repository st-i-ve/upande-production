# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt

from upande_production.production.logic import drymatter, sampling


class DryMatterTest(Document):
	def validate(self):
		unit = frappe.db.get_value("Production Unit", self.unit, ["crop"], as_dict=True)
		self.crop = self.crop or (unit.crop if unit else None)
		# the cycle and variety follow the block at the test date unless the caller named them
		if not self.cycle:
			self.cycle = drymatter.cycle_on(self.unit, self.test_date)
		if not self.variety and self.cycle:
			self.variety = frappe.db.get_value("Production Crop Cycle", self.cycle, "variety")
		rule = drymatter.rules_for(self.variety, self.crop)
		if not rule["testing"]:
			frappe.throw(
				_("Dry matter testing is not switched on for {0}.").format(self.variety or self.crop), frappe.ValidationError
			)
		self.tested_on = rule["on"] or self.tested_on
		self.tested_by = self.tested_by or frappe.session.user
		self.stage = drymatter.stage_of_cycle(self.cycle, self.test_date)

		if not self.samples:
			frappe.throw(_("Add at least one sample."), frappe.ValidationError)
		self.apply_method()
		vals = [flt(s.dry_matter_pct) for s in self.samples]
		self.avg_pct = round(sum(vals) / len(vals), 2)

		self.target_pct = flt(rule["target"])
		self.ready = 1 if self.avg_pct >= self.target_pct else 0

	def apply_method(self):
		"""The method decides each sample's %: computed from the wet and dry weights ("Wet and dry weights", e.g. oven
		drying), or taken as entered ("Direct value", e.g. a dry matter meter). With no sampling types set up at all, the
		% is taken as entered, as before."""
		has_weights = any(flt(s.fresh_g) or flt(s.dry_g) for s in self.samples)
		if not self.sampling_method and sampling.installed():
			default = sampling.default_method(sampling.DRY_MATTER_TEST, variety=self.variety)
			info = sampling.method_info(default)
			_types, methods = sampling.catalog()
			direct = sampling.direct_method_of(info.sampling_type, methods) if info else None
			self.sampling_method = sampling.choose_method(None, default, info.calculation if info else None, has_weights, direct)
		m = sampling.method_info(self.sampling_method)
		if self.sampling_method and not m:
			frappe.throw(_("Sampling method {0} was not found.").format(self.sampling_method), frappe.ValidationError)
		self.calculation = m.calculation if m else sampling.DIRECT
		if self.calculation not in (sampling.DIRECT, sampling.WEIGHTS):
			frappe.throw(_("A dry matter test is entered as a % or as wet and dry weights; {0} is a {1} method.").format(
				m.method_name, self.calculation.lower()), frappe.ValidationError)
		if self.calculation != sampling.DIRECT:
			self.instrument = None
		elif not self.instrument and m:
			self.instrument = m.instrument
		for i, s in enumerate(self.samples, start=1):
			s.sample_no = s.sample_no or i
			try:
				if self.calculation == sampling.WEIGHTS:
					s.dry_matter_pct = sampling.weights_pct(s.fresh_g, s.dry_g, s.dish_g)
				else:
					s.fresh_g = s.dry_g = s.dish_g = None
					s.dry_matter_pct = sampling.sample_value(sampling.DIRECT, {"value": s.dry_matter_pct}, percent=True)
			except sampling.SamplingError as e:
				frappe.throw(_("Sample {0}: {1}").format(s.sample_no, str(e)), frappe.ValidationError)
