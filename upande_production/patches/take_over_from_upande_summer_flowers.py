"""Take ownership of what upande_summer_flowers used to ship and this app ships now, so that app can be
uninstalled without taking any record with it.

`bench uninstall-app upande_summer_flowers` deletes every DocType (and drops its table), Report, Page, Workspace,
Custom Field, Property Setter ... whose module is "Summer Flowers". On Margin Par the field-side doctypes
(Planting Calendar, Crop Protocol Version, Bed Work Order, Block Change Request and the rest: 23 of them)
carry real data under that module, some as custom DocTypes mirrored from live. This patch moves OWNERSHIP only:

* DocType / Report / Page / Workspace / Workspace Sidebar that this app ships (production/setup/ownership.py
  reads the app's own files): module "Summer Flowers" -> the module of this app's file, `custom` = 0 on a
  DocType, `app` = upande_production on a Workspace / Sidebar. Run before the JSON import, so the import
  adopts the existing tables and every record survives.
* Field Activity, which this app no longer ships: taken over only so the uninstall cannot drop it before
  merge_field_activity_into_field_operation has moved its rows into Field Operation.
* Custom Field / Property Setter rows in "Summer Flowers": those this app ships, those on a doctype this app now
  owns, and those on Crop Cycle, Crop Protocol, Bed, Block, Farm and Item -> "Crop Production" (or the module of
  this app's file). The rest (Warehouse, Supplier, Material Request ... : other apps' business) are listed, not
  moved: the go-live runbook (step 3.3b) hands them over.

NEVER deletes or recreates anything. Idempotent. A no-op where nothing is in module "Summer Flowers" (a fresh
site, Mutara). Runs as a pre_model_sync patch, from before_install (install-app marks patches.txt as done
without running it) and before upande_summer_flowers is uninstalled (hooks.before_app_uninstall), so the
uninstall finds nothing of ours in that module, whatever order the steps were run in.
"""

import frappe

from upande_production.patches.take_over_from_upande_agriculture import NEW_MODULE, _flip

OLD_MODULE = "Summer Flowers"
OLD_APP = "upande_summer_flowers"
# Not shipped any more; taken over until merge_field_activity_into_field_operation moves its rows.
MERGED = {"Field Activity": NEW_MODULE}
# Custom fields / property setters in OLD_MODULE on these doctypes are ours too (the summer flower lifecycle
# rides on them), shipped or not: live adds fields here faster than the port follows.
CUSTOMISED = ["Crop Cycle", "Crop Protocol", "Bed", "Block", "Farm", "Item"]


def _ours(module, own_modules):
	return module if module in own_modules else NEW_MODULE


def take_over(commit: bool = True, verbose: bool = True) -> dict:
	"""Flip what this app ships out of "Summer Flowers". Returns {record type: [names flipped]} plus
	"left": the Custom Fields / Property Setters still in that module (other apps' fields)."""
	report = {}
	if not frappe.db.has_table("DocType"):
		return report
	from upande_production.production.setup import ownership

	shipped, own = ownership.shipped(), ownership.modules()
	old = (OLD_MODULE,)
	report["DocType"] = _flip("DocType", {**shipped["DocType"], **MERGED}, old_modules=old, extra={"custom": 0})
	for kind in ("Report", "Page", "Workspace", "Workspace Sidebar", "Custom HTML Block"):
		report[kind] = _flip(kind, shipped.get(kind) or {}, with_app=kind.startswith("Workspace"), old_modules=old)

	owned = set(CUSTOMISED) | set(
		frappe.get_all("DocType", filters={"module": ("in", own)}, pluck="name")
	)
	report["left"] = []
	for kind, dt_field in (("Custom Field", "dt"), ("Property Setter", "doc_type")):
		if not frappe.db.has_table(kind):
			continue
		files = shipped[kind]
		report[kind] = []
		for row in frappe.get_all(kind, filters={"module": OLD_MODULE}, fields=["name", dt_field]):
			if row.name in files or row.get(dt_field) in owned:
				frappe.db.set_value(kind, row.name, "module", _ours(files.get(row.name), own), update_modified=False)
				report[kind].append(row.name)
			else:
				report["left"].append(f"{kind}: {row.name}")
	if commit:
		frappe.db.commit()
	if verbose and any(report.values()):
		moved = {k: len(v) for k, v in report.items() if v and k != "left"}
		print(f"take_over_from_upande_summer_flowers: moved {moved}")
		if report["left"]:
			print(f"  still in module {OLD_MODULE!r} (not ours, see the runbook 3.3b): {report['left']}")
	return report


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("take_over_from_upande_summer_flowers"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	take_over()
