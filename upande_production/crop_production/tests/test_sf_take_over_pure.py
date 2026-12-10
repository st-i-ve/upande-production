"""Pure tests for the summer-flowers take-over defects the live-data stress test found (no site):
python -m unittest upande_production.crop_production.tests.test_sf_take_over_pure

The integration side (live-shaped records on a site) is test_sf_take_over.py."""

import os
import unittest

from upande_production import install

APP = os.path.dirname(install.__file__)


def _read(*parts):
	with open(os.path.join(APP, *parts)) as f:
		return f.read()


class TestVersionStatus(unittest.TestCase):
	"""Every live version carries workflow_state "Draft"; the version workflow is retired."""

	def test_draft_workflow_state_does_not_demote(self):
		from upande_production.crop_production.doctype.crop_protocol_version.crop_protocol_version import (
			status_from_workflow,
		)

		self.assertEqual(status_from_workflow("Active", "Draft"), "Active")
		self.assertEqual(status_from_workflow("Active", "Pending Approval"), "Active")
		self.assertEqual(status_from_workflow("Superseded", "Draft"), "Superseded")
		self.assertEqual(status_from_workflow("Superseded", "Active"), "Superseded")
		# the forward moves still follow the workflow
		self.assertEqual(status_from_workflow("Draft", "Pending Approval"), "Pending Approval")
		self.assertEqual(status_from_workflow("Pending Approval", "Active"), "Active")
		self.assertEqual(status_from_workflow("Pending Approval", "Draft"), "Draft")  # a rejection
		self.assertEqual(status_from_workflow("Draft", None), "Draft")
		self.assertEqual(status_from_workflow(None, None), None)
		self.assertEqual(status_from_workflow("Draft", "Approved"), "Draft")  # not a version state

	def test_align_patch_is_held_back_and_registered(self):
		path = "upande_production.patches.align_protocol_version_workflow_state"
		self.assertIn(path, install.INSTALL_PATCHES)
		self.assertIn(path, install.DEFERRED_PATCHES)
		self.assertIn(path, _read("patches.txt"))
		src = _read("patches", "align_protocol_version_workflow_state.py")
		self.assertIn("coexistence.held_back(", src.split("\ndef execute():\n", 1)[1])


class _Row(dict):
	__getattr__ = dict.get


class TestBedAllocation(unittest.TestCase):
	"""PLC-2026-00097 (Cancelled, 116 beds asked, 4 allocated) became 116 rows on a plain save."""

	def setUp(self):
		from upande_production.crop_production.doctype.planting_calendar import planting_calendar as pc

		self.pc = pc

	def test_when_to_allocate(self):
		before = _Row(beds=116, block="B")
		self.assertFalse(self.pc.allocation_needed("Cancelled", 4, before, 116, "B"))
		self.assertFalse(self.pc.allocation_needed("Cancelled", 0, None, 116, "B"))
		# nothing changed: the allocation stands, short or not
		self.assertFalse(self.pc.allocation_needed("Draft", 1, _Row(beds=3, block="B"), 3, "B"))
		# a new planting, beds or block changed, or none allocated yet
		self.assertTrue(self.pc.allocation_needed("Draft", 0, None, 3, "B"))
		self.assertTrue(self.pc.allocation_needed("Draft", 1, _Row(beds=3, block="B"), 4, "B"))
		self.assertTrue(self.pc.allocation_needed("Approved", 3, _Row(beds=3, block="A"), 3, "B"))
		self.assertTrue(self.pc.allocation_needed("Draft", 0, _Row(beds=3, block="B"), 3, "B"))
		self.assertFalse(self.pc.allocation_needed("Draft", 0, _Row(beds=0, block="B"), 0, "B"))

	def test_merge_keeps_rows_and_tops_up(self):
		existing = [_Row(bed="B-117", bed_number=117, plants=10), _Row(bed="B-118", bed_number=118, plants=10)]
		free = [_Row(name="B-1", bed=1), _Row(name="B-2", bed=2), _Row(name="B-117", bed=117)]
		kept, added = self.pc.merge_allocation(existing, 3, free, {"B-117", "B-118", "B-1", "B-2"})
		self.assertEqual([r.bed for r in kept], ["B-117", "B-118"])
		self.assertEqual([b.name for b in added], ["B-1"])

	def test_merge_trims_the_unrooted_surplus_and_drops_other_blocks(self):
		existing = [_Row(bed="A-1", bed_number=1), _Row(bed="B-5", bed_number=5, actual_uproot_date="2026-01-01"),
			_Row(bed="B-6", bed_number=6), _Row(bed="B-7", bed_number=7)]
		kept, added = self.pc.merge_allocation(existing, 2, [], {"B-5", "B-6", "B-7"})
		self.assertEqual([r.bed for r in kept], ["B-5", "B-6"])  # the uprooted row is history: always kept
		self.assertEqual(added, [])
		kept, _added = self.pc.merge_allocation(existing, 0, [], {"B-5", "B-6", "B-7"})
		self.assertEqual([r.bed for r in kept], ["B-5"])

	def test_beds_follow_only_a_live_planting(self):
		self.assertFalse(self.pc.writes_beds("Cancelled"))
		self.assertFalse(self.pc.writes_beds("Draft"))
		self.assertFalse(self.pc.writes_beds(None))
		for status in ("Pending Approval", "Approved", "Planted", "Uprooted"):
			self.assertTrue(self.pc.writes_beds(status), status)

	def test_coverage_only_when_the_planting_stands_or_stood(self):
		self.assertFalse(self.pc.touches_coverage("Draft", "Draft", "B", "B"))
		self.assertFalse(self.pc.touches_coverage("Cancelled", "Cancelled", "B", "B"))
		self.assertFalse(self.pc.touches_coverage("Cancelled", None, "B", None))
		self.assertTrue(self.pc.touches_coverage("Approved", "Approved", "B", "B"))
		self.assertTrue(self.pc.touches_coverage("Cancelled", "Approved", "B", "B"))
		self.assertFalse(self.pc.touches_coverage("Draft", "Draft", "B", "A"))  # a draft never stood anywhere
		self.assertTrue(self.pc.touches_coverage("Approved", "Approved", "B", "A"))


