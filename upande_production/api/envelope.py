"""Endpoint envelope: desk endpoints return {"error": msg} instead of raising."""

import functools
import json

import frappe
from frappe import _


def as_dict(v):
	"""json.loads a str (as sent by fetch); pass dicts/lists through."""
	if isinstance(v, str):
		try:
			return json.loads(v or "{}")
		except Exception:
			return {}
	return v if v is not None else {}


def run(fn):
	"""Decorator: never raise to the browser; return {"error": message}."""

	@functools.wraps(fn)
	def wrapper(*args, **kwargs):
		try:
			from upande_production.production.logic.settings import crop_allowed

			crop = kwargs.get("crop") or frappe.form_dict.get("crop")
			if isinstance(crop, str) and not crop_allowed(crop):
				frappe.throw(_("You are not permitted to see this crop."), frappe.PermissionError)
			return fn(*args, **kwargs)
		except frappe.PermissionError as e:
			frappe.db.rollback()
			return {"error": str(e) or _("Not permitted.")}
		except frappe.ValidationError as e:
			frappe.db.rollback()
			out = {"error": str(e) or _("Operation failed.")}
			if getattr(e, "needs_confirm", False):  # another manager's team: the caller asks, then resends with confirm_other_team
				out["needs_confirm"] = True
			if getattr(e, "labour_in_work_management", False):  # connected: the page points to Work Management
				out["labour_in_work_management"] = True
			if hasattr(e, "breaches"):  # an activity rule: the desk shows the breaches and asks for a reason
				out.update({"breaches": e.breaches, "rule_status": e.rule_status,
					"needs_override_reason": e.rule_status == "Warn"})
			return out
		except Exception as e:
			frappe.db.rollback()
			frappe.log_error(title=f"upande_production: {fn.__name__}")
			return {"error": str(e) or _("Operation failed.")}

	return wrapper
