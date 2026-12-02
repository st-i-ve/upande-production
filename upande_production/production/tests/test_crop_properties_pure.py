"""Pure tests for crop_properties (no site): python -m unittest upande_production.production.tests.test_crop_properties_pure"""

import unittest

from upande_production.production.logic import crop_properties as cp

ORDER = (
	"uses_crop_cycles", "has_flowering", "has_stem_lengths", "has_cut_stages", "harvested_in_buckets", "has_head_size",
	"harvested_in_crates", "has_count_sizes", "has_flushes", "dry_matter_testing", "grown_for_silage", "has_irrigation",
	"harvest_grading", "tree_yield_model",
)


class TestCatalog(unittest.TestCase):
	def test_property_keys_order(self):
		self.assertEqual(cp.PROPERTY_KEYS, ORDER)
		self.assertEqual([p["key"] for p in cp.PROPERTIES], list(ORDER))

	def test_settings_of_covers_every_key(self):
		self.assertEqual(list(cp.SETTINGS_OF), list(cp.PROPERTY_KEYS))
		self.assertEqual(cp.SETTINGS_OF["grown_for_silage"], [])
		self.assertEqual(cp.SETTINGS_OF["has_count_sizes"], ["count_sizes"])
		self.assertEqual(cp.SETTINGS_OF["harvest_grading"], ["grades"])
		self.assertIn("stem_lengths", cp.SETTINGS_OF["has_stem_lengths"])
		self.assertEqual(cp.SETTINGS_OF["dry_matter_testing"][0], "dry_matter_method")

	def test_settings_are_unique(self):
		names = [f for fs in cp.SETTINGS_OF.values() for f in fs]
		self.assertEqual(len(names), len(set(names)))
		self.assertFalse(set(names) & set(cp.PROPERTY_KEYS))


class TestEffective(unittest.TestCase):
	def test_no_overrides(self):
		out = cp.effective({"has_flowering": 1, "has_cut_stages": 0, "has_stem_lengths": "1", "grown_for_silage": True})
		self.assertEqual(set(out), set(cp.PROPERTY_KEYS))
		self.assertEqual(out["has_flowering"], 1)
		self.assertEqual(out["has_stem_lengths"], 1)
		self.assertEqual(out["grown_for_silage"], 1)
		self.assertEqual(out["has_cut_stages"], 0)
		self.assertEqual(out["tree_yield_model"], 0)  # missing counts as off

	def test_empty_inputs(self):
		self.assertEqual(cp.effective({}), {k: 0 for k in cp.PROPERTY_KEYS})
		self.assertEqual(cp.effective(None, None), {k: 0 for k in cp.PROPERTY_KEYS})

	def test_overrides(self):
		crop = {"has_flowering": 1, "has_cut_stages": 1, "has_head_size": 0}
		out = cp.effective(crop, {"has_flowering": "No", "has_head_size": "Yes", "has_cut_stages": ""})
		self.assertEqual(out["has_flowering"], 0)  # No turns a crop tick off
		self.assertEqual(out["has_head_size"], 1)  # Yes turns it on
		self.assertEqual(out["has_cut_stages"], 1)  # blank inherits
		self.assertEqual(cp.effective(crop, {"has_cut_stages": None})["has_cut_stages"], 1)  # None inherits

	def test_unknown_keys_ignored(self):
		out = cp.effective({"not_a_property": 1}, {"also_not": "Yes"})
		self.assertEqual(set(out), set(cp.PROPERTY_KEYS))
		self.assertNotIn("not_a_property", out)
		self.assertNotIn("also_not", out)
		self.assertEqual(sum(out.values()), 0)

	def test_values_are_ints(self):
		out = cp.effective({"has_flushes": True}, {"has_irrigation": "Yes"})
		self.assertTrue(all(v in (0, 1) and isinstance(v, int) for v in out.values()))


class TestDryMatterMethod(unittest.TestCase):
	def test_default(self):
		self.assertEqual(cp.dry_matter_method_default({"tree_yield_model": 1}), "Tagged fruit")
		self.assertEqual(cp.dry_matter_method_default({"tree_yield_model": True}), "Tagged fruit")
		self.assertEqual(cp.dry_matter_method_default({"tree_yield_model": 0, "dry_matter_testing": 1}), "Samples")
		self.assertEqual(cp.dry_matter_method_default({}), "Samples")
		self.assertEqual(cp.dry_matter_method_default(None), "Samples")


if __name__ == "__main__":
	unittest.main()
