"""Greenhouse convergence phase 1: the pure parts (no site). Bed ranges and conflicts, the crop group rule, block
units, protocol and cycle copy mapping, and the shipped fields / patch list contracts."""

import json
import os
import unittest
from datetime import date
from unittest import mock

from upande_production import install
from upande_production.production.logic import (
	cycle_beds,
	flower_cycle_copy,
	flower_groups,
	greenhouse_units,
	protocol_copy,
)

APP = os.path.dirname(install.__file__)


def _fields(path):
	with open(os.path.join(APP, path)) as fh:
		return {f["fieldname"]: f for f in json.load(fh)["fields"]}


class TestBedRanges(unittest.TestCase):
	def test_parse(self):
		self.assertEqual(cycle_beds.parse_range("1-3, 7"), ([1, 2, 3, 7], {}))
		self.assertEqual(cycle_beds.parse_range("5-3; 9"), ([3, 4, 5, 9], {}))
		self.assertEqual(cycle_beds.parse_range("1–4"), ([1, 2, 3, 4], {}))
		self.assertEqual(cycle_beds.parse_range(""), ([], {}))
		self.assertEqual(cycle_beds.parse_range(None), ([], {}))

	def test_part_beds(self):
		self.assertEqual(cycle_beds.parse_range("1-3.5"), ([1, 2, 3], {3: 0.5}))
		self.assertEqual(cycle_beds.parse_range("4.25"), ([4], {4: 0.25}))

	def test_bad_ranges(self):
		with self.assertRaises(ValueError):
			cycle_beds.parse_range("1-x")
		with self.assertRaises(ValueError):
			cycle_beds.parse_range("1-5000")

	def test_compact(self):
		self.assertEqual(cycle_beds.compact([7, 1, 2, 3, 3]), "1-3, 7")
		self.assertEqual(cycle_beds.compact([4]), "4")
		self.assertEqual(cycle_beds.compact([]), "")
		self.assertEqual(cycle_beds.compact(cycle_beds.parse_range("1-12, 15, 17-18")[0]), "1-12, 15, 17-18")

	def test_overlaps(self):
		others = {"CYC-1": {1, 2, 3}, "CYC-2": {10, 11}, "CYC-3": set()}
		self.assertEqual(cycle_beds.overlaps([3, 4, 10], others), {"CYC-1": [3], "CYC-2": [10]})
		self.assertEqual(cycle_beds.overlaps([5], others), {})
		self.assertEqual(cycle_beds.overlaps([], others), {})

	def test_import_keeps_rows_and_counts_them(self):
		doc = mock.MagicMock()
		doc.flags = {"in_cycle_import": True}
		doc.get.side_effect = lambda k: {"beds": [{"bed": "B1"}, {"bed": "B2"}], "bed_range": "1-9"}.get(k)
		cycle_beds.validate(doc)
		self.assertEqual(doc.bed_count, 2)
		doc.get.side_effect = lambda k: {"beds": [], "bed_range": "1-9, 12"}.get(k)
		doc.bed_range = "1-9, 12"
		cycle_beds.validate(doc)
		self.assertEqual(doc.bed_count, 10)

	def test_no_beds_is_zero(self):
		doc = mock.MagicMock()
		doc.flags = {}
		doc.get.side_effect = lambda k: None
		cycle_beds.validate(doc)
		self.assertEqual(doc.bed_count, 0)


