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


if __name__ == "__main__":
	unittest.main()
