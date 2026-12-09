# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document

from upande_production.production.logic.cycles import crop_uses_cycles
from upande_production.production.logic import cycle_beds, cycle_chain, cycle_requests, cycle_setup, field_crops, unit_groups
from upande_production.production.logic.stages import apply_variety_defaults


CYCLE_DT = "Production Crop Cycle"
REQUEST_DT = "Production Cycle Change Request"


def recorded_in(cycle) -> list:
	"""The doctypes with a record that links to `cycle` (harvests, plan tasks, labour, samples ...), other than
	cycles and change requests: rows of child tables count (a Work Plan Task row), and so do links added by Custom
	Fields."""
	links = frappe.get_all("DocField", filters={"fieldtype": "Link", "options": CYCLE_DT, "parent": ("not in", (CYCLE_DT, REQUEST_DT))},
		fields=["parent", "fieldname"])
	links += frappe.get_all("Custom Field", filters={"fieldtype": "Link", "options": CYCLE_DT, "dt": ("not in", (CYCLE_DT, REQUEST_DT))},
		fields=["dt as parent", "fieldname"])
	return [df.parent for df in links if frappe.db.table_exists(df.parent) and frappe.db.exists(df.parent, {df.fieldname: cycle})]


def _recorded_against(cycle) -> bool:
	"""True when any record other than a cycle or a change request links to `cycle`."""
	return bool(recorded_in(cycle))


class ProductionCropCycle(Document):
	def validate(self):
		cycle_requests.guard(self)
		# the cycle's crop group is its crop's; the block's group only fills in for a crop that is in no group
		unit_group = frappe.db.get_value("Production Unit", self.unit, "crop") if self.unit else None
		self.crop = unit_groups.cycle_group(self.field_crop, unit_group) or self.crop
		self.set_field_crop()
		self.crop = unit_groups.cycle_group(self.field_crop, unit_group) or self.crop
		if self.crop and not crop_uses_cycles(self.crop):
			frappe.throw(f"{self.crop} does not use crop cycles.")
		unit_groups.check_one_group(self)
		cycle_beds.validate(self)  # rows from the range (or the range from the rows), the count, beds free and the unit's
		importing = bool(self.flags.get("in_cycle_import"))  # a copy of an old flower Crop Cycle (patches)
		if self.is_new() or self.has_value_changed("previous_cycle") or not self.cycle_no:
			self.cycle_no = cycle_chain.cycle_number(self)
		cycle_chain.sync_actuals(self)
		apply_variety_defaults(self)
		# a cycle carried onto a new unit by a split or merge keeps the protocol it ran on, even a superseded one
		if (self.protocol and (self.is_new() or self.has_value_changed("protocol")) and not frappe.flags.in_demo_seed
				and not frappe.flags.get("in_unit_change") and not importing):
			if frappe.db.get_value("Production Protocol", self.protocol, "version_status") != "Active":
				frappe.throw(_("Only an Active protocol can be used for a cycle."), frappe.ValidationError)
		cycle_chain.set_flags(self)
		if not importing:
			cycle_setup.warn_overlap(self)
		self.title = f"{self.unit} · {self.item or self.crop}"

	def after_insert(self):
		if self.status in ("Planned", "Active", "Harvesting") and frappe.db.get_value("Production Unit", self.unit, "status") == "Fallow":
			frappe.db.set_value("Production Unit", self.unit, {"status": "Active", "cleared_on": None}, update_modified=False)

	def on_update(self):
		unit_groups.follow_cycle(self)  # the block shows under the group of the crop it grows
		if not self.proposed_next_cycle and not self.flags.get("in_cycle_import"):
			cycle_chain.propose_next(self)

	def on_trash(self):
		"""A cycle and the next one proposed from it point at each other, so neither could be deleted. The proposed
		next cycle goes with this one while it is still only Planned and nothing records against it; otherwise it
		stays, as a first cycle. A cycle that proposed this one forgets it, so it can propose again."""
		self._close_pending_requests()
		nxt = self.proposed_next_cycle
		if nxt and frappe.db.exists(CYCLE_DT, nxt):
			frappe.db.set_value(CYCLE_DT, self.name, "proposed_next_cycle", None, update_modified=False)
			if frappe.db.get_value(CYCLE_DT, nxt, "status") == "Planned" and not _recorded_against(nxt):
				frappe.db.set_value(CYCLE_DT, nxt, "previous_cycle", None, update_modified=False)
				frappe.delete_doc(CYCLE_DT, nxt, ignore_permissions=True)
		for name in frappe.get_all(CYCLE_DT, filters={"carried_from": self.name}, pluck="name"):
			frappe.db.set_value(CYCLE_DT, name, "carried_from", None, update_modified=False)
		for name in frappe.get_all(CYCLE_DT, filters={"previous_cycle": self.name}, pluck="name"):
			frappe.db.set_value(CYCLE_DT, name, "previous_cycle", None, update_modified=False)
		for name in frappe.get_all(CYCLE_DT, filters={"proposed_next_cycle": self.name}, pluck="name"):
			frappe.db.set_value(CYCLE_DT, name, "proposed_next_cycle", None, update_modified=False)

	def _close_pending_requests(self):
		"""Change requests still waiting on this cycle can no longer be decided: reject them, so counts and lists agree."""
		dt = "Production Cycle Change Request"
		for name in frappe.get_all(dt, filters={"cycle": self.name, "status": "Pending"}, pluck="name"):
			frappe.db.set_value(dt, name, {"status": "Rejected", "review_note": "Cycle deleted",
				"reviewed_by": frappe.session.user, "reviewed_at": frappe.utils.now_datetime()})

	def set_field_crop(self):
		"""The cycle's crop is its variety's; with no variety (an existing cycle given by item) it is the item's."""
		fc = field_crops.from_variety(self.variety) if self.variety else None
		if self.variety and not self.is_new() and self.has_value_changed("variety") and not self.has_value_changed("field_crop"):
			# the variety was changed on a saved cycle: crop and sub-crop follow the new variety
			self.field_crop = fc
			self.sub_crop = frappe.db.get_value("Production Variety", self.variety, "sub_crop")
		if not fc and not self.variety and not self.field_crop:
			fc = field_crops.from_item(self.item, self.crop)
		if not fc and not self.field_crop:
			fc = field_crops.only_crop(self.crop)  # a single-crop section (Avocado) fills its crop silently
		if fc and not self.field_crop:
			self.field_crop = fc  # a crop given that the variety disagrees with is refused below
		if self.variety and not self.sub_crop:
			self.sub_crop = frappe.db.get_value("Production Variety", self.variety, "sub_crop")
		field_crops.check_variety(self)
		if not frappe.flags.in_demo_seed:
			field_crops.require_on_cycle(self)
