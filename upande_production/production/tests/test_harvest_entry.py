"""Harvest by data entry (the default) and scanning as a post-harvest app's add-on.

Entry: per block, cycle and day, containers (a crop harvested in containers) or a weighed quantity, in total or per
picker, optionally for a team -> Harvest Batch -> Harvesting stock entry in the crop's harvest unit, Production
Harvest, picker work drafts with built-in labour only. Scanning: refused without a post-harvest app; with one the
current phone endpoints work, and the app may take them over and link batches to its packhouse.
"""

import unittest
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import harvest as desk
from upande_production.mobile import harvest as api
from upande_production.production.logic import harvest as H, post_harvest
from upande_production.production.tests import post_harvest_fake as fake
from upande_production.production.tests.labour_mode import use_builtin_labour


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestHarvestEntry(IntegrationTestCase):
	"""Nothing here commits, so the class rolls back."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		frappe.set_user("Administrator")
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		for uom in ("Kg", "Crate", "Bucket", "Stems"):
			if not frappe.db.exists("UOM", uom):
				_make("UOM", uom_name=uom)
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		cls.farm = _make("Farm", farm_name="HE Farm", company=cls.company, abbreviation="HEF",
			farm_type=[{"farm_type": "Has Blocks"}])
		# a section harvested in crates (legacy flag) and a section of a crop that is weighed (no container property)
		cls.crop = _make("Production Section", crop_name="HE Crop", crop_key="he-crop", unit_label="Block",
			yield_uom="Kg", enabled=1, harvests_in_crates=1, avg_kg_per_crate=10, uses_crop_cycles=1)
		cls.flat = _make("Production Section", crop_name="HE Weighed", crop_key="he-weighed", unit_label="Field",
			yield_uom="Kg", enabled=1, uses_crop_cycles=1)
		cls.item = _make("Item", item_code="HE Fruit", item_name="HE Fruit", item_group="All Item Groups",
			stock_uom="Kg", is_stock_item=1, valuation_rate=8)
		cls.unit = _make("Production Unit", unit_name="HE Block 1", crop=cls.crop.name, farm=cls.farm.name,
			unit_type="Orchard Block", company=cls.company)
		cls.field = _make("Production Unit", unit_name="HE Field 1", crop=cls.flat.name, farm=cls.farm.name,
			unit_type="Field", company=cls.company)
		cls.cycle = _make("Production Crop Cycle", title="HE c1", unit=cls.unit.name, crop=cls.crop.name, item=cls.item.name,
			cycle_type="Season", start_date=today(), status="Harvesting").name
		cls.field_cycle = _make("Production Crop Cycle", title="HE f1", unit=cls.field.name, crop=cls.flat.name,
			item=cls.item.name, cycle_type="Season", start_date=today(), status="Harvesting").name
		cls.p1, cls.p2, cls.p3 = (cls._emp(n) for n in ("HEPickerA", "HEPickerB", "HEPickerC"))
		cls.team = _make("Harvest Team", team_number="HE-T1", team_leader=cls.p3.name, unit=cls.unit.name,
			harvestors=[{"employee": cls.p1.name}, {"employee": cls.p2.name}])
		cls.warehouse = H.ensure_harvest_warehouse("HE Harvest Store", cls.company)
		frappe.db.set_single_value("Upande Production Settings", "harvest_warehouse", cls.warehouse)

	@classmethod
	def _emp(cls, first):
		return _make("Employee", first_name=first, gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company)

	def setUp(self):
		fake.EVENTS.clear()
		frappe.db.set_single_value("Upande Production Settings", "harvest_warehouse", self.warehouse)
		self._no_app = fake.no_post_harvest_app()
		self._no_app.__enter__()
		self.addCleanup(self._no_app.__exit__, None, None, None)

	def _work(self, batch):
		return {w.employee: (w.qty, w.uom) for w in frappe.get_all("Casual Labour Work", filters={"harvest_batch": batch},
			fields=["employee", "qty", "uom"])}

	# -- entry with containers
	def test_container_total_shared_over_the_team(self):
		res = api.record_harvest_entry(block=self.unit.name, cycle=self.cycle, containers=5, team_id="HE-T1")
		self.assertNotIn("error", res)
		batch = frappe.get_doc("Harvest Batch", res["batch"])
		self.assertEqual((batch.docstatus, batch.entry_mode, batch.container, batch.crate_count, batch.estimated_kg, batch.uom),
			(1, "Entry", "Crate", 5, 50, "Kg"))
		se = frappe.get_doc("Stock Entry", batch.stock_entry)
		self.assertEqual((se.docstatus, se.stock_entry_type, se.items[0].qty, se.items[0].uom, se.items[0].production_crates),
			(1, "Harvesting", 50, "Kg", 5))
		self.assertEqual(frappe.db.get_value("Production Harvest", batch.production_harvest, ["qty", "unit", "cycle"]),
			(50, self.unit.name, self.cycle))
		self.assertEqual(self._work(batch.name), {self.p1.name: (3, "Crate"), self.p2.name: (2, "Crate")})
		self.assertEqual((res["containers"], res["estimated_qty"], res["entry_mode"]), (5, 50, "Entry"))
		self.assertEqual(sorted((p["harvestor"], p["containers"]) for p in res["pickers"]),
			sorted([(self.p1.name, 3), (self.p2.name, 2)]))

	def test_containers_per_picker(self):
		rows = [{"harvestor": self.p1.name, "containers": 4}, {"harvestor": self.p2.name, "containers": 1},
			{"harvestor": self.p3.name, "containers": 0}]
		res = api.record_harvest_entry(block=self.unit.name, rows=frappe.as_json(rows))
		self.assertNotIn("error", res)
		batch = frappe.get_doc("Harvest Batch", res["batch"])
		self.assertEqual((batch.crate_count, batch.estimated_kg, batch.team, batch.cycle), (5, 50, None, self.cycle))
		self.assertEqual(self._work(batch.name), {self.p1.name: (4, "Crate"), self.p2.name: (1, "Crate")})

	def test_entry_with_no_picker_and_no_team_is_nobodys_work(self):
		res = api.record_harvest_entry(block=self.unit.name, containers=2)
		self.assertNotIn("error", res)
		self.assertEqual(frappe.db.get_value("Harvest Batch", res["batch"], "estimated_kg"), 20)
		self.assertEqual(self._work(res["batch"]), {})

	def test_connected_labour_writes_no_drafts(self):
		with mock.patch("upande_production.production.logic.labour.connected", return_value=True):
			res = api.record_harvest_entry(block=self.unit.name, containers=4, team_id="HE-T1")
		self.assertNotIn("error", res)
		self.assertTrue(res["stock_entry"])
		self.assertEqual(self._work(res["batch"]), {})

	# -- weighed entry
	def test_weighed_total_and_per_picker(self):
		res = api.record_harvest_entry(block=self.field.name, qty=12.5, harvestor=self.p1.name)
		self.assertNotIn("error", res)
		batch = frappe.get_doc("Harvest Batch", res["batch"])
		self.assertEqual((batch.container, batch.weighed_qty, batch.estimated_kg, batch.entry_mode), (None, 12.5, 12.5, "Entry"))
		self.assertEqual(frappe.get_doc("Stock Entry", batch.stock_entry).items[0].qty, 12.5)
		self.assertEqual(self._work(batch.name), {self.p1.name: (12.5, "Kg")})
		rows = [{"harvestor": self.p1.name, "qty": 30}, {"harvestor": self.p2.name, "qty": 10.25}]
		res = api.record_harvest_entry(block=self.field.name, rows=rows, harvest_date=add_days(today(), -1))
		batch = frappe.get_doc("Harvest Batch", res["batch"])
		self.assertEqual((batch.weighed_qty, str(batch.harvest_date)), (40.25, add_days(today(), -1)))
		self.assertEqual(self._work(batch.name), {self.p1.name: (30, "Kg"), self.p2.name: (10.25, "Kg")})
		# a total with a team: shared evenly, to the gram
		res = api.record_harvest_entry(block=self.field.name, qty=10, team_id="HE-T1")
		self.assertEqual(self._work(res["batch"]), {self.p1.name: (5, "Kg"), self.p2.name: (5, "Kg")})

	def test_refusals(self):
		self.assertIn("not a weight", api.record_harvest_entry(block=self.unit.name, qty=40)["error"])
		self.assertIn("weighed", api.record_harvest_entry(block=self.field.name, containers=3)["error"])
		self.assertIn("required", api.record_harvest_entry(containers=3)["error"])
		self.assertIn("Enter", api.record_harvest_entry(block=self.unit.name)["error"])
		self.assertIn("not found", api.record_harvest_entry(block=self.unit.name, containers=1, team_id="nope")["error"])
		self.assertIn("to come", api.record_harvest_entry(block=self.unit.name, containers=1,
			harvest_date=add_days(today(), 2))["error"])
		self.assertIn("not running", api.record_harvest_entry(block=self.unit.name, cycle=self.field_cycle, containers=1)["error"])
		self.assertIn("not found", api.record_harvest_entry(block=self.unit.name, containers=1, harvestor="NO-EMP")["error"])
		self.assertFalse(frappe.db.exists("Harvest Batch", {"unit": self.unit.name, "harvest_date": add_days(today(), 2)}))

	def test_cancel_reverses_an_entry(self):
		res = api.record_harvest_entry(block=self.unit.name, containers=3, team_id="HE-T1")
		frappe.get_doc("Harvest Batch", res["batch"]).cancel()
		self.assertEqual(frappe.db.get_value("Stock Entry", res["stock_entry"], "docstatus"), 2)
		self.assertFalse(frappe.db.exists("Production Harvest", res["production_harvest"]))
		self.assertEqual(self._work(res["batch"]), {})

	def test_old_weighed_endpoint_needs_no_team_now(self):
		res = api.record_weighed_harvest(block=self.field.name, qty=7)
		self.assertNotIn("error", res)
		self.assertEqual(res["weighed_qty"], 7)

	# -- scanning needs the post-harvest app
	def test_scan_refused_without_post_harvest(self):
		self.assertFalse(post_harvest.installed())
		calls = {
			"scan_crate": {"crate_id": "X", "team_id": "HE-T1", "block": self.unit.name},
			"scan_crates_bulk": {"crate_ids": ["X"], "team_id": "HE-T1", "block": self.unit.name},
			"mark_ready_for_collection": {"block": self.unit.name, "team_id": "HE-T1"},
			"lookup_crate_for_fix": {"crate_id": "X"},
			"update_crate_block": {"crate_id": "X", "new_block": self.unit.name},
			"bulk_create_crates": {"count": 2},
		}
		self.assertEqual(set(calls), set(post_harvest.SCAN_ENDPOINTS))
		# crates another test made with a post-harvest app may already exist: refused calls add none
		crates_before = frappe.db.count("Harvest Crate", {"farm": self.farm.name})
		for name, kw in calls.items():
			res = getattr(api, name)(**kw)
			self.assertEqual(res["error"], post_harvest.NEEDS_POST_HARVEST, name)
			self.assertTrue(res["needs_post_harvest"], name)
		with self.assertRaises(post_harvest.ScanningNeedsPostHarvest):
			H.close_batch(self.team.name, self.unit.name)
		self.assertEqual(frappe.db.count("Harvest Crate", {"farm": self.farm.name}), crates_before)
		info = api.get_session_info()
		self.assertEqual((info["harvest_mode"], info["scanning"]), ("entry", False))

	def test_scan_allowed_with_a_post_harvest_app(self):
		with fake.post_harvest_app():
			self.assertEqual(post_harvest.mode(), "scan")
			self.assertEqual(api.get_session_info()["harvest_mode"], "scan")
			made = api.bulk_create_crates(count=2, farm="HEF", prefix="HEC")
			self.assertEqual(made["created"], 2)
			res = api.scan_crates_bulk(crate_ids=made["crate_ids"], team_id="HE-T1", block=self.unit.name, harvestor=self.p1.name)
			self.assertEqual(res["ok_count"], 2)
			closed = api.mark_ready_for_collection(block=self.unit.name, team_id="HE-T1")
			self.assertEqual((closed["crate_count"], closed["estimated_kg"]), (2, 20))
			self.assertEqual(frappe.db.get_value("Harvest Batch", closed["batch"], "entry_mode"), "Scan")
			self.assertEqual(self._work(closed["batch"]), {self.p1.name: (2, "Crate")})

	def test_post_harvest_app_takes_a_scan_over_and_links_batches(self):
		with fake.post_harvest_app(fake.OWNER_PATH):
			self.assertEqual(api.scan_crate(crate_id="Q-1", team_id="HE-T1")["from_post_harvest"], True)
			res = api.record_harvest_entry(block=self.unit.name, containers=1)
			self.assertEqual(fake.EVENTS, [("submit", res["batch"])])
			frappe.get_doc("Harvest Batch", res["batch"]).cancel()
			self.assertEqual(fake.EVENTS[-1], ("cancel", res["batch"]))

	def test_a_broken_hook_means_no_post_harvest_app(self):
		with fake.post_harvest_app("no_such_app.bridge"), mock.patch("frappe.log_error"):
			self.assertFalse(post_harvest.installed())
			self.assertTrue(api.scan_crate(crate_id="X", team_id="HE-T1")["needs_post_harvest"])

	# -- what the phone and the desk read
	def test_entry_options_and_entry_blocks(self):
		opts = api.get_entry_options(block=self.unit.name)
		self.assertEqual((opts["harvest_mode"], opts["scanning"]), ("entry", False))
		self.assertEqual(opts["teams"][0]["team_id"], self.team.name)  # the block's own team first
		self.assertEqual({m["employee_code"] for m in opts["teams"][0]["members"]}, {self.p1.name, self.p2.name})
		self.assertEqual([(b["cycle"], b["container"], b["weighed"]) for b in opts["blocks"]], [(self.cycle, "Crate", False)])
		self.assertIn("default_store", opts)
		# entry mode lists the weighed crop's blocks too; the scanning list does not
		entry = {b["name"]: b for b in api.get_blocks(farm="HE Farm", mode="entry")}
		self.assertEqual((entry[self.field.name]["container"], entry[self.field.name]["weighed"]), (None, True))
		self.assertNotIn(self.field.name, {b["name"] for b in api.get_blocks(farm="HE Farm")})
		self.assertIn(self.farm.name, {f["name"] for f in api.get_farms(mode="entry")})
		self.assertIn(self.flat.name, {c["name"] for c in api.get_crops(mode="entry")})
		self.assertNotIn(self.flat.name, {c["name"] for c in api.get_crops()})

	def test_desk_record_and_list(self):
		opts = desk.entry_options(crop=self.crop.name, farm=self.farm.name)
		self.assertNotIn("error", opts)
		self.assertEqual(set(opts) >= {"farms", "blocks", "teams", "pickers", "stores", "default_store", "scanning"}, True)
		blk = next(b for b in opts["blocks"] if b["name"] == self.unit.name)
		self.assertEqual((blk["farm"], blk["cycles"][0]["cycle"], blk["cycles"][0]["container"]), (self.farm.name, self.cycle, "Crate"))
		res = desk.record_harvest({"unit": self.unit.name, "cycle": self.cycle, "harvest_date": today(),
			"rows": [{"harvestor": self.p1.name, "containers": 2}]})
		self.assertNotIn("error", res)
		self.assertEqual((res["estimated_qty"], res["uom"], res["containers"]), (20, "Kg", 2))
		listed = desk.list_harvests(crop=self.crop.name, farm=self.farm.name, block=self.unit.name)
		self.assertEqual(listed["rows"][0]["name"], res["batch"])
		self.assertEqual(set(listed["rows"][0]) >= {"name", "harvest_date", "unit", "farm", "cycle", "entry_mode", "container",
			"containers", "qty", "uom", "stock_entry", "team"}, True)
		self.assertEqual(desk.list_harvests(crop=self.crop.name, farm="Another Farm")["rows"], [])
		# (a refused desk call rolls the whole transaction back, so the refusal is checked on the logic)
		with self.assertRaises(frappe.ValidationError):
			H.record_entry(self.unit.name, containers_count=-1)


class TestHarvestEntryPure(unittest.TestCase):
	def test_split(self):
		self.assertEqual(H.split(5, 2, whole=True), [3, 2])
		self.assertEqual(H.split(1, 3, whole=True), [1, 0, 0])
		self.assertEqual(H.split(10, 3, whole=False), [3.333, 3.333, 3.334])
		self.assertEqual(H.split(4, 0, whole=True), [])

	def test_entry_lines(self):
		self.assertEqual(H.entry_lines(3, None, None, "E1"), [{"harvestor": "E1", "containers": 3, "qty": 0.0}])
		self.assertEqual(H.entry_lines(None, 2.5), [{"harvestor": None, "containers": 0, "qty": 2.5}])
		rows = [{"harvestor": "E1", "containers": 2}, {"harvestor": "E2", "containers": 0}, {"qty": 1}]
		self.assertEqual(H.entry_lines(9, None, rows), [{"harvestor": "E1", "containers": 2, "qty": 0.0},
			{"harvestor": None, "containers": 0, "qty": 1.0}])
		self.assertEqual(H.entry_lines(), [])

	def test_picker_work(self):
		rows = [frappe._dict(harvestor="A", containers=3), frappe._dict(harvestor="A", crate_scan="S1"),
			frappe._dict(harvestor=None, containers=4), frappe._dict(harvestor="B", qty=2.5)]
		self.assertEqual(H.picker_work(rows, counted=True), {"A": 4, "B": 1})
		self.assertEqual(H.picker_work(rows, counted=False), {"A": 0.0, "B": 2.5})
