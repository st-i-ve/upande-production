"""The harvest containers patch: crates and buckets become one "Harvested in containers" property."""

import unittest

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.patches import harvest_containers as patch

FC = "Production Field Crop"


class TestPatchPure(unittest.TestCase):
	def test_crates(self):
		row = {"harvested_in_crates": 1, "avg_kg_per_crate": 18, "harvest_uom": None}
		self.assertEqual(patch.crop_update(row), {"harvested_in_containers": 1, "harvest_container": "Crate",
			"content_per_container": 18, "harvest_uom": "Kg"})

	def test_buckets(self):
		row = {"harvested_in_buckets": 1, "stems_per_bucket": 120}
		self.assertEqual(patch.crop_update(row), {"harvested_in_containers": 1, "harvest_container": "Bucket",
			"content_per_container": 120, "harvest_uom": "Stems"})

	def test_only_unset_values_and_own_unit_kept(self):
		row = {"harvested_in_crates": 1, "avg_kg_per_crate": 20, "harvest_uom": "Pieces", "harvested_in_containers": 1,
			"harvest_container": "Crate", "content_per_container": 20}
		self.assertEqual(patch.crop_update(row), {})  # a second run changes nothing
		self.assertEqual(patch.crop_update({"harvested_in_crates": 1, "harvest_uom": "Pieces"}),
			{"harvested_in_containers": 1, "harvest_container": "Crate"})
		self.assertEqual(patch.crop_update({"harvested_in_crates": 0, "harvested_in_buckets": 0}), {})

	def test_sub_crop_override(self):
		self.assertEqual(patch.sub_crop_override({"harvested_in_crates": "No", "harvested_in_buckets": "Yes"}), "Yes")
		self.assertEqual(patch.sub_crop_override({"harvested_in_crates": "No"}), "No")
		self.assertIsNone(patch.sub_crop_override({"harvested_in_crates": ""}))
		self.assertIsNone(patch.sub_crop_override({"harvested_in_crates": "Yes", "harvested_in_containers": "No"}))


class TestPatchOnSite(IntegrationTestCase):
	"""Runs on a site that still carries the old columns (a migrated site); a fresh site has none to read."""

	def setUp(self):
		if not (frappe.db.has_column(FC, "harvested_in_crates") and frappe.db.has_column(FC, "harvested_in_buckets")
				and frappe.db.has_column(FC, "stems_per_bucket")):
			self.skipTest("the old columns are not on this site")
		for u in ("Bunch", "Kg"):
			if not frappe.db.exists("UOM", u):
				frappe.get_doc({"doctype": "UOM", "uom_name": u}).insert()
		group = frappe.db.get_value("Production Crop Group", {}) or frappe.get_doc({"doctype": "Production Crop Group",
			"group_name": "Test HCP Group"}).insert().name
		self.crate = frappe.get_doc({"doctype": FC, "crop_name": "Test HCP Crate", "crop_group": group, "harvest_uom": "Kg"}).insert().name
		self.bucket = frappe.get_doc({"doctype": FC, "crop_name": "Test HCP Bucket", "crop_group": group, "harvest_uom": "Kg"}).insert().name
		self.mine = frappe.get_doc({"doctype": FC, "crop_name": "Test HCP Mine", "crop_group": group, "harvest_uom": "Kg",
			"harvested_in_containers": 1, "harvest_container": "Bunch", "content_per_container": 5}).insert().name
		frappe.db.sql(f"update `tab{FC}` set harvested_in_crates = 1, avg_kg_per_crate = 17 where name = %s", self.crate)
		frappe.db.sql(f"update `tab{FC}` set harvested_in_buckets = 1, stems_per_bucket = 150, harvest_uom = null where name = %s",
			self.bucket)
		frappe.db.sql(f"update `tab{FC}` set harvested_in_crates = 1, avg_kg_per_crate = 30 where name = %s", self.mine)

	def _row(self, name):
		return frappe.db.get_value(FC, name, ["harvested_in_containers", "harvest_container", "content_per_container",
			"harvest_uom"], as_dict=True)

	def test_migrates_and_is_idempotent(self):
		patch.execute()
		c, b, m = self._row(self.crate), self._row(self.bucket), self._row(self.mine)
		self.assertEqual((c.harvested_in_containers, c.harvest_container, c.content_per_container), (1, "Crate", 17))
		self.assertEqual((b.harvested_in_containers, b.harvest_container, b.content_per_container, b.harvest_uom),
			(1, "Bucket", 150, "Stems"))
		self.assertTrue(frappe.db.exists("UOM", "Stems"))
		# a crop already set up by hand keeps its own container and content
		self.assertEqual((m.harvest_container, m.content_per_container), ("Bunch", 5))
		before = [self._row(n) for n in (self.crate, self.bucket, self.mine)]
		patch.execute()
		self.assertEqual(before, [self._row(n) for n in (self.crate, self.bucket, self.mine)])
