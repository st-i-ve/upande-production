"""Bands and per-crop limits: every former constant is read from a setting, and changing the setting
changes the API output. The removed names are gone from the source."""

import pathlib

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, nowdate

from upande_production.api import fv
from upande_production.api import production as production_api
from upande_production.production.demo import bands_seed, fv_seed, seed
from upande_production.production.logic import bands

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _rows(*spec):
	return [{"min": lo, "max": hi if hi > lo else None, "severity": sev, "label": lab} for lab, lo, hi, sev in spec]


def _fv():
	"""The pivot section, found by its key: a site may have renamed it (Pivots)."""
	return frappe.db.get_value("Production Section", {"crop_key": "fruits-vegetables"}) or "Fruits & Vegetables"


class Isolated(IntegrationTestCase):
	"""Each test starts from the state the class set up and leaves nothing behind."""

	def setUp(self):
		super().setUp()
		frappe.db.savepoint("bands_test")

	def tearDown(self):
		try:
			frappe.db.rollback(save_point="bands_test")
		except Exception:  # an endpoint that returned {"error"} already rolled the whole transaction back
			frappe.db.rollback()
		super().tearDown()


class TestBandMatching(IntegrationTestCase):
	def test_min_included_max_excluded_and_open_end(self):
		rows = _rows(("low", 0, 10, "Critical"), ("mid", 10, 25, "Watch"), ("high", 25, 0, "Good"))
		self.assertEqual(bands.band_for(rows, 0)["label"], "low")
		self.assertEqual(bands.band_for(rows, 9.99)["label"], "low")
		self.assertEqual(bands.band_for(rows, 10)["label"], "mid")
		self.assertEqual(bands.band_for(rows, 1e9)["label"], "high")
		self.assertIsNone(bands.band_for(rows, None))
		self.assertIsNone(bands.band_for([], 5))

	def test_on_target_is_the_lowest_good_row(self):
		rows = _rows(("a", 0, 50, "Critical"), ("b", 90, 125, "Good"), ("c", 125, 0, "Watch"))
		self.assertEqual(bands.on_target_from(rows), 90)
		self.assertIsNone(bands.on_target_from(_rows(("a", 0, 0, "Watch"))))


class TestBandSettings(Isolated):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		seed.seed_core()
		bands_seed.run(commit=False)

	def test_get_bands_endpoint_returns_every_set(self):
		b = production_api.get_bands()
		for s in ("Forecast error", "Estimate accuracy", "Irrigation % of target"):
			self.assertIn(s, b)
		fe = b["Forecast error"]
		self.assertEqual([(r["min"], r["max"], r["severity"]) for r in fe], [(0, 10, "Good"), (10, 25, "Watch"), (25, None, "Critical")])

	def test_editing_a_band_changes_the_output(self):
		rows = [dict(r, band_set="Forecast error") for r in bands.get_bands()["Forecast error"]]
		rows[0]["max"], rows[1]["min"] = 5, 5
		keep = [dict(r, band_set=s) for s, rs in bands.get_bands().items() if s != "Forecast error" for r in rs]
		bands.save_bands(keep + rows)
		self.assertEqual(bands.band_of("Forecast error", 7)["severity"], "Watch")
		self.assertEqual(production_api.get_bands()["Forecast error"][0]["max"], 5)

	def test_seed_does_not_overwrite_edited_sets(self):
		before = bands.get_bands()["Estimate accuracy"]
		self.assertEqual(bands_seed.run(commit=False), [])
		self.assertEqual(bands.get_bands()["Estimate accuracy"], before)

	def test_forecast_summary_carries_the_bands(self):
		crop = frappe.db.get_value("Production Section", {"crop_key": "avocado"})
		r = production_api.forecast_summary(crop)
		self.assertNotIn("error", r)
		self.assertIn("Forecast error", r["bands"])


