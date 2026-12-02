// Production Variety: the fields shown follow the crop's properties.
// A listed field is hidden only when the variety has a crop, that crop's properties (sub-crop overrides
// applied) are known, none of the field's properties is ticked, and the field is empty. A field holding a
// value always shows; without a crop everything shows; unlisted fields are never touched.

const VARIETY_FIELDS_BY_PROPERTY = {
	is_flowering: ["has_flowering"],
	flowering_pattern: ["has_flowering"],
	flowering_interval_weeks: ["has_flowering"],
	flowering_seasons: ["has_flowering"],
	weeks_to_first_flowering: ["has_flowering"],
	weeks_flowering_to_harvest: ["has_flowering"],
	weeks_to_reflower_after_harvest: ["has_flowering"],
	growing_cycle_type: ["has_flushes"],
	weeks_in_ground: ["has_flushes"],
	establishment_weeks: ["has_flushes"],
	total_flushes: ["has_flushes"],
	stems_per_plant_life: ["has_flushes"],
	stems_per_cut: ["has_flushes"],
	harvest_weeks_per_year: ["has_flushes"],
	flushes: ["has_flushes"],
	grade_mix: ["has_stem_lengths", "harvest_grading"],
	dry_matter_testing: ["dry_matter_testing"],
	dry_matter_on: ["dry_matter_testing"],
	dry_matter_from_stage: ["dry_matter_testing"],
	dry_matter_target_pct: ["dry_matter_testing"],
	irrigation_mm_week: ["has_irrigation"],
	yield_by_age: ["tree_yield_model"],
	biennial_off_factor: ["tree_yield_model"],
	on_years: ["tree_yield_model"],
	late_crop_share_pct: ["tree_yield_model"],
	expected_yield_per_plant: ["tree_yield_model"],
	lifespan_years: ["tree_yield_model"],
};

function has_value(v) {
	if (Array.isArray(v)) return v.length > 0;
	if (v === null || v === undefined) return false;
	if (typeof v === "string") return v.trim() !== "";
	if (typeof v === "number") return v !== 0;
	return true;
}

function apply_properties(frm, props) {
	for (const [fieldname, keys] of Object.entries(VARIETY_FIELDS_BY_PROPERTY)) {
		if (!frm.fields_dict[fieldname]) continue;
		const show = !props || keys.some((k) => !!props[k]) || has_value(frm.doc[fieldname]);
		frm.toggle_display(fieldname, show);
	}
}

function load_properties(frm) {
	const field_crop = frm.doc.field_crop;
	if (!field_crop) {
		apply_properties(frm, null);
		return;
	}
	const asked = `${field_crop}|${frm.doc.sub_crop || ""}`;
	frm.__crop_props_asked = asked;
	frappe
		.call({
			method: "upande_production.api.crop_properties.get_properties",
			args: { field_crop, sub_crop: frm.doc.sub_crop || null },
		})
		.then((r) => {
			if (frm.__crop_props_asked !== asked) return; // an answer for an earlier crop
			const props = r && r.message && !r.message.error ? r.message.properties : null;
			apply_properties(frm, props || null);
		})
		.catch(() => apply_properties(frm, null));
}

frappe.ui.form.on("Production Variety", {
	refresh: load_properties,
	field_crop: load_properties,
	sub_crop: load_properties,
});
