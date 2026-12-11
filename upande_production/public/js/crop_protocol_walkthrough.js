// While production coexists with upande_agriculture / upande_summer_flowers (frappe.boot.upande_production_coexisting,
// production/logic/coexistence.py) the old app's own script runs on this doctype and this one stays out. The
// function scope also keeps its names from clashing with the old app's copy of the same script.
(function () {
if (frappe.boot && frappe.boot.upande_production_coexisting) return;

// Copyright (c) 2026, James Kiruga and contributors
// For license information, please see license.txt

// Crop Protocol is defined by another app, so its form script is attached here
// rather than living beside the doctype.
frappe.ui.form.on("Crop Protocol", {
	refresh(frm) {
		upande_production.walkthrough.attach(frm, "Crop Protocol Walkthrough");
	},
});

})();