class TestFvLimits(Isolated):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		seed.seed_core()
		fv_seed.ensure_limits()

	def test_weekly_target_variety_then_crop(self):
		crop = _fv()
		self.assertEqual(fv.weekly_target_mm(), 25.0)
		frappe.db.set_value("Production Section", crop, "irrigation_mm_week", 30)
		self.assertEqual(fv.weekly_target_mm(), 30.0)
		variety = frappe.db.get_value("Production Variety", {"crop": crop}, "name") or frappe.get_doc(
			{"doctype": "Production Variety", "variety_name": "TB Variety", "crop": crop,
			"item": frappe.db.get_value("Item", {}, "name")}).insert().name
		frappe.db.set_value("Production Variety", variety, "irrigation_mm_week", 18)
		self.assertEqual(fv.weekly_target_mm(variety), 18.0)
		frappe.db.set_value("Production Variety", variety, "irrigation_mm_week", 0)
		field_crop = frappe.db.get_value("Production Variety", variety, "field_crop")
		if field_crop:
			# the crop's own target comes before the crop group's
			frappe.db.set_value("Production Field Crop", field_crop, "irrigation_mm_week", 22)
			self.assertEqual(fv.weekly_target_mm(variety), 22.0)
			frappe.db.set_value("Production Field Crop", field_crop, "irrigation_mm_week", 0)
		self.assertEqual(fv.weekly_target_mm(variety), 30.0)

	def test_irrigation_payload_target_and_bands(self):
		r = fv.irrigation()
		self.assertEqual(r["target"]["weekly_mm"], 25.0)
		self.assertIn("Irrigation % of target", r["bands"])
		frappe.db.set_value("Production Section", _fv(), "irrigation_mm_week", 50)
		self.assertEqual(fv.irrigation()["target"]["weekly_mm"], 50.0)

	def test_slice_target_follows_its_variety(self):
		pivots = [{"name": "PV", "area_ha": 10, "slices": [{"name": "PV-1", "area_ha": 5, "item": "X"}, {"name": "PV-2", "area_ha": 5, "item": "X"}]}]
		from frappe.utils import getdate
		a = fv.compute_irrigation([], pivots, getdate("2026-10-12"), getdate("2026-10-25"), 25.0, {"PV-2": 10.0})
		self.assertEqual(a["target_mm"], 50.0)
		self.assertEqual(a["slice_target_mm"], {"PV-1": 50.0, "PV-2": 20.0})

	def test_grades_from_the_crop_table(self):
		crop = frappe.get_doc("Production Section", _fv())
		grades = fv.grade_rules(_fv())
		self.assertEqual([g["grade"] for g in grades][:5], ["Class 1", "Class 2", "Ware", "Seed", "Chats"])
		self.assertTrue(fv.is_top_grade("class 1", grades))
		self.assertTrue(fv.is_top_grade("Premium", grades))
		self.assertFalse(fv.is_top_grade("Ware", grades))
		self.assertFalse(fv.is_top_grade("Class 1", []))
		self.assertEqual(fv.grading()["form"]["default_grades"][:3], ["Class 1", "Class 2", "Ware"])
		crop.grades[1].is_top_grade = 1  # Class 2 now counts as top
		crop.save()
		self.assertTrue(fv.is_top_grade("Class 2", fv.grade_rules(_fv())))

	def test_grading_order_follows_rank(self):
		from frappe.utils import getdate
		logs = [{"unit": "B1", "item": "P", "grading_date": "2026-10-14", "received_kg": 100, "rejects_kg": 0, "reject_reason": None,
				 "lines": [{"grade": "Ware", "kg": 10}, {"grade": "Class 2", "kg": 30}, {"grade": "Class 1", "kg": 60}]}]
		grades = [{"grade": "Class 1", "rank": 1, "is_top": True}, {"grade": "Class 2", "rank": 2, "is_top": False}, {"grade": "Ware", "rank": 3, "is_top": False}]
		g = fv.compute_grading(logs, getdate("2026-10-12"), getdate("2026-10-25"), grades)
		self.assertEqual(g["grades"], ["Class 1", "Class 2", "Ware"])
		self.assertEqual(g["kpis"]["class1_pct"], 60.0)

	def test_removed_constants(self):
		src = (ROOT / "api" / "fv.py").read_text()
		for name in ("DEFAULT_WEEKLY_TARGET_MM", "GRADE_ORDER", "TOP_GRADES", "irrigation_target_mm_week"):
			self.assertNotIn(name, src)


class TestVarietyDialogApi(Isolated):
	def test_irrigation_round_trip(self):
		from upande_production.api import varieties as vapi

		seed.seed_core()
		crop = _fv()
		variety = frappe.db.get_value("Production Variety", {"crop": crop}, "name")
		if not variety:
			self.skipTest("no pivot variety on this site")
		r = vapi.save_variety({"name": variety, "irrigation_mm_week": 18.5})
		self.assertNotIn("error", r)
		v = {x["name"]: x for x in vapi.list_varieties(crop)["varieties"]}[variety]
		self.assertEqual(v["irrigation_mm_week"], 18.5)
		self.assertNotIn("water_bands", v)
