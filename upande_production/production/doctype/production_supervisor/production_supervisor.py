import frappe
from frappe import _
from frappe.model.document import Document


class ProductionSupervisor(Document):
	"""The registry the supervisor dropdowns list. Stored supervisor values elsewhere stay Employee ids."""

	def validate(self):
		status = frappe.db.get_value("Employee", self.employee, "status")
		if self.active and status != "Active":
			frappe.throw(_("{0} is {1}; mark the record inactive.").format(self.employee, status or _("not active")),
				frappe.ValidationError)


def employee_updated(doc, method=None):
	"""An Employee who is no longer Active (Left, Inactive, Suspended) stops being an active supervisor."""
	if doc.status == "Active" or not frappe.db.get_value("Production Supervisor", doc.name, "active"):
		return
	frappe.db.set_value("Production Supervisor", doc.name, "active", 0)
	crops = frappe.get_all("Production Supervisor Crop", filters={"parent": doc.name, "parenttype": "Production Supervisor"}, pluck="crop")
	from upande_production.production.logic import supervisors

	try:
		supervisors.refresh_current_week(crops)
	except Exception:  # re-routing is a courtesy: it must never block an HR Employee save
		frappe.log_error(title="Supervisor re-route after Employee left failed")


def employee_renamed(doc, method=None, old=None, new=None, merge=False):
	"""Keep the Production Supervisor named after its Employee: everything that stores a supervisor stores the Employee
	id and looks the record up by that id, so a record left on the old id offers a value no Employee link accepts."""
	if old and new and old != new:
		follow_rename(old, new)


def follow_rename(old: str, new: str) -> None:
	if not frappe.db.exists("Production Supervisor", old):
		return
	if frappe.db.exists("Production Supervisor", new):
		frappe.log_error(title=f"Production Supervisor {old} not renamed: {new} already exists")
		return
	# the model function, not frappe.rename_doc: whoever renames the Employee in HR may not edit supervisors
	from frappe.model.rename_doc import rename_doc

	rename_doc(doctype="Production Supervisor", old=old, new=new, force=True, ignore_permissions=True,
		show_alert=False, rebuild_search=False)