class V:
	def __init__(self, **kw):
		self.__dict__.update(kw)


class TestNoOpSave(unittest.TestCase):
	"""A save with no input change leaves the stored record as it was (live's figures)."""

	def test_planting_area_off_the_density(self):
		from upande_production.summer_flowers.protocol_math import planting_area_ha

		# PLC-2026-00193: 7,600 plants at 8 a m2, no bed size: live holds 0.095 ha
		self.assertAlmostEqual(planting_area_ha(V(plants_per_sqm_net=8, sqm_net_per_bed=0), 7600, 1), 0.095)
		self.assertAlmostEqual(planting_area_ha(V(plants_per_sqm_net=0, sqm_net_per_bed=50), 0, 4), 0.02)
		self.assertEqual(planting_area_ha(V(), 0, 0), 0)

	def test_no_pinch_no_pinch_date(self):
		import datetime

		from upande_production.crop_production.doctype.planting_calendar.planting_calendar import pinch_date_for

		planted = datetime.date(2026, 11, 30)
		self.assertIsNone(pinch_date_for(planted, 0))
		self.assertIsNone(pinch_date_for(planted, None))
		self.assertEqual(str(pinch_date_for(planted, 2)), "2026-12-14")

	def test_uproot_deviation_keeps_an_approved_farm_date(self):
		from upande_production.summer_flowers.crop_cycle import uproot_deviation_days, uproot_end

		# CC-Bondet - Block 10A1-2025W39: the block register says 2027-03-24, the protocol 2027-02-10,
		# signed off: 42 days, kept on a plain save
		self.assertEqual(uproot_deviation_days(None, "2027-03-24", "2027-02-10", "dev@upande.com"), 42)
		# not signed off: the farm's date is a note, not a deviation (575 live cycles hold 0)
		self.assertEqual(uproot_deviation_days(None, "2027-03-24", "2027-02-10", None), 0)
		self.assertEqual(uproot_deviation_days(None, None, "2027-02-10", "x"), 0)
		self.assertEqual(uproot_deviation_days("2027-02-20", "2027-03-24", "2027-02-10", "x"), 10)
		self.assertIsNone(uproot_deviation_days("2027-02-20", None, None, None))
		# the flush schedule ends where the crop comes out: the actual, the signed-off farm date, the protocol's
		self.assertEqual(str(uproot_end("2027-01-01", "2027-05-22", "2027-07-15", "x")), "2027-01-01")
		self.assertEqual(str(uproot_end(None, "2027-05-22", "2027-07-15", "x")), "2027-05-22")
		self.assertEqual(str(uproot_end(None, "2027-05-22", "2027-07-15", None)), "2027-07-15")
		self.assertIsNone(uproot_end(None, None, None, None))

	def test_block_ledger_written_only_when_its_inputs_change(self):
		from upande_production.summer_flowers.crop_cycle import ledger_changed

		now = {"custom_block": "B", "custom_beds_planted": 3, "variety": "V", "custom_live_plant_count": 10}
		self.assertTrue(ledger_changed(now, None))
		self.assertFalse(ledger_changed(now, dict(now)))
		self.assertTrue(ledger_changed(now, dict(now, custom_beds_planted=4)))
		self.assertTrue(ledger_changed(now, dict(now, custom_block="A")))
		self.assertTrue(ledger_changed(dict(now, custom_actual_uproot_date="2026-01-01"), now))
		# what the save recomputes from the dates is not an input: the age does not move the ledger
		self.assertFalse(ledger_changed(dict(now, custom_plant_age_weeks=63), dict(now, custom_plant_age_weeks=57)))

	def test_block_row_kept_when_it_already_says_the_same(self):
		from upande_production.summer_flowers.crop_cycle import ledger_row_matches

		row = _Row(from_bed=1, to_bed=24, variety="110252", planting_date="2024-09-10", bed_length=6.4714,
			bed_width=6.4714, plants_per_sqm=16.00039797, crop_cycle="CC-2026-0013")
		want = {"beds": 24, "variety": "110252", "planting_date": "2024-09-10", "bed_length": 6.4714,
			"bed_width": 6.4714, "plants_per_sqm": 16082 / 1005.1}
		self.assertTrue(ledger_row_matches(row, want))
		self.assertFalse(ledger_row_matches(row, dict(want, beds=25)))
		self.assertFalse(ledger_row_matches(row, dict(want, variety="1")))
		self.assertFalse(ledger_row_matches(row, dict(want, plants_per_sqm=12)))


if __name__ == "__main__":
	unittest.main()
