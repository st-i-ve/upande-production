// Copyright (c) 2026, Upande and contributors
// For license information, please see license.txt

// "Take over from the old apps": shown to a System Manager while production coexists with upande_agriculture /
// upande_summer_flowers (production/logic/coexistence.py, takeover.py; go-live runbook, "Coexistence").
frappe.ui.form.on("Upande Production Settings", {
	refresh(frm) {
		if (!(frappe.boot && frappe.boot.upande_production_coexisting) || !frappe.user.has_role("System Manager")) return;
		frm.dashboard.set_headline(
			__("Production is installed beside the old agriculture / summer flowers apps, which still run Crop Cycle, Crop Protocol and the rest."),
			"orange"
		);
		frm.add_custom_button(__("Take over from the old apps"), () => {
			frappe.call("upande_production.production.logic.coexistence.status").then((r) => {
				const s = r.message || {};
				frappe.confirm(
					__("Production takes over {0} doctypes from {1}: their definitions, desk scripts and the data patches held back since the install. Records are kept. Uninstall the old apps right after (go-live runbook). Go on?",
						[(s.legacy_owned || []).length, (s.legacy_apps || []).join(", ")]),
					() => frappe.call({
						method: "upande_production.production.logic.takeover.take_over_now",
						type: "POST",
						freeze: true,
					}).then(() => frappe.msgprint(__("The take-over is queued (long queue). Check the Background Jobs list, then uninstall the old apps.")))
				);
			});
		});
	},
});
