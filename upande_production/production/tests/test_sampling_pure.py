"""Pure tests for sampling (no site): python -m unittest upande_production.production.tests.test_sampling_pure"""

import unittest

from upande_production.production.logic import sampling as s
from upande_production.production.setup import sampling as setup

# invented records only
TYPES = {
	"Type DM": {"enabled": 1, "default_method": "m-direct", "records_in": s.DRY_MATTER_TEST, "sampled_item": "Fruit",
		"measures": "Dry matter %"},
	"Type Bed": {"enabled": 1, "default_method": None, "records_in": s.SAMPLING_RECORD, "sampled_item": "Bed", "measures": "Count"},
	"Type Off": {"enabled": 0, "default_method": "m-off", "records_in": s.SAMPLING_RECORD},
	"Type Yield": {"enabled": 1, "default_method": "m-weigh", "records_in": s.YIELD_SAMPLE},
}
METHODS = {
	"m-oven": {"method_name": "Oven", "sampling_type": "Type DM", "enabled": 1, "calculation": s.WEIGHTS, "result_uom": "%",
		"sample_size": 4, "frequency_days": 7},
	"m-direct": {"method_name": "Meter", "sampling_type": "Type DM", "enabled": 1, "calculation": s.DIRECT, "result_uom": "%",
		"instrument": "Meter 1", "sample_size": 10},
	"m-count": {"method_name": "Count", "sampling_type": "Type Bed", "enabled": 1, "calculation": s.COUNT, "result_uom": "plants"},
	"m-measure": {"method_name": "Measure", "sampling_type": "Type Bed", "enabled": 0, "calculation": s.MEASUREMENT},
	"m-off": {"method_name": "Off", "sampling_type": "Type Off", "enabled": 1, "calculation": s.DIRECT},
	"m-weigh": {"method_name": "Weigh", "sampling_type": "Type Yield", "enabled": 1, "calculation": s.MEASUREMENT, "result_uom": "kg"},
}


class TestOvenAndDirect(unittest.TestCase):
	def test_oven_computes_percent_from_weights(self):
		self.assertEqual(s.weights_pct(100, 22), 22.0)
		self.assertEqual(s.weights_pct("50", "12.5"), 25.0)
		# a dish weighed with the sample is taken off both weights
		self.assertEqual(s.weights_pct(110, 32, 10), 22.0)
		self.assertEqual(s.sample_value(s.WEIGHTS, {"wet_g": 80, "dry_g": 20}), 25.0)

	def test_oven_refuses_impossible_weights(self):
		for wet, dry, tare in ((100, None, 0), (None, 20, 0), (20, 30, 0), (10, 12, 10), (10, 5, 12), (100, 20, -1)):
			with self.assertRaises(s.SamplingError):
				s.weights_pct(wet, dry, tare)
		with self.assertRaises(s.SamplingError):
			s.weights_pct("abc", 1)

	def test_direct_takes_the_value_as_entered(self):
		self.assertEqual(s.sample_value(s.DIRECT, {"value": 23.4}, percent=True), 23.4)
		self.assertEqual(s.sample_value(s.DIRECT, {"value": "21"}, percent=True), 21.0)
		# weights on a direct sample are ignored: the reading is what counts
		self.assertEqual(s.sample_value(s.DIRECT, {"value": 19, "wet_g": 100, "dry_g": 50}, percent=True), 19.0)
		self.assertEqual(s.sample_value(s.MEASUREMENT, {"value": 140}), 140.0)

	def test_direct_bounds(self):
		for v in (None, "", 0, 101, -3):
			with self.assertRaises(s.SamplingError):
				s.sample_value(s.DIRECT, {"value": v}, percent=True)
		self.assertEqual(s.sample_value(s.DIRECT, {"value": 140}), 140.0)

	def test_count_is_whole(self):
		self.assertEqual(s.sample_value(s.COUNT, {"value": "12"}), 12)
		for v in (2.5, -1):
			with self.assertRaises(s.SamplingError):
				s.sample_value(s.COUNT, {"value": v})

	def test_average(self):
		self.assertEqual(s.average([20, 23.5, 22]), 21.83)
		self.assertIsNone(s.average([]))
		self.assertEqual(s.average([None, 10]), 10.0)


