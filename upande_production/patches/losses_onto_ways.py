"""Each way (Crop Protocol Way row) takes the protocol-wide loss figures as its own, where it states none.
Idempotent.

Live upande_summer_flowers moved the losses onto the ways on 20 Nov (one_place_for_losses_and_houses, then
dropped the protocol columns): a protocol bought two ways showed the same survival down both roads. Production
now reads the losses off the ways too (crop_protocol.set_route_quantities, CropProtocolVersion
._set_losses_from_roads), so a site that still holds the protocol-wide figures (custom_sf_rooting_success_pct,
custom_sf_field_establishment_pct, custom_sf_tc_order_loss_pct) carries them onto its ways first. A way that
already states its own is left exactly as it is; nothing is deleted. A no-op where the columns are gone (a site
taken over from live, a fresh install).

Held back while coexisting: the ways are upande_summer_flowers' rows until the take-over runs it.
"""

import frappe
from frappe.utils import flt

LOSSES = (("rooting_success_pct", "custom_sf_rooting_success_pct"),
          ("field_establishment_pct", "custom_sf_field_establishment_pct"),
          ("order_loss_pct", "custom_sf_tc_order_loss_pct"))


def execute():
	from upande_production.production.logic import coexistence

	if coexistence.held_back("losses_onto_ways"):  # beside upande_summer_flowers: the take-over runs it
		return
	if not frappe.db.table_exists("Crop Protocol Way") or not frappe.db.table_exists("Crop Protocol"):
		return
	have = [src for _k, src in LOSSES if frappe.db.has_column("Crop Protocol", src)]
	if not have or not all(frappe.db.has_column("Crop Protocol Way", k) for k, _src in LOSSES):
		return
	protocols = frappe.get_all("Crop Protocol", fields=["name", *have])
	done = 0
	for p in protocols:
		mine = {k: flt(p.get(src)) for k, src in LOSSES}
		if not any(mine.values()):
			continue
		ways = frappe.get_all("Crop Protocol Way", filters={"parent": p.name, "parenttype": "Crop Protocol"},
			fields=["name", *(k for k, _src in LOSSES)])
		for w in ways:
			# A way that already says something for itself is the more specific answer.
			if any(flt(w.get(k)) for k, _src in LOSSES):
				continue
			frappe.db.set_value("Crop Protocol Way", w.name, mine, update_modified=False)
			done += 1
	if done:
		print(f"losses_onto_ways: {done} way(s) given the protocol's loss figures")
