"""getWeekForecast (the roses app's old upande_agriculture path): the week's expected figures from production's
Crop Forecast, in the agriculture response shape. Nothing here commits, so the class rolls back."""

import unittest
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.mobile import week_forecast as wf


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def _call(**body):
	frappe.response["message"] = None
	with patch.object(frappe, "request", SimpleNamespace(get_json=lambda *a, **k: body), create=True):
		wf.getWeekForecast()
	return frappe.response["message"]


class TestWeekForecast(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		for uom in ("Kg", "Stems"):
			if not frappe.db.exists("UOM", uom):
				_make("UOM", uom_name=uom)
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		cls.farm = _make("Farm", farm_name="WF Farm", company=cls.company, abbreviation="WFF",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.other_farm = _make("Farm", farm_name="WF Farm 2", company=cls.company, abbreviation="WFG",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="WF Crop", crop_key="wf-crop", unit_label="Block",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1)
		cls.item = _make("Item", item_code="WF Rose", item_name="WF Rose", item_group="All Item Groups", stock_uom="Stems",
			is_stock_item=1)
		cls.fc = _make("Production Field Crop", crop_name="WF Rose", crop_group="Vegetable Crops", product=cls.item.name,
			harvest_uom="Stems").name
		cls.u1 = _make("Production Unit", unit_name="WF GH 1", crop=cls.crop.name, farm=cls.farm.name, unit_type="Field",
			company=cls.company)
		cls.u2 = _make("Production Unit", unit_name="WF GH 2", crop=cls.crop.name, farm=cls.other_farm.name,
			unit_type="Field", company=cls.company)
		cls.monday = getdate(today()) - timedelta(days=getdate(today()).weekday())
		cls.year, cls.week = cls.monday.isocalendar()[0], cls.monday.isocalendar()[1]
		cls.c1 = _make("Production Crop Cycle", title="WF c1", unit=cls.u1.name, crop=cls.crop.name, item=cls.item.name,
			cycle_type="Season", start_date=add_days(today(), -60), status="Harvesting").name
		cls.c2 = _make("Production Crop Cycle", title="WF c2", unit=cls.u2.name, crop=cls.crop.name, item=cls.item.name,
			cycle_type="Season", start_date=add_days(today(), -60), status="Harvesting").name
		for c in (cls.c1, cls.c2):  # the crop is set past the section's crop list, as test_harvest does
			frappe.db.set_value("Production Crop Cycle", c, "field_crop", cls.fc)
		# u1: generated 1000, overridden to 1200 this week; u2: generated 500, no override
		cls.f1 = cls._forecast(cls.u1.name, cls.c1, [{"week_start": cls.monday, "generated_qty": 1000, "overridden": 1,
			"override_qty": 1200, "note": "Flush early"}, {"week_start": add_days(cls.monday, 7), "generated_qty": 900}])
		cls.f2 = cls._forecast(cls.u2.name, cls.c2, [{"week_start": cls.monday, "generated_qty": 500}])
		_make("Production Harvest", unit=cls.u1.name, crop=cls.crop.name, cycle=cls.c1, field_crop=cls.fc, item=cls.item.name,
			qty=300, uom="Stems", harvest_date=cls.monday)

	@classmethod
	def _forecast(cls, unit, cycle, weeks):
		doc = frappe.get_doc({"doctype": "Crop Forecast", "unit": unit, "cycle": cycle, "crop": cls.crop.name,
			"field_crop": cls.fc, "season": cls.year, "source": "Model", "method": "Per plant", "uom": "Stems", "weeks": weeks})
		doc.flags.forecast_generator = True
		doc.insert(ignore_permissions=True)
		return doc.name

	def test_shape_and_effective_qty(self):
		msg = _call(year=self.year, week=self.week, current_week=self.week, crop=self.crop.name)
		self.assertEqual(set(msg) >= {"status", "total", "start", "filled", "editable", "rows"}, True)
		self.assertEqual((msg["status"], msg["total"], msg["filled"], msg["editable"]), ("success", 2, 1, False))
		rows = {r["greenhouse"]: r for r in msg["rows"]}
		r1 = rows[self.u1.name]
		self.assertEqual(set(r1) >= {"greenhouse", "variety", "projection_name", "flagged", "week"}, True)
		self.assertEqual(set(r1["week"]), {"name", "week_no", "projected_qty", "actual_harvest", "revised_forecast",
			"custom_comment", "editable"})
		self.assertEqual((r1["projection_name"], r1["uom"], r1["cycle"]), (self.f1, "Stems", self.c1))
		self.assertEqual((r1["week"]["projected_qty"], r1["week"]["actual_harvest"], r1["week"]["revised_forecast"],
			r1["week"]["custom_comment"], r1["week"]["week_no"]), (1200, 300, 1200, "Flush early", self.week))
		self.assertEqual((rows[self.u2.name]["week"]["projected_qty"], rows[self.u2.name]["week"]["revised_forecast"]), (500, 0))

	def test_farm_and_block_filters(self):
		by_farm = _call(year=self.year, week=self.week, farm=self.other_farm.name)
		self.assertEqual([r["greenhouse"] for r in by_farm["rows"]], [self.u2.name])
		by_block = _call(year=self.year, week=self.week, greenhouses=[self.u1.name])
		self.assertEqual([r["greenhouse"] for r in by_block["rows"]], [self.u1.name])
		self.assertEqual(_call(year=self.year, week=self.week, block=self.u2.name)["total"], 1)
		self.assertEqual(_call(year=self.year, week=self.week, greenhouses=["No such unit"])["rows"], [])

	def test_flags_last_week_off_forecast_and_pages(self):
		msg = _call(year=self.year, week=self.week, current_week=self.week + 1, crop=self.crop.name, page_length=1)
		self.assertEqual((msg["total"], len(msg["rows"])), (2, 1))
		self.assertTrue(msg["rows"][0]["flagged"])  # off by 10% or more last week: a comment is asked first
		full = {r["greenhouse"]: r for r in _call(year=self.year, week=self.week, current_week=self.week + 1,
			crop=self.crop.name)["rows"]}
		self.assertTrue(full[self.u1.name]["flagged"])  # 300 picked against 1200
		self.assertFalse(_call(year=self.year, week=self.week, current_week=self.week, crop=self.crop.name)["rows"][0]["flagged"])

	def test_needs_year_and_week(self):
		with self.assertRaises(frappe.ValidationError):
			_call(week=self.week)


class TestWeekForecastPure(unittest.TestCase):
	LINES = [
		{"unit": "GH1", "variety": "Avalanche", "forecast": "FC-1", "week_row": "r1", "projected": 100, "actual": 80,
			"revised": 0, "note": "", "uom": "Stems"},
		{"unit": "GH2", "variety": "Explorer", "forecast": "FC-2", "week_row": None, "projected": 50, "actual": 50,
			"revised": 60, "note": "x", "uom": "Stems"},
	]

	def test_rows_flag_search_and_page(self):
		rows = wf.build_rows(self.LINES, 10, 11)
		self.assertEqual([r["greenhouse"] for r in rows], ["GH1", "GH2"])
		self.assertEqual((rows[0]["flagged"], rows[1]["flagged"]), (True, False))
		self.assertEqual(rows[1]["week"]["name"], "week-10")
		self.assertEqual([r["greenhouse"] for r in wf.build_rows(self.LINES, 10, 11, search="explorer")], ["GH2"])
		self.assertEqual([r["greenhouse"] for r in wf.build_rows(self.LINES, 10, 11, off_budget=True)], ["GH1"])
		self.assertEqual(wf.build_rows(self.LINES, 12, 11, off_budget=True), [])  # a week still to come
		out = wf.page(rows, 1, 1, 10)
		self.assertEqual((out["total"], out["start"], out["filled"], [r["greenhouse"] for r in out["rows"]]), (2, 1, 1, ["GH2"]))

	def test_flagged(self):
		self.assertTrue(wf.flagged(100, 90, True))
		self.assertFalse(wf.flagged(100, 91, True))
		self.assertFalse(wf.flagged(100, 0, False))
		self.assertFalse(wf.flagged(0, 10, True))
