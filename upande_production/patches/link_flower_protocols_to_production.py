"""Every Crop Protocol gets its Production Section and Production Variety, and every flower Crop Cycle's item a
Production Variety (summer_flowers/production_bridge.link_all). Idempotent.

Guarded: a no-op where there are no Crop Protocols or Crop Cycles, or no flower / rose Production Section to
link them to (production_bridge.section_for finds none: a fresh site, Mutara, a site whose sections are not set
up yet). A protocol left unlinked is linked on its next save (Crop Protocol before_validate).
"""

import frappe

from upande_production.summer_flowers import production_bridge

SECTIONS = (production_bridge.SUMMER_FLOWERS, production_bridge.STANDARD_ROSES, production_bridge.SPRAY_ROSES)


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("link_flower_protocols_to_production"):  # beside upande_agriculture / upande_summer_flowers: the take-over runs it
		return
	if not frappe.db.table_exists("Production Section") or not frappe.db.table_exists("Production Variety"):
		return
	if not any(frappe.db.table_exists(dt) and frappe.db.count(dt) for dt in ("Crop Protocol", "Crop Cycle")):
		return
	if not frappe.db.exists("Production Section", {"name": ("in", SECTIONS)}) and not frappe.db.count(
		"Production Variety", {"item": ("is", "set")}
	):
		return
	report = production_bridge.link_all(apply=True)
	print(f"flower protocols linked: {report['protocols_linked']}, varieties made: {len(report['varieties_created'])}, "
		f"not linked: {[p['protocol'] for p in report['protocols_unlinked']]}")
