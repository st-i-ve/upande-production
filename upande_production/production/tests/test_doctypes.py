import frappe
from frappe.tests import IntegrationTestCase

DOCTYPES = [
	"Production Section", "Production Unit", "Field Operation", "Production Protocol",
	"Production Protocol Step", "Production Crop Cycle", "Production Work Plan", "Work Plan Task",
	"Casual Labour Work", "Production Harvest", "Yield Sample", "Crop Forecast",
	"Crop Forecast Week", "Buyer Commitment",
]
ROLES = ["Production Manager", "Production Supervisor", "Production Viewer"]


class TestDoctypes(IntegrationTestCase):
	def test_all_doctypes_exist(self):
		for name in DOCTYPES:
			self.assertTrue(frappe.db.table_exists(name), name)
			self.assertEqual(frappe.get_meta(name).is_submittable, 1 if name == "Casual Labour Work" else 0, name)
		self.assertTrue(frappe.get_meta("Upande Production Settings").issingle)
		self.assertTrue(frappe.get_meta("Production Unit").is_tree)
		for role in ROLES:
			self.assertTrue(frappe.db.exists("Role", role), role)


NEW_DOCTYPES = [
	"Production Protocol Capital Activity", "Production Protocol Key Activity",
	"Production Protocol Cultural Activity", "Dry Matter Test", "Dry Matter Sample", "Production Capital Account",
]
NEW_FIELDS = {
	"Field Operation": ["activity_type", "color"],
	"Production Section": ["dry_matter_testing", "dry_matter_on", "dry_matter_target_pct"],
	"Production Variety": [
		"lifespan_years", "harvest_pattern", "harvest_interval_weeks", "is_flowering",
		"weeks_to_first_flowering", "weeks_flowering_to_harvest", "weeks_to_reflower_after_harvest",
		"weeks_to_first_harvest", "harvest_window_weeks", "plants_per_m2", "dry_matter_target_pct",
		"weeks_to_maturity", "flowering_pattern", "flowering_seasons", "flowering_interval_weeks",
	],
	"Production Variety Flowering Season": ["season_name", "start_month", "weeks_flowering_to_harvest", "crop_share_pct"],
	"Production Crop Cycle": ["flowering_season", "juvenile"],
	"Production Protocol": [
		"key_activities", "cultural_activities", "lifespan_years", "harvest_pattern",
		"harvest_interval_weeks", "is_flowering", "weeks_to_first_flowering", "weeks_flowering_to_harvest",
		"weeks_to_reflower_after_harvest", "plants_per_m2",
	],
	"Production Protocol Key Activity": ["operation", "week", "later_cycle_week", "repeats", "planned_qty", "description"],
	"Production Protocol Cultural Activity": [
		"operation", "schedule", "interval_weeks", "establishment_period_weeks", "pre_harvest_interval_days",
		"later_cycle_timing", "later_cycle_establishment_weeks", "later_cycle_occurrences", "planned_qty", "description",
	],
	"Production Protocol Capital Activity": ["operation", "description", "budget_per_ha"],
	"Production Crop Cycle": [
		"cycle_no", "expected_flowering_date", "actual_flowering_date", "actual_harvest_start",
		"actual_harvest_end", "protocol_flags", "flag_count", "due_for_uprooting", "proposed_next_cycle",
	],
	"Upande Production Settings": ["cycle_flag_tolerance_weeks", "capital_accounts"],
	"Dry Matter Test": [
		"unit", "cycle", "crop", "variety", "test_date", "tested_on", "samples", "avg_pct", "target_pct",
		"ready", "tested_by",
	],
	"Dry Matter Sample": ["sample_no", "dry_matter_pct"],
	"Production Capital Account": ["account"],
}


class TestNewSchema(IntegrationTestCase):
	def test_new_schema_fields(self):
		for dt in NEW_DOCTYPES:
			self.assertTrue(frappe.db.exists("DocType", dt), dt)
		for dt, fields in NEW_FIELDS.items():
			meta = frappe.get_meta(dt)
			for f in fields:
				self.assertTrue(meta.has_field(f), f"{dt}.{f}")
		for gone in ("Block Establishment Cost", "Block Establishment Cost Split", "Block Opening Balance",
				"Production Unit Capital Budget"):
			self.assertFalse(frappe.db.exists("DocType", gone), gone)
		self.assertFalse(frappe.get_meta("Production Unit").has_field("capital_budget"))
		self.assertTrue(frappe.get_meta("Production Protocol").get_field("steps").hidden)
