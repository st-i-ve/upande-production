# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

from upande_production.production.logic import labour, labour_guards, past_tasks, unit_groups
from upande_production.production.logic.settings import get_company
from upande_production.production.logic.work import refresh_task_done
from upande_production.production.logic.units import unit_cost_center


class CasualLabourWork(Document):
	def validate(self):
		# connected to Work Management: labour is recorded there, so production's work rows are read-only
		labour.refuse_if_connected(_("Casual labour work"))
		if self.plan_task and (self.is_new() or self.has_value_changed("plan_task")):
			past_tasks.refuse_task(self.plan_task)  # a task past its planned date is read only
		self.crop = unit_groups.record_group(self.cycle, self.unit)  # the cycle's crop group, else the block's
		if not self.cost_center:  # the unit's, when accounts have assigned one; never made here
			self.cost_center = unit_cost_center(self.unit)
		self.company = self.company or get_company()
		self.unplanned = 0 if self.plan_task else 1
		if self.is_new() and not self.submitted_by:
			self.submitted_by = frappe.session.user
		labour_guards.check(self)
		self.guard_check()
		if self.docstatus == 0:
			if self.approval_status == "Approved":
				frappe.throw(_("Work is approved only by submitting it."), frappe.ValidationError)
			self.approval_status = self.approval_status or "Pending"

	def guard_check(self):
		"""Checked is stamped by approvals.check (a direct write), never by a save: a save cannot move an entry into
		Checked or stamp a check, and editing a checked entry's quantity, worker or day drops the check."""
		if self.docstatus != 0:
			return
		before = self.get_doc_before_save()
		was_checked = bool(before) and before.approval_status == "Checked"
		if self.approval_status == "Checked" and not was_checked:
			frappe.throw(_("Work is checked only by the assistant manager's Check action."), frappe.ValidationError)
		if was_checked and self.approval_status == "Checked":
			if any(self.has_value_changed(f) for f in ("qty", "employee", "work_date")):
				self.approval_status = "Pending"
				self.checked_by = self.checked_at = None
			else:
				self.checked_by, self.checked_at = before.checked_by, before.checked_at
		elif self.approval_status != "Checked":
			self.checked_by = self.checked_at = None

	def before_submit(self):
		# Submission is the approval: Approved <=> docstatus 1.
		self.approval_status = "Approved"
		self.reviewed_by = frappe.session.user
		self.reviewed_at = now_datetime()

	def on_submit(self):
		refresh_task_done(self.plan, self.plan_task)

	def on_cancel(self):
		refresh_task_done(self.plan, self.plan_task)

	def after_delete(self):
		refresh_task_done(self.plan, self.plan_task)
