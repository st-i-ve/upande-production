"""Production's contract with a post-harvest (packhouse) app: scanning is its add-on, never production's default.

Harvest in production is data entry (logic/harvest.py record_entry): per block, cycle and day a supervisor on the
phone or a clerk on the desk enters container counts or a weighed quantity, optionally per picker or team. Scanning
crates, crate QR codes and linking a harvest to the packhouse belong to a post-harvest app. Production finds one
through a hook, never by an app's name:

	# hooks.py of the post-harvest app
	production_post_harvest = "my_packhouse.production_bridge"

The value is a dotted path to a module (or an object) that may offer any of:

	scan_crate, scan_crates_bulk, mark_ready_for_collection,      the phone's scan endpoints (mobile/harvest.py):
	lookup_crate_for_fix, update_crate_block, bulk_create_crates   same keyword arguments, same response shape. One
	                                                                 it does not offer runs production's built-in scan
	                                                                 flow, so the current phone app keeps working.
	on_harvest_batch_submit(batch), on_harvest_batch_cancel(batch)  packhouse linking: called inside the batch's own
	                                                                 transaction, after production posted (or before
	                                                                 it reverses) its stock entry and records. An
	                                                                 exception stops the submit / cancel.
	<old upande_agriculture endpoint name>()                         the bucket, sea-freight and audit endpoints the
	                                                                 roses app still calls (LEGACY_ENDPOINTS): the old
	                                                                 paths forward to it (mobile/post_harvest_paths.py).

With no such app installed the scan endpoints answer {"error": NEEDS_POST_HARVEST}.
"""

import importlib

import frappe
from frappe import _

HOOK = "production_post_harvest"

#: The phone's scan endpoints (mobile/harvest.py): refused without a post-harvest app.
SCAN_ENDPOINTS = (
	"scan_crate", "scan_crates_bulk", "mark_ready_for_collection",
	"lookup_crate_for_fix", "update_crate_block", "bulk_create_crates",
)

#: Old upande_agriculture mobile endpoints that belong to the post-harvest app (buckets, sea freight, audits).
BUCKET_ENDPOINTS = ("createHarvestStockEntry", "createGradingStockEntry", "fetchBucketContents", "getBucketStatus",
	"amendHarvestEntry")
SEA_FREIGHT_ENDPOINTS = ("productionListSeaFreightOrders", "productionMarkSeaFreightDone",
	"productionListUnderHarvestReasons")
AUDIT_ENDPOINTS = ("productionListAudits", "productionGetAudit", "productionSaveAudit")
LEGACY_ENDPOINTS = BUCKET_ENDPOINTS + SEA_FREIGHT_ENDPOINTS + AUDIT_ENDPOINTS

NEEDS_POST_HARVEST = ("Scanning needs the post-harvest module. Record the harvest by entry instead: the number "
	"of containers, or the weighed quantity, per block.")
LEGACY_NEEDS = "{0} belongs to the post-harvest module, which is not installed on this site."


class ScanningNeedsPostHarvest(frappe.ValidationError):
	"""A scan was asked for on a site with no post-harvest app."""

	needs_post_harvest = True


def _paths() -> list[str]:
	"""The hook's values from the installed apps (the last app installed wins)."""
	return [p for p in (frappe.get_hooks(HOOK) or []) if isinstance(p, str) and p.strip()]


def _load(path: str):
	try:
		return importlib.import_module(path)
	except ImportError:
		return frappe.get_attr(path)


def bridge():
	"""The post-harvest app's bridge (module or object), or None when no app declares one (or it cannot load)."""
	for path in reversed(_paths()):
		try:
			return _load(path)
		except Exception:
			frappe.log_error(title=f"{HOOK}: {path}")
	return None


def installed() -> bool:
	"""A post-harvest app is installed: scanning is on."""
	return bridge() is not None


def handler(name: str):
	"""The bridge's callable `name`, or None (no app, or the app does not offer it)."""
	b = bridge()
	fn = getattr(b, name, None) if b is not None else None
	return fn if callable(fn) else None


def require_scanning():
	"""Throws ScanningNeedsPostHarvest unless a post-harvest app is installed."""
	if not installed():
		raise ScanningNeedsPostHarvest(_(NEEDS_POST_HARVEST))


def notify(event: str, batch):
	"""Tell the post-harvest app a Harvest Batch was submitted or is being cancelled ("submit" / "cancel")."""
	fn = handler(f"on_harvest_batch_{event}")
	if fn:
		fn(batch)


def mode() -> str:
	""""scan" with a post-harvest app, else "entry": what the phone and desk offer first."""
	return "scan" if installed() else "entry"
