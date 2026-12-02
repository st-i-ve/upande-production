// Copyright (c) 2026, Upande and contributors
// For license information, please see license.txt

// The section's own irrigation, grade, count size and tree yield fields are the fallback for its crops. They show
// when one of the section's crops has the property that uses them, or when they already hold a value.
const IRRIGATION_FIELDS = ["irrigation_mm_week", "grades"];
const TREE_MODEL_FIELDS = [
	"price_per_kg", "harvest_days_per_week", "min_trees_to_override_curve", "default_kg_per_picker_day",
	"plausible_kg_per_picker_day_min", "plausible_kg_per_picker_day_max", "dry_matter_max_pct", "dm_gain_per_week",
	"stale_sample_weeks", "default_pick_weeks",
];

function holds_value(frm, fieldname) {
	const v = frm.doc[fieldname];
	if (Array.isArray(v)) return v.length > 0;
	if (v === undefined || v === null || v === "" || v === 0) return false;
	// a value equal to the field's default was never set by anybody
	const df = frappe.meta.get_docfield(frm.doctype, fieldname, frm.doc.name);
	if (df && df.default !== undefined && df.default !== null && df.default !== "" && String(df.default) === String(v)) return false;
	return true;
}

function toggle_property_fields(frm, props) {
	const on = (k) => !!(props && props[k]);

	const fv = on("has_irrigation") || on("harvest_grading");
	let fv_any = false;
	IRRIGATION_FIELDS.forEach((f) => {
		const show = fv || holds_value(frm, f);
		fv_any = fv_any || show;
		frm.toggle_display(f, show);
	});
	frm.toggle_display("fv_section", fv_any);

	const tree = on("tree_yield_model");
	let tree_any = false;
	TREE_MODEL_FIELDS.forEach((f) => {
		const show = tree || holds_value(frm, f);
		tree_any = tree_any || show;
		frm.toggle_display(f, show);
	});
	const counts = on("has_count_sizes") || tree || holds_value(frm, "count_sizes");
	frm.toggle_display("count_sizes", counts);
	frm.toggle_display("crop_model_section", tree_any || counts);
}

frappe.ui.form.on("Production Section", {
	refresh(frm) {
		if (frm.is_new()) {
			toggle_property_fields(frm, {});
			return;
		}
		frappe.call({
			method: "upande_production.api.production.section_properties",
			type: "POST",
			args: { section: frm.doc.name },
			callback: (r) => {
				const data = (r && r.message) || {};
				toggle_property_fields(frm, data.error ? {} : data.properties || {});
			},
		});
	},
});
