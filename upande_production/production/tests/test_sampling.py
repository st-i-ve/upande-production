"""Sampling on a site: types and methods, a crop's choice, and Dry Matter Test by method. Invented records only."""

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import drymatter
from upande_production.api import sampling as api
from upande_production.production.logic import crop_groups, sampling


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert(ignore_permissions=True)
	return doc


class TestSampling(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		crop_groups.ensure_groups()
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		cls.type = _make("Sampling Type", sampling_type_name="Test DM Sampling", sampled_item="Fruit", measures="Dry matter %",
			records_in="Dry Matter Test").name
		cls.oven = _make("Sampling Method", sampling_type=cls.type, method_name="Test Oven", calculation="Wet and dry weights").name
		cls.direct = _make("Sampling Method", sampling_type=cls.type, method_name="Test Meter", calculation="Direct value",
			result_uom="%", instrument="Test meter 1").name
		frappe.db.set_value("Sampling Type", cls.type, "default_method", cls.direct)
		cls.section = _make("Production Section", crop_name="Test Sampling Section", crop_key="test-sampling-section",
			unit_label="Block", yield_uom="Kg", dry_matter_testing=1, dry_matter_target_pct=20)
		cls.unit = _make("Production Unit", unit_name="Test Sampling A", crop=cls.section.name, unit_type="Orchard Block",
			company=cls.company, area_ha=1).name

	def _test(self, samples, **kw):
		return {"unit": self.unit, "crop": self.section.name, "test_date": "2026-10-01", "samples": samples, **kw}

	def test_oven_method_computes_the_percent(self):
		r = drymatter.save_test(self._test([{"fresh_g": 100, "dry_g": 22}, {"fresh_g": 110, "dry_g": 32, "dish_g": 10}],
			sampling_method=self.oven))
		self.assertNotIn("error", r, r)
		doc = frappe.get_doc("Dry Matter Test", r["name"])
		self.assertEqual([s.dry_matter_pct for s in doc.samples], [22.0, 22.0])
		self.assertEqual((doc.avg_pct, doc.calculation, doc.ready), (22.0, "Wet and dry weights", 1))

	def test_oven_method_needs_the_weights(self):
		doc = frappe.get_doc({"doctype": "Dry Matter Test", **self._test([{"dry_matter_pct": 21}], sampling_method=self.oven)})
		with self.assertRaises(frappe.ValidationError):
			doc.insert()

	def test_direct_method_takes_the_percent(self):
		r = drymatter.save_test(self._test([{"dry_matter_pct": 19}, {"dry_matter_pct": 21}], sampling_method=self.direct))
		doc = frappe.get_doc("Dry Matter Test", r["name"])
		self.assertEqual((doc.avg_pct, doc.calculation, doc.instrument), (20.0, "Direct value", "Test meter 1"))

	def test_crop_resolution(self):
		crop = _make("Production Field Crop", crop_name="Test Sampling Crop", crop_group="Vegetable Crops",
			harvest_uom="Kg")
		r = api.save_crop_sampling(crop.name, [{"sampling_type": self.type, "default_method": self.oven, "sample_size": 5}])
		self.assertNotIn("error", r, r)
		self.assertEqual(frappe.db.get_value("Production Field Crop", crop.name, "sampling_set"), 1)
		eff = sampling.sampling_of(crop.name)
		self.assertEqual([(e["sampling_type"], e["method"], e["sample_size"]) for e in eff], [(self.type, self.oven, 5)])
		self.assertEqual(sampling.default_method(sampling.DRY_MATTER_TEST, field_crop=crop.name), self.oven)
		with self.assertRaises(frappe.ValidationError):  # through the endpoint the envelope would roll back the fixtures
			api._check_rows([{"sampling_type": self.type, "default_method": "not-a-method"}])