class TestResolution(unittest.TestCase):
	def test_default_method_of(self):
		self.assertEqual(s.default_method_of("Type DM", TYPES, METHODS), "m-direct")
		# no default: the first enabled method
		self.assertEqual(s.default_method_of("Type Bed", TYPES, METHODS), "m-count")
		# a default that belongs to another type is ignored
		types = {**TYPES, "Type Bed": {**TYPES["Type Bed"], "default_method": "m-oven"}}
		self.assertEqual(s.default_method_of("Type Bed", types, METHODS), "m-count")
		self.assertIsNone(s.default_method_of("Type None", TYPES, METHODS))

	def test_crop_rows(self):
		out = s.resolve([{"sampling_type": "Type DM", "default_method": "m-oven"}, {"sampling_type": "Type Bed"}], [], TYPES, METHODS)
		self.assertEqual([(e["sampling_type"], e["method"], e["calculation"]) for e in out],
			[("Type DM", "m-oven", s.WEIGHTS), ("Type Bed", "m-count", s.COUNT)])
		self.assertEqual((out[0]["sample_size"], out[0]["frequency_days"]), (4, 7))
		self.assertEqual(out[0]["records_in"], s.DRY_MATTER_TEST)
		self.assertEqual(out[0]["source"], "crop")

	def test_row_without_method_takes_type_default(self):
		out = s.resolve([{"sampling_type": "Type DM"}], [], TYPES, METHODS)
		self.assertEqual((out[0]["method"], out[0]["instrument"], out[0]["sample_size"]), ("m-direct", "Meter 1", 10))

	def test_row_overrides_size_and_frequency(self):
		out = s.resolve([{"sampling_type": "Type DM", "default_method": "m-oven", "sample_size": 6, "frequency_days": 14}], [],
			TYPES, METHODS)
		self.assertEqual((out[0]["sample_size"], out[0]["frequency_days"]), (6, 14))

	def test_wrong_or_disabled_method_falls_back(self):
		out = s.resolve([{"sampling_type": "Type DM", "default_method": "m-count"}], [], TYPES, METHODS)
		self.assertEqual(out[0]["method"], "m-direct")
		out = s.resolve([{"sampling_type": "Type Bed", "default_method": "m-measure"}], [], TYPES, METHODS)
		self.assertEqual(out[0]["method"], "m-count")

	def test_disabled_and_unknown_types_drop_out(self):
		out = s.resolve([{"sampling_type": "Type Off"}, {"sampling_type": "Gone"}, {"sampling_type": None}], [], TYPES, METHODS)
		self.assertEqual(out, [])

	def test_sub_crop_replaces_the_crop_row_of_its_type(self):
		crop = [{"sampling_type": "Type DM", "default_method": "m-direct"}, {"sampling_type": "Type Bed"}]
		sub = [{"sampling_type": "Type DM", "default_method": "m-oven"}, {"sampling_type": "Type Yield"}]
		out = s.resolve(crop, sub, TYPES, METHODS)
		self.assertEqual([(e["sampling_type"], e["method"], e["source"]) for e in out],
			[("Type DM", "m-oven", "sub_crop"), ("Type Bed", "m-count", "crop"), ("Type Yield", "m-weigh", "sub_crop")])

	def test_first_crop_row_of_a_type_wins(self):
		out = s.resolve([{"sampling_type": "Type DM", "default_method": "m-oven"}, {"sampling_type": "Type DM"}], [], TYPES, METHODS)
		self.assertEqual([e["method"] for e in out], ["m-oven"])

	def test_method_for_a_record(self):
		out = s.resolve([{"sampling_type": "Type Bed"}, {"sampling_type": "Type DM", "default_method": "m-oven"}], [], TYPES, METHODS)
		self.assertEqual(s.method_for(out, s.DRY_MATTER_TEST), "m-oven")
		self.assertIsNone(s.method_for(out, s.YIELD_SAMPLE))
		self.assertEqual(s.types_recorded_in(TYPES, s.SAMPLING_RECORD), ["Type Bed"])

	def test_choose_method(self):
		self.assertEqual(s.choose_method("m-x", "m-oven", s.WEIGHTS, False, "m-direct"), "m-x")
		self.assertEqual(s.choose_method(None, "m-oven", s.WEIGHTS, True, "m-direct"), "m-oven")
		# a crop defaulting to oven drying, but the samples came as percentages: kept as entered
		self.assertEqual(s.choose_method(None, "m-oven", s.WEIGHTS, False, "m-direct"), "m-direct")
		self.assertEqual(s.choose_method(None, "m-oven", s.WEIGHTS, False, None), "m-oven")
		self.assertEqual(s.choose_method(None, "m-direct", s.DIRECT, True, "m-direct"), "m-direct")
		self.assertEqual(s.direct_method_of("Type DM", METHODS), "m-direct")
		self.assertIsNone(s.direct_method_of("Type Bed", METHODS))


class TestDryMatterMapping(unittest.TestCase):
	def test_mapped_method(self):
		self.assertEqual(s.mapped_method("Samples", "Type DM", TYPES, METHODS), "m-direct")
		self.assertEqual(s.mapped_method(None, "Type DM", TYPES, METHODS), "m-direct")
		self.assertEqual(s.mapped_method("Tagged fruit", "Type DM", TYPES, METHODS), "m-oven")
		# no weights method in the type: its default
		methods = {k: v for k, v in METHODS.items() if k != "m-oven"}
		self.assertEqual(s.mapped_method("Tagged fruit", "Type DM", TYPES, methods), "m-direct")

	def test_crop_needs_dry_matter_row(self):
		dm = ["Type DM"]
		self.assertTrue(setup.crop_needs_dry_matter_row(1, [], 0, [], dm))
		self.assertTrue(setup.crop_needs_dry_matter_row(0, ["", "Yes"], 0, ["Type Bed"], dm))
		self.assertFalse(setup.crop_needs_dry_matter_row(0, ["No", ""], 0, [], dm))
		self.assertFalse(setup.crop_needs_dry_matter_row(1, [], 1, [], dm))  # the user set it up
		self.assertFalse(setup.crop_needs_dry_matter_row(1, [], 0, ["Type DM"], dm))  # already there
		self.assertFalse(setup.crop_needs_dry_matter_row(1, [], 0, [], []))  # no dry matter type (deleted)

	def test_starting_types_are_generic(self):
		names = [t["sampling_type_name"] for t in setup.STARTING_TYPES]
		self.assertEqual(names, ["Dry matter", "Fruit sampling", "Bed sampling", "Yield sampling"])
		dm = setup.STARTING_TYPES[0]
		self.assertEqual({m["method_name"]: m["calculation"] for m in dm["methods"]},
			{"Oven drying": s.WEIGHTS, "Direct reading": s.DIRECT})
		for t in setup.STARTING_TYPES:
			self.assertIn(t["records_in"], s.RECORDS_IN)
			self.assertIn(t["sampled_item"], s.SAMPLED_ITEMS)
			self.assertIn(t["default"], [m["method_name"] for m in t["methods"]])
			for m in t["methods"]:
				self.assertIn(m["calculation"], s.CALCULATIONS)


if __name__ == "__main__":
	unittest.main()
