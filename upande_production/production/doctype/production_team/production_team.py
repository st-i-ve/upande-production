# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document


class ProductionTeam(Document):
	"""A named group of workers (a weeding team, a pruning team) picked together when recording who did a task.
	Members are plain people; the team leader need not be a member."""

	def validate(self):
		seen = set()
		for row in self.members:
			if row.employee in seen:
				frappe.throw(_("{0} is listed twice in this team.").format(row.employee_name or row.employee),
					frappe.ValidationError)
			seen.add(row.employee)
