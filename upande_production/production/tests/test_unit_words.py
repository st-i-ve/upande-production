import unittest

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.logic import unit_words
from upande_production.production.logic.unit_words import derive_words, most_common, pluralise
from upande_production.production.setup.unit_types import unambiguous_primaries


def u(name, kind, parent=None):
	return {"name": name, "unit_type": kind, "parent": parent}


class TestUnitWordsPure(unittest.TestCase):
	"""The words a section's dashboards use, from its units' primary type (no database)."""

	def test_pluralise(self):
		self.assertEqual(pluralise("Greenhouse"), "Greenhouses")
		self.assertEqual(pluralise("Pivot Block"), "Pivot Blocks")
		self.assertEqual(pluralise("Nursery"), "Nurseries")
		self.assertEqual(pluralise("Bay"), "Bays")
		self.assertEqual(pluralise("Pens"), "Pens")
		self.assertEqual(pluralise(""), "")

	def test_most_common_prefers_on_a_tie(self):
		self.assertEqual(most_common(["A", "B", "B"]), "B")
		self.assertEqual(most_common(["B", "A"]), "A")
		self.assertEqual(most_common(["B", "A"], prefer="B"), "B")
		self.assertIsNone(most_common([None, ""]))

	def test_no_primary_keeps_the_typed_labels(self):
		typed = {"unit_label": "Block", "parent_unit_label": "Pivot", "sub_unit_label": None}
		w = derive_words([u("G1", "Greenhouse")], set(), typed)
		self.assertEqual((w["unit_label"], w["parent_unit_label"], w["sub_unit_label"]), ("Block", "Pivot", None))
		self.assertEqual(w["unit_label_plural"], "Blocks")
		self.assertIsNone(w["primary_unit_type"])

	def test_neutral_word_when_nothing_is_known(self):
		w = derive_words([], set(), {})
		self.assertEqual((w["unit_label"], w["unit_label_plural"]), ("Unit", "Units"))

	def test_words_from_the_primary_units(self):
		units = [
			u("Farm A", "Farm"),
			u("GH1", "Greenhouse", "Farm A"), u("GH2", "Greenhouse", "Farm A"),
			u("B1", "Bed", "GH1"), u("B2", "Bed", "GH1"), u("B3", "Bed", "GH2"),
		]
		w = derive_words(units, {"Greenhouse", "Pond"}, {"unit_label": "Block", "parent_unit_label": None, "sub_unit_label": None})
		self.assertEqual(w["unit_label"], "Greenhouse")
		self.assertEqual(w["unit_label_plural"], "Greenhouses")
		self.assertEqual(w["parent_unit_label"], "Farm")
		self.assertEqual(w["sub_unit_label"], "Bed")
		self.assertEqual(w["primary_unit_type"], "Greenhouse")

	def test_most_common_primary_type_wins(self):
		units = [u("P1", "Pond"), u("P2", "Pond"), u("G1", "Greenhouse")]
		self.assertEqual(derive_words(units, {"Pond", "Greenhouse"}, {})["unit_label"], "Pond")

	def test_section_without_primary_units_falls_back(self):
		typed = {"unit_label": "Pivot Block", "parent_unit_label": "Pivot", "sub_unit_label": None}
		w = derive_words([u("PV1", "Pivot"), u("PB1", "Pivot Block", "PV1")], {"Greenhouse"}, typed)
		self.assertEqual((w["unit_label"], w["parent_unit_label"]), ("Pivot Block", "Pivot"))
		self.assertIsNone(w["primary_unit_type"])

	def test_sub_word_skips_primary_children(self):
		units = [u("B1", "Block"), u("B2", "Block", "B1"), u("R1", "Row", "B1")]
		w = derive_words(units, {"Block"}, {"sub_unit_label": "Bed"})
		self.assertEqual(w["sub_unit_label"], "Row")

	def test_unambiguous_defaults(self):
		self.assertEqual(unambiguous_primaries([u("F", "Farm"), u("GH1", "Greenhouse", "F"), u("B", "Bed", "GH1")]), ["Greenhouse"])
		self.assertEqual(unambiguous_primaries([u("B1", "Block")]), ["Block"])
		# a Block under a Pivot is not unambiguous
		self.assertEqual(unambiguous_primaries([u("PV", "Pivot"), u("B1", "Block", "PV"), u("B2", "Block")]), [])
		self.assertEqual(unambiguous_primaries([u("PV", "Pivot"), u("PB", "Pivot Block", "PV")]), [])


class TestUnitWordsBootstrap(IntegrationTestCase):
	"""The bootstrap's unit_label follows the section's primary units. Rolls back."""

	def setUp(self):
		if not frappe.db.has_column("Production Unit Type", "is_primary"):
			self.skipTest("migrate first: Production Unit Type > is_primary")
		frappe.set_user("Administrator")

	def test_bootstrap_and_unit_rows_follow_the_primary_type(self):
		from upande_production.api import production as api

		for t in ("Zz Pond", "Zz Cage"):
			if not frappe.db.exists("Production Unit Type", t):
				frappe.get_doc({"doctype": "Production Unit Type", "unit_type_name": t}).insert()
		sec = frappe.get_doc({"doctype": "Production Section", "crop_name": "Zz Fish Section", "crop_key": "zz-fish",
			"unit_label": "Block"}).insert()
		pond = frappe.get_doc({"doctype": "Production Unit", "unit_name": "Zz Pond 1", "crop": sec.name,
			"unit_type": "Zz Pond", "is_group": 1}).insert()
		frappe.get_doc({"doctype": "Production Unit", "unit_name": "Zz Cage 1", "crop": sec.name,
			"unit_type": "Zz Cage", "parent_production_unit": pond.name}).insert()

		def row():
			return next(c for c in api.get_bootstrap()["crops"] if c["name"] == sec.name)

		if not unit_words.primary_types():
			self.assertEqual(row()["unit_label"], "Block")  # no type primary: the typed label, as before
		t = frappe.get_doc("Production Unit Type", "Zz Pond")
		t.is_primary = 1
		t.save()
		self.assertEqual(frappe.db.get_value("Production Unit", pond.name, "is_primary_unit"), 1)
		r = row()
		self.assertEqual((r["unit_label"], r["unit_label_plural"], r["sub_unit_label"]), ("Zz Pond", "Zz Ponds", "Zz Cage"))
		units = {x["name"]: x for x in api._unit_rows(sec.name)}
		self.assertEqual((units[pond.name]["is_primary"], units["Zz Cage 1"]["is_primary"]), (1, 0))
