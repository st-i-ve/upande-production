# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe.utils.nestedset import NestedSet

from upande_production.production.logic import unit_groups
from upande_production.production.logic.units import close_open_work


class ProductionUnit(NestedSet):
	nsm_parent_field = "parent_production_unit"

	def validate(self):
		unit_groups.check_unit_group(self)  # a block running a cycle stays in that cycle's crop group

	def on_update(self):
		# no cost centre is made here: accounts assign one to the unit later (logic/units.unit_cost_center)
		super().on_update()
		if self.status == "Retired" and (self.flags.get("retired_now") or self.has_value_changed("status")):
			close_open_work(self.name)
