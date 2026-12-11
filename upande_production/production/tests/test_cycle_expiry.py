import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import production as api
from upande_production.production.logic import cycle_expiry as expiry
from upande_production.production.tests.test_key_events import _make, flower_fixtures


class TestCycleExpiry(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		flower_fixtures(cls, "CX")

	def _variety(self, **kw):
		return _make("Production Variety", variety_name=f"CX V {frappe.generate_hash(length=6)}", crop=self.crop.name,
			item=self.item, harvest_pattern=kw.pop("harvest_pattern", "Once"), **kw).name

	def _cycle(self, variety, start="2026-01-05", clear=(), **kw):
		unit = _make("Production Unit", unit_name=f"CX Block {frappe.generate_hash(length=6)}", unit_type="Orchard Block",
			crop=self.crop.name, farm=self.farm.name, company=self.company)
		c = _make("Production Crop Cycle", unit=unit.name, crop=self.crop.name, variety=variety, start_date=start,
			status=kw.pop("status", "Active"), **kw)
		# Whatever the save derived (protocol, harvest window) is cleared where a test wants a later source.
		for f in clear:
			frappe.db.set_value("Production Crop Cycle", c.name, f, None)
		return c.name

	def test_cutback_comes_first(self):
		c = self._cycle(self.interval, protocol=self.proto, expected_harvest_end="2026-12-01")
		r = expiry.cycle_expiry(c, on="2026-03-30")
		self.assertEqual((r["source"], r["expected_end"]), ("cutback", "2026-03-09"))
		self.assertEqual((r["level"], r["overdue_days"], r["missing"]), ("overdue", 21, False))

	def test_harvest_end_then_due_soon(self):
		v = self._variety(weeks_in_ground=10)
		c = self._cycle(v, clear=("protocol",), expected_harvest_end="2026-04-01")
		r = expiry.cycle_expiry(c, on="2026-03-25")
		self.assertEqual((r["source"], r["expected_end"], r["level"], r["overdue_days"]), ("harvest_end", "2026-04-01", "due_soon", 0))
		self.assertEqual(expiry.cycle_expiry(c, on="2026-02-01")["level"], "ok")

	def test_weeks_in_ground_from_planting(self):
		v = self._variety(weeks_in_ground=10, weeks_to_first_harvest=4, harvest_window_weeks=4)
		c = self._cycle(v, clear=("protocol", "expected_harvest_end", "expected_harvest_start"), planting_date="2025-12-29")
		r = expiry.cycle_expiry(c, on="2026-03-10")
		self.assertEqual((r["source"], r["expected_end"], r["level"], r["overdue_days"]), ("weeks_in_ground", "2026-03-09", "overdue", 1))

	def test_harvest_window(self):
		v = self._variety(weeks_to_first_harvest=4, harvest_window_weeks=4)
		c = self._cycle(v, clear=("protocol", "expected_harvest_end", "expected_harvest_start"))
		self.assertEqual(expiry.cycle_expiry(c, on="2026-03-01")["source"], "harvest_window")
		self.assertEqual(expiry.cycle_expiry(c, on="2026-03-01")["expected_end"], "2026-03-02")

	def test_lifespan_from_the_first_cycle(self):
		v = self._variety(harvest_pattern="Continuous", lifespan_years=1)
		first = self._cycle(v, start="2024-01-01", status="Closed", clear=("protocol", "expected_harvest_end", "expected_harvest_start"))
		second = self._cycle(v, start="2025-01-01", clear=("protocol", "expected_harvest_end", "expected_harvest_start"))
		frappe.db.set_value("Production Crop Cycle", second, "previous_cycle", first)
		r = expiry.cycle_expiry(second, on="2025-01-11")
		self.assertEqual((r["source"], r["expected_end"], r["level"], r["overdue_days"]), ("lifespan", "2024-12-31", "overdue", 11))

	def test_missing(self):
		v = self._variety()
		c = self._cycle(v, clear=("protocol", "expected_harvest_end", "expected_harvest_start"))
		r = expiry.cycle_expiry(c, on="2026-03-01")
		self.assertTrue(r["missing"])
		self.assertEqual((r["source"], r["expected_end"], r["level"]), (None, None, "ok"))

	def test_crop_endpoint_lists_running_most_overdue_first(self):
		late = self._cycle(self.interval, protocol=self.proto, start="2025-01-06")
		closed = self._cycle(self.interval, protocol=self.proto, status="Closed")
		rows = api.cycle_expiry(self.crop.name)["rows"]
		names = [r["cycle"] for r in rows]
		self.assertIn(late, names)
		self.assertNotIn(closed, names)
		self.assertEqual([r["overdue_days"] for r in rows], sorted((r["overdue_days"] for r in rows), reverse=True))
		self.assertEqual(api.cycle_expiry(self.crop.name, farm="No Such Farm")["rows"], [])
