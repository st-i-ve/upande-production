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


if __name__ == "__main__":
	unittest.main()