class TestCropGroupRule(unittest.TestCase):
	GROUPS = {"Summer Flowers", "Roses", "Avocado"}

	def test_child_of_a_group_is_its_crop(self):
		self.assertEqual(flower_groups.resolve("Eryngium", "Summer Flowers", self.GROUPS), ("Summer Flowers", "Eryngium", None))
		self.assertEqual(flower_groups.resolve("Solidago", "Summer Flowers", self.GROUPS), ("Summer Flowers", "Solidago", None))

	def test_roses_map_to_one_group_with_sub_crops(self):
		self.assertEqual(flower_groups.resolve("Rosa large flowered", "Summer Flowers", self.GROUPS), ("Roses", "Roses", "Standard"))
		self.assertEqual(flower_groups.resolve("Rosa small flowered", "Summer Flowers", self.GROUPS), ("Roses", "Roses", "Spray"))

	def test_no_guessing(self):
		self.assertIsNone(flower_groups.resolve("Summer Flowers", "All Item Groups", self.GROUPS))
		self.assertIsNone(flower_groups.resolve("Fertilisers", "All Item Groups", self.GROUPS))
		self.assertIsNone(flower_groups.resolve(None, None, self.GROUPS))

	def test_folds_target_roses(self):
		self.assertEqual(flower_groups.SECTION_FOLDS["Standard Roses"], ("Roses", "Roses", "Standard"))
		self.assertEqual(flower_groups.SECTION_FOLDS["Spray Roses"], ("Roses", "Roses", "Spray"))
		# a folded group is never a target
		targets = {t[0] for t in list(flower_groups.CROP_MAP.values()) + list(flower_groups.SECTION_FOLDS.values())}
		self.assertFalse(targets & set(flower_groups.SECTION_FOLDS))


class TestBlockUnits(unittest.TestCase):
	def test_area(self):
		self.assertEqual(greenhouse_units.area_ha(0.175, 1750), 0.175)
		self.assertEqual(greenhouse_units.area_ha(None, 1750), 0.175)
		self.assertEqual(greenhouse_units.area_ha(None, None), 0)

	def test_group_of_a_block(self):
		self.assertEqual(greenhouse_units.block_group("Summer Flowers", 0), "Summer Flowers")
		self.assertEqual(greenhouse_units.block_group(None, 1), "Summer Flowers")
		self.assertEqual(greenhouse_units.block_group(None, 0), "Roses")

	def test_status(self):
		self.assertEqual(greenhouse_units.unit_status(True), "Active")
		self.assertEqual(greenhouse_units.unit_status(False), "Fallow")


class TestProtocolCopy(unittest.TestCase):
	def test_statuses(self):
		for s in ("Draft", "Pending Approval", "Active", "Superseded"):
			self.assertEqual(protocol_copy.status_of_version(s), s)
		self.assertEqual(protocol_copy.status_of_version("Odd"), "Draft")
		self.assertEqual(protocol_copy.status_of_protocol("Approved"), "Active")
		self.assertEqual(protocol_copy.status_of_protocol("Pending Approval"), "Pending Approval")
		self.assertEqual(protocol_copy.status_of_protocol(None), "Draft")

	def test_names(self):
		self.assertEqual(protocol_copy.copy_name("Eryngium Orion Questar-Bondet", 2), "Eryngium Orion Questar-Bondet v2")
		self.assertEqual(protocol_copy.copy_name("110402-Carzan Ks"), "110402-Carzan Ks")

	def test_figures(self):
		f = protocol_copy.figures({"plants_per_sqm_net": 16, "plants_per_bed": 800, "sqm_net_per_bed": 50,
			"life_expectancy_years": 0, "productive_life_years": 2.5})
		self.assertEqual(f, {"plants_per_m2": 16.0, "plants_per_bed": 800, "net_bed_m2": 50.0, "lifespan_years": 2.5})
		self.assertEqual(protocol_copy.figures({"plants_per_sqm": 7})["plants_per_m2"], 7.0)


