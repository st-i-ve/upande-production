import frappe

from upande_production.api import avocado_model
from upande_production.api.avocadoapi import _history, _read_blocks, is_on_year, primary_variety


def get_context(context):
	"""Season outlook page — login-gated, never cached.

	Same shape as the other avocado pages: the CSRF token is handed over so the
	page's POSTs are accepted, and caching is off because a forecast read off
	yesterday's counts is worse than waiting a second for today's.
	"""
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/avocado-outlook"
		raise frappe.Redirect
	context.no_cache = 1
	context.csrf_token = frappe.sessions.get_csrf_token()
	if getattr(frappe.local, "response_headers", None) is not None:
		frappe.local.response_headers["Cache-Control"] = "no-store, must-revalidate"


@frappe.whitelist()
@avocado_model.scoped
def get_years(section=None):
	"""Kilograms actually delivered, per season, from the harvest history (the section's Production Harvests).

	Only what the records hold — no gap filling, no smoothing. A season the
	estate has no rows for simply is not in the list, because a missing season
	and a bad season look identical once you draw a zero bar for both.

	`on_year` (null when no variety has a biennial setting) comes from the forecast's own biennial rule rather than a second
	copy of it here, so the bars and the forecast can never disagree about which
	years are on.
	"""
	model = avocado_model.load_model()
	primary = primary_variety(_read_blocks()[0], model)
	years = {}
	for h in _history():
		y = years.setdefault(int(h["year"]), {"kg": 0.0, "blocks": set()})
		y["kg"] += float(h["kg_harvested"] or 0)
		y["blocks"].add(h["block_code"])
	return {
		"rows": [
			{
				"year": year,
				"kg": round(y["kg"], 0),
				"blocks": len(y["blocks"]),
				"on_year": is_on_year(year, primary),
			}
			for year, y in sorted(years.items())
		],
		"source": "Production Harvest",
	}
