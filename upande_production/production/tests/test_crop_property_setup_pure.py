"""Crop property setup, the pure decisions (no site): merging section defaults, copying only unset settings,
the dry matter method default and stem length ordering."""

import unittest

from upande_production.production.setup import crop_properties as setup


def tagged_or_samples(props):
	return "Tagged fruit" if props.get("tree_yield_model") else "Samples"


class TestMergeDefaults(unittest.TestCase):
	def test_a_property_on_in_any_section_is_on(self):
		a = {"uses_crop_cycles": 1, "harvested_in_containers": 0, "has_irrigation": 0}
		b = {"uses_crop_cycles": 0, "harvested_in_containers": 1, "has_irrigation": 0}
		self.assertEqual(setup.merge_defaults([a, b]),
			{"uses_crop_cycles": 1, "harvested_in_containers": 1, "has_irrigation": 0})

	def test_keys_given_are_all_present(self):
		self.assertEqual(setup.merge_defaults([{"x": 1}], keys=("x", "y")), {"x": 1, "y": 0})
		self.assertEqual(setup.merge_defaults([], keys=("x",)), {"x": 0})
		self.assertEqual(setup.merge_defaults([None, {"x": True}], keys=("x",)), {"x": 1})


class TestPickSettings(unittest.TestCase):
	SECTION_A = ({"harvested_in_containers": 1, "has_irrigation": 0}, {"content_per_container": 18.0, "irrigation_mm_week": 25.0})
	SECTION_B = ({"harvested_in_containers": 1, "has_irrigation": 1}, {"content_per_container": 20.0, "irrigation_mm_week": 30.0})

	def test_copies_from_the_first_section_that_owns_the_property(self):
		props = {"harvested_in_containers": 1, "has_irrigation": 1}
		out = setup.pick_settings(props, [self.SECTION_A, self.SECTION_B], {})
		# kg per crate from A (first with the property); irrigation from B (A does not give the crop irrigation)
		self.assertEqual(out, {"content_per_container": 18.0, "irrigation_mm_week": 30.0})

	def test_never_overwrites_a_value_the_crop_has(self):
		props = {"harvested_in_containers": 1, "has_irrigation": 1}
		out = setup.pick_settings(props, [self.SECTION_B], {"content_per_container": 12.5})
		self.assertEqual(out, {"irrigation_mm_week": 30.0})

	def test_nothing_for_a_property_the_crop_lacks(self):
		self.assertEqual(setup.pick_settings({"harvested_in_containers": 0}, [self.SECTION_A], {}), {})

	def test_unset_section_value_is_skipped_for_the_next_section(self):
		a = ({"harvested_in_containers": 1}, {"content_per_container": 0})
		b = ({"harvested_in_containers": 1}, {"content_per_container": 22})
		self.assertEqual(setup.pick_settings({"harvested_in_containers": 1}, [a, b], {}), {"content_per_container": 22})

	def test_tables_copy_only_when_the_crop_has_no_rows(self):
		grades = [{"grade": "G1", "rank": 1, "is_top_grade": 1}, {"grade": "G2", "rank": 2, "is_top_grade": 0}]
		src = ({"harvest_grading": 1, "has_count_sizes": 1}, {"grades": grades, "count_sizes": [{"count": 16, "min_g": 1, "max_g": 2}]})
		props = {"harvest_grading": 1, "has_count_sizes": 1}
		out = setup.pick_settings(props, [src], {"grades": [], "count_sizes": ["existing-row"]})
		self.assertEqual(out, {"grades": grades})
		self.assertIsNot(out["grades"][0], grades[0])  # copies, not the section's own rows

	def test_unset_rule(self):
		for v in (None, "", "  ", 0, 0.0, [], False):
			self.assertTrue(setup.is_unset(v), v)
		for v in ("Season", 1, 2.5, ["r"], True):
			self.assertFalse(setup.is_unset(v), v)


class TestDryMatterMethod(unittest.TestCase):
	def test_set_only_when_testing_and_blank(self):
		self.assertEqual(setup.dry_matter_method_to_set({"dry_matter_testing": 1}, None, tagged_or_samples), "Samples")
		self.assertEqual(setup.dry_matter_method_to_set({"dry_matter_testing": 1, "tree_yield_model": 1}, "",
			tagged_or_samples), "Tagged fruit")
		self.assertIsNone(setup.dry_matter_method_to_set({"dry_matter_testing": 1}, "Tagged fruit", tagged_or_samples))
		self.assertIsNone(setup.dry_matter_method_to_set({"dry_matter_testing": 0}, None, tagged_or_samples))

	def test_the_contract_default_when_available(self):
		try:
			from upande_production.production.logic.crop_properties import dry_matter_method_default
		except ImportError:
			self.skipTest("crop_properties module not merged yet")
		self.assertEqual(setup.dry_matter_method_to_set({"dry_matter_testing": 1, "tree_yield_model": 1}, None,
			dry_matter_method_default), "Tagged fruit")
		self.assertEqual(setup.dry_matter_method_to_set({"dry_matter_testing": 1}, None, dry_matter_method_default), "Samples")


class TestStemLengths(unittest.TestCase):
	def test_value_is_the_length_in_cm_as_text(self):
		self.assertEqual(setup.stem_length_value("60"), "60")
		self.assertEqual(setup.stem_length_value("60 cm"), "60")
		self.assertEqual(setup.stem_length_value("72.5CM"), "72.5")
		self.assertEqual(setup.stem_length_value("Short"), "Short")

	def test_ordered_shortest_first_and_distinct(self):
		self.assertEqual(setup.order_stem_lengths(["90", "40 cm", "60", "60cm", "Long", "100", "Bud"]),
			["40", "60", "90", "100", "Bud", "Long"])
		self.assertEqual(setup.order_stem_lengths([]), [])


class TestDerivedFlags(unittest.TestCase):
	def test_only_properties_still_off(self):
		signals = {"has_stem_lengths": True, "has_cut_stages": True, "harvested_in_containers": False, "has_head_size": True}
		self.assertEqual(setup.derived_flags({"has_cut_stages": 1}, signals), {"has_stem_lengths": 1, "has_head_size": 1})
		self.assertEqual(setup.derived_flags({}, {}), {})


if __name__ == "__main__":
	unittest.main()