class TestCycleCopy(unittest.TestCase):
	def test_status(self):
		self.assertEqual(flower_cycle_copy.new_status("Ended", True), "Closed")
		self.assertEqual(flower_cycle_copy.new_status("Active", False), "Active")
		self.assertEqual(flower_cycle_copy.new_status("Active", True), "Harvesting")
		self.assertEqual(flower_cycle_copy.new_status("Partially Uprooted", False), "Active")
		self.assertEqual(flower_cycle_copy.new_status("Planned", False), "Planned")

	def test_forecast_weeks(self):
		flushes = [{"harvest_date": "2026-05-16", "expected_stems": 5000},  # a Saturday: week of Mon 11 May
			{"harvest_date": "2026-05-11", "expected_stems": 223}, {"harvest_date": None, "expected_stems": 9}]
		targets = [{"week_start_date": "2026-05-11", "target_stems": 100}, {"week_start_date": "2026-05-11", "target_stems": 50},
			{"week_start_date": "2026-06-01", "target_stems": 70}]
		weeks = flower_cycle_copy.forecast_weeks(flushes, targets)
		self.assertEqual(weeks, [
			{"week_start": date(2026, 5, 11), "generated_qty": 5223, "overridden": 1, "override_qty": 150},
			{"week_start": date(2026, 6, 1), "generated_qty": 0, "overridden": 1, "override_qty": 70},
		])
		self.assertEqual(flower_cycle_copy.forecast_weeks([], []), [])

	def test_royalty_stays_behind(self):
		import inspect

		self.assertNotIn("royalty", inspect.getsource(flower_cycle_copy.build))
		self.assertNotIn("biological_asset", inspect.getsource(flower_cycle_copy.build))


class TestShippedContract(unittest.TestCase):
	def test_cycle_fields(self):
		f = _fields("production/doctype/production_crop_cycle/production_crop_cycle.json")
		self.assertEqual(f["beds"]["fieldtype"], "Table")
		self.assertEqual(f["beds"]["options"], "Crop Cycle Bed")  # the existing child table, no new doctype
		self.assertEqual(f["bed_range"]["fieldtype"], "Data")
		self.assertEqual(f["bed_count"]["fieldtype"], "Int")
		self.assertEqual(f["plants_standing"]["fieldtype"], "Int")
		self.assertEqual(f["legacy_crop_cycle"]["options"], "Crop Cycle")
		self.assertTrue(f["legacy_crop_cycle"]["unique"] and f["legacy_crop_cycle"]["read_only"])

	def test_protocol_source_links(self):
		f = _fields("production/doctype/production_protocol/production_protocol.json")
		self.assertEqual(f["legacy_crop_protocol"]["options"], "Crop Protocol")
		self.assertEqual(f["legacy_crop_protocol_version"]["options"], "Crop Protocol Version")
		self.assertTrue(f["legacy_crop_protocol_version"]["unique"])

	def test_shared_back_links(self):
		from upande_production.production.setup import shared_fields

		made = {(dt, f["fieldname"]): target for dt, target, f in shared_fields.LINKED_FIELDS}
		self.assertEqual(made[("Crop Cycle", "production_crop_cycle")], "Production Crop Cycle")
		self.assertEqual(made[("Planting Calendar", "cycle")], "Production Crop Cycle")

	def test_patches_listed_in_order_and_run_at_install(self):
		with open(os.path.join(APP, "patches.txt")) as fh:
			lines = [ln.strip() for ln in fh if ln.strip() and not ln.startswith(("#", "["))]
		self.assertEqual(lines, list(install.INSTALL_PATCHES))
		ours = ["upande_production.patches." + p for p in
			("flower_crop_groups", "greenhouse_units", "copy_crop_protocols", "copy_flower_cycles")]
		self.assertEqual([p for p in lines if p in ours], ours)
		self.assertTrue(set(ours) <= set(install.AFTER_SYNC_PATCHES))

	def test_imported_units_make_no_cost_centre(self):
		import inspect

		from upande_production.production.doctype.production_unit import production_unit

		self.assertIn("in_cc_sync = True", inspect.getsource(greenhouse_units._insert_unit))
		self.assertNotIn("_ensure_cc", inspect.getsource(production_unit.ProductionUnit.on_update))


if __name__ == "__main__":
	unittest.main()
