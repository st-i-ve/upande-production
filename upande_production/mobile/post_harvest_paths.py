"""The old upande_agriculture mobile paths that belong to the post-harvest app: buckets, sea freight, audits.

The roses app still calls upande_agriculture.mobile.api.<name> for bucket scanning (createHarvestStockEntry,
createGradingStockEntry, fetchBucketContents, getBucketStatus, amendHarvestEntry), sea freight orders
(productionListSeaFreightOrders, productionMarkSeaFreightDone, productionListUnderHarvestReasons) and the
greenhouse audits (productionListAudits, productionGetAudit, productionSaveAudit). hooks.py maps those paths here,
and each one is forwarded:

1. to the post-harvest app, when one is installed and its bridge offers a function of that name
   (hook production_post_harvest, production/logic/post_harvest.py);
2. else to upande_agriculture's own endpoint, while that app still runs on the site (Kaitet before its move);
3. else it answers a clear error: "<name> belongs to the post-harvest module, which is not installed on this site."
   (HTTP 400, in `error`, `message` and `data.error`, which is where the roses app reads its errors).

Production keeps none of their code: docs/post-harvest-handover.md lists what the post-harvest app ships.
"""

import frappe
from frappe import _

from upande_production.production.logic import post_harvest

AGRICULTURE = "upande_agriculture"


def _agriculture(name):
	if AGRICULTURE not in frappe.get_installed_apps():
		return None
	try:
		fn = frappe.get_attr(f"{AGRICULTURE}.mobile.api.{name}")
	except Exception:
		return None
	return fn if callable(fn) else None


def forward(name, *args, **kwargs):
	"""Run the old endpoint `name` where it lives now, or refuse it clearly."""
	fn = post_harvest.handler(name) or _agriculture(name)
	if fn:
		return frappe.call(fn, *args, **kwargs)
	message = _(post_harvest.LEGACY_NEEDS).format(name)
	frappe.response["http_status_code"] = 400
	frappe.response["message"] = message
	frappe.response["error"] = message
	frappe.response["data"] = {"error": message, "needs_post_harvest": True}
	return None


def _endpoint(name):
	def endpoint(*args, **kwargs):
		return forward(name, *args, **kwargs)

	endpoint.__name__ = endpoint.__qualname__ = name
	endpoint.__module__ = __name__
	endpoint.__doc__ = f"Old upande_agriculture path {name}: forwarded to the post-harvest app (see the module)."
	return frappe.whitelist()(endpoint)


for _name in post_harvest.LEGACY_ENDPOINTS:
	globals()[_name] = _endpoint(_name)
del _name
