import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import getdate

from upande_production.api import production as api
from upande_production.production.logic import key_events


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def flower_fixtures(cls, prefix):
	"""A section, farm, Interval and Continuous varieties, a plain and a Cutback operation, and an Active protocol per
	variety: plain op in week 2, cutback in week 10 (week 8 in later cycles)."""
	if not frappe.db.exists("UOM", "Kg"):
		_make("UOM", uom_name="Kg")
	cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
	if not frappe.db.exists("Farm Type", "Has Blocks"):
		_make("Farm Type", name="Has Blocks")
	cls.farm = _make("Farm", farm_name=f"{prefix} Farm", company=cls.company, abbreviation=f"{prefix}F",
		farm_type=[{"farm_type": "Has Blocks"}])
	cls.crop = _make("Production Section", crop_name=f"{prefix} Crop", crop_key=f"{prefix.lower()}-crop",
		unit_label="Block", yield_uom="Kg")
	if not frappe.db.exists("Item Group", "All Item Groups"):
		_make("Item Group", item_group_name="All Item Groups", is_group=1)
	cls.item = _make("Item", item_code=f"{prefix} Eryngium", item_name=f"{prefix} Eryngium", item_group="All Item Groups",
		stock_uom="Kg", is_stock_item=1).name
	cls.interval = _make("Production Variety", variety_name=f"{prefix} Eryngium", crop=cls.crop.name, item=cls.item,
		harvest_pattern="Interval", harvest_interval_weeks=16, lifespan_years=5).name
	cls.continuous = _make("Production Variety", variety_name=f"{prefix} Rose", crop=cls.crop.name, item=cls.item,
		harvest_pattern="Continuous").name
	cls.weed = _make("Field Operation", crop=cls.crop.name, operation_name=f"{prefix} Weeding", category="Other",
		work_uom="Kg").name
	cls.cut = _make("Field Operation", crop=cls.crop.name, operation_name=f"{prefix} Cutback", category="Pruning",
		work_uom="Kg", role="Cutback").name
	rows = [{"operation": cls.weed, "week": 2}, {"operation": cls.cut, "week": 10, "later_cycle_week": 8}]
	cls.proto = _make("Production Protocol", protocol_name=f"{prefix} Eryngium P", crop=cls.crop.name,
		variety=cls.interval, version_status="Active", key_activities=rows).name
	cls.rose_proto = _make("Production Protocol", protocol_name=f"{prefix} Rose P", crop=cls.crop.name,
		variety=cls.continuous, version_status="Active", key_activities=rows).name


class TestKeyEvents(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		flower_fixtures(cls, "KE")

	def _cycle(self, variety=None, start="2026-01-05", **kw):
		unit = _make("Production Unit", unit_name=f"KE Block {frappe.generate_hash(length=6)}", unit_type="Orchard Block",
			crop=self.crop.name, farm=self.farm.name, company=self.company)
		return _make("Production Crop Cycle", unit=unit.name, crop=self.crop.name, variety=variety or self.interval,
			start_date=start, status=kw.pop("status", "Active"), **kw)

	def test_events_and_projected_next_cycle(self):
		c = self._cycle()
		ev = key_events.key_events(c.name)
		own = [e for e in ev if not e["projected"]]
		ahead = [e for e in ev if e["projected"]]
		self.assertEqual([(e["week"], e["kind"], e["date"], e["status"]) for e in own],
			[(2, "key", "2026-01-12", "actual"), (10, "cutback", "2026-03-09", "actual")])
		# the next cycle starts at the cutback (2026-03-09): week 2 and its later-cycle cutback week 8
		self.assertEqual([(e["cycle_no"], e["week"], e["kind"], e["date"], e["status"]) for e in ahead],
			[(2, 2, "key", "2026-03-16", "proposed"), (2, 8, "cutback", "2026-04-27", "proposed")])
		self.assertEqual({e["from_cycle"] for e in ahead}, {c.name})
		self.assertEqual(len(key_events.key_events(c.name, frm="2026-03-01", to="2026-03-31")), 2)

	def test_assumed_before_schedule_from_and_planned_is_proposed(self):
		c = self._cycle(existing_cycle=1, planting_date="2025-06-02", schedule_from="2026-02-01")
		own = [e for e in key_events.key_events(c.name) if not e["projected"]]
		self.assertEqual([e["status"] for e in own], ["assumed", "actual"])
		p = self._cycle(status="Planned", start="2026-06-01")
		self.assertEqual({e["status"] for e in key_events.key_events(p.name)}, {"proposed"})

	def test_continuous_projects_nothing(self):
		c = self._cycle(variety=self.continuous)
		ev = key_events.key_events(c.name)
		self.assertTrue(ev)
		self.assertFalse([e for e in ev if e["projected"]])
		o = key_events.outlook(c.name, on="2026-02-01")
		self.assertIsNone(o["next_cycle"])
		self.assertFalse(o["can_cut_back"])

	def test_outlook(self):
		c = self._cycle()
		o = key_events.outlook(c.name, on="2026-02-01")
		self.assertEqual(o["week_now"], 4)
		self.assertEqual(o["next_event"]["kind"], "cutback")
		self.assertEqual(o["next_cycle"], {"date": "2026-03-09", "source": "cutback", "name": None, "status": None})
		self.assertTrue(o["auto_advance"])
		self.assertTrue(o["can_cut_back"])
		self.assertEqual(len(o["next_events"]), 2)

	def test_crop_endpoint(self):
		c = self._cycle()
		r = api.cycle_key_events(self.crop.name, frm="2026-01-01", to="2026-01-31")
		mine = [e for e in r["events"] if e["cycle"] == c.name]
		self.assertEqual([(e["operation"], e["date"]) for e in mine], [(self.weed, "2026-01-12")])
		self.assertEqual(getdate(r["events"][0]["date"]) <= getdate(r["events"][-1]["date"]), True)
		self.assertEqual(api.cycle_outlook(c.name)["cycle"], c.name)
