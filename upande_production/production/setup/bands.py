"""Default KPI bands (Upande Production Settings > Bands), given to a site on install. Idempotent: a band set
that already has rows is left alone, so a manager's edits survive a re-run.

bench --site <site> execute upande_production.production.setup.bands.run

Rows are (label, metric, from, up to, severity); `up to` 0 means no upper limit.
"""

import frappe

BANDS = {
	"Forecast error": [
		("Within 10%", "percent off forecast", 0, 10, "Good"),
		("Within 25%", "percent off forecast", 10, 25, "Watch"),
		("Beyond 25%", "percent off forecast", 25, 0, "Critical"),
	],
	"Estimate accuracy": [
		("Needs review", "percent of delivered", 0, 90, "Watch"),
		("Accurate", "percent of delivered", 90, 0, "Good"),
	],
	"Irrigation % of target": [
		("Under 50% of target", "percent of period target", 0, 50, "Critical"),
		("50-90%", "percent of period target", 50, 90, "Watch"),
		("On target (90-125%)", "percent of period target", 90, 125, "Good"),
		("Over 125%", "percent of period target", 125, 0, "Watch"),
	],
}


def run(commit=True):
	doc = frappe.get_doc("Upande Production Settings")
	have = {r.band_set for r in doc.bands}
	added = []
	for band_set, rows in BANDS.items():
		if band_set in have:
			continue
		for label, metric, lo, hi, sev in rows:
			doc.append("bands", {"band_set": band_set, "label": label, "metric": metric, "min": lo, "max": hi, "severity": sev})
		added.append(band_set)
	if added:
		doc.flags.ignore_permissions = True
		doc.save()
		if commit:
			frappe.db.commit()
	return added
