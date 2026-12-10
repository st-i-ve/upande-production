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


def _json(*parts):
	import json

	return json.loads(_read(*parts))


def _fields_of(*parts):
	return {f["fieldname"]: f for f in _json(*parts)["fields"]}


class _Doc(dict):
	"""Stands in for a Crop Protocol Version / a route row: attribute and .get() access."""

	def __getattr__(self, k):
		return self.get(k)

	def __setattr__(self, k, v):
		self[k] = v


class TestLiveDataModel(unittest.TestCase):
	"""Production holds everything live holds, under live's names and types (the take-over keeps the data)."""

	def test_protocol_supplier_doctype(self):
		f = _fields_of("crop_production", "doctype", "summer_flower_protocol_supplier",
			"summer_flower_protocol_supplier.json")
		want = {"supplier": ("Link", "Supplier"), "farm": ("Link", "Farm"), "cycle_weeks": ("Int", None),
			"lead_weeks": ("Int", None), "roots_lead_weeks": ("Int", None), "share_pct": ("Percent", None),
			"cb_protocol_supplier": ("Column Break", None), "min_order_qty": ("Int", None),
			"first_delivery_week": ("Data", None), "preferred": ("Check", None), "note": ("Small Text", None)}
		self.assertEqual({k: (v["fieldtype"], v.get("options")) for k, v in f.items()}, want)
		meta = _json("crop_production", "doctype", "summer_flower_protocol_supplier",
			"summer_flower_protocol_supplier.json")
		self.assertEqual((meta["istable"], meta["module"]), (1, "Crop Production"))

	def test_version_fields(self):
		f = _fields_of("crop_production", "doctype", "crop_protocol_version", "crop_protocol_version.json")
		self.assertEqual((f["cut_from_own_stock"]["fieldtype"]), "Check")
		self.assertEqual((f["suppliers"]["fieldtype"], f["suppliers"]["options"]),
			("Table", "Summer Flower Protocol Supplier"))
		self.assertNotIn("raised_from_pool", f)
		order = _json("crop_production", "doctype", "crop_protocol_version", "crop_protocol_version.json")["field_order"]
		self.assertEqual(set(order), set(f))

	def test_way_losses(self):
		f = _fields_of("crop_production", "doctype", "crop_protocol_way", "crop_protocol_way.json")
		self.assertEqual(f["losses_break"]["fieldtype"], "Section Break")
		for name in ("order_loss_pct", "rooting_success_pct", "field_establishment_pct"):
			self.assertEqual(f[name]["fieldtype"], "Percent", name)

	def test_protocol_custom_fields(self):
		custom = _json("crop_production", "custom", "crop_protocol.json")
		f = {c["fieldname"]: c for c in custom["custom_fields"]}
		self.assertEqual((f["custom_sf_suppliers"]["fieldtype"], f["custom_sf_suppliers"]["options"]),
			("Table", "Summer Flower Protocol Supplier"))
		self.assertEqual(f["custom_sf_cut_from_own_stock"]["fieldtype"], "Check")
		self.assertNotIn("custom_sf_raised_from_pool", f)
		self.assertNotIn("custom_sf_raised_from_pool", _read("crop_production", "custom", "crop_protocol.json"))
		self.assertNotIn("raised_from_pool", _read("crop_production", "doctype", "crop_protocol_version",
			"crop_protocol_version.json"))


class TestLossesOnTheRoads(unittest.TestCase):
	"""Live (20 Nov) keeps losses on each way; a loss nobody stated is no loss (no 5% house allowance)."""

	def setUp(self):
		from upande_production.crop_production.doctype.crop_protocol_version.crop_protocol_version import (
			CropProtocolVersion,
		)

		self.cls = CropProtocolVersion

	def test_blank_losses_are_none(self):
		v = _Doc(grade_allocation=[], rooting_success_pct=None, field_establishment_pct=None, cutting_reject_pct=None)
		self.cls.set_grades_and_losses(v)
		self.assertEqual((v.rooting_success_pct, v.field_establishment_pct), (100.0, 100.0))
		self.assertIsNone(v.cutting_reject_pct)
		self.assertEqual(v.cuttings_per_plant_required, 1)
		v = _Doc(grade_allocation=[], rooting_success_pct=100, field_establishment_pct=95, cutting_reject_pct=0)
		self.cls.set_grades_and_losses(v)
		self.assertEqual(v.rooting_success_pct, 100)  # a stated 100% is kept, not taken for a blank
		self.assertAlmostEqual(v.cuttings_per_plant_required, 1 / 0.95)

	def test_version_losses_come_off_the_roads(self):
		tc = _Doc(stage="TC", row_type="Stage", is_purchase=1, loss_pct=10, share_pct=75)
		tc_plants = _Doc(stage="Plants", row_type="Stage", loss_pct=4)
		roots = _Doc(stage="Roots", row_type="Stage", is_purchase=1, loss_pct=0, share_pct=25)
		roots_plants = _Doc(stage="Plants", row_type="Stage", loss_pct=8)
		v = _Doc(ways=[_Doc(rooting_success_pct=90, share_pct=75), _Doc(rooting_success_pct=80, share_pct=25)],
			rooting_success_pct=None, field_establishment_pct=None, tc_order_loss_pct=None)
		blocks = [(tc, []), (tc_plants, []), (roots, []), (roots_plants, [])]
		self.cls._set_losses_from_roads(v, blocks)
		self.assertAlmostEqual(v.field_establishment_pct, 100 - (4 * 75 + 8 * 25) / 100)
		self.assertAlmostEqual(v.tc_order_loss_pct, 10 * 75 / 100)
		self.assertAlmostEqual(v.rooting_success_pct, (90 * 75 + 80 * 25) / 100)

	def test_route_quantities_take_each_ways_losses(self):
		from upande_production.summer_flowers import crop_protocol as cp

		tc = _Doc(stage="TC", row_type="Stage")
		tc_plants = _Doc(stage="Plants", row_type="Stage")
		ways = [_Doc(order_loss_pct=10, rooting_success_pct=90, field_establishment_pct=96)]
		self.assertEqual(cp._losses_per_chain(_Doc(ways=ways), [[(tc, []), (tc_plants, [])]], native=True),
			{id(tc): {"order_loss_pct": 10.0, "rooting_success_pct": 90.0, "field_establishment_pct": 96.0},
			 id(tc_plants): {"order_loss_pct": 10.0, "rooting_success_pct": 90.0, "field_establishment_pct": 96.0}})
		# the ways and the chains out of step: nothing claimed
		self.assertEqual(cp._losses_per_chain(_Doc(ways=ways * 2), [[(tc, [])]], native=True), {})

	def test_carry_patch_registered_and_held_back(self):
		path = "upande_production.patches.losses_onto_ways"
		self.assertIn(path, install.INSTALL_PATCHES)
		self.assertIn(path, install.DEFERRED_PATCHES)
		src = _read("patches", "losses_onto_ways.py")
		self.assertIn("coexistence.held_back(", src.split("\ndef execute():\n", 1)[1])


if __name__ == "__main__":
	unittest.main()


class TestPlantIssueInProduction(unittest.TestCase):
	"""Live's plant_issue lives in production now; nothing else on the bench owns it."""

	def test_production_owns_issue_for(self):
		from upande_production.summer_flowers import plant_issue

		for name in ("issue_for", "issue_plants", "dispatch_to_block", "source_warehouse",
		             "ensure_entry_type", "ensure_transfer_type"):
			self.assertTrue(callable(getattr(plant_issue, name, None)), name)

	def test_forwarder_resolves_to_production(self):
		from upande_production.summer_flowers import plant_issue
		from upande_production.summer_flowers.upstream import plant_issue as fwd

		self.assertIs(fwd.issue_for, plant_issue.issue_for)

	def test_planting_calendar_calls_production(self):
		here = os.path.dirname(os.path.dirname(__file__))
		src = open(os.path.join(here, "doctype", "planting_calendar", "planting_calendar.py")).read()
		self.assertIn("from upande_production.summer_flowers import plant_issue", src)
		self.assertNotIn("upstream import plant_issue", src)


class TestMotherstockSim(unittest.TestCase):
	"""Live's motherstock_sim, where the planning app looks for it first."""

	def test_module_is_where_planning_looks(self):
		from upande_production.summer_flowers import motherstock_sim as ms

		for name in ("params_from_version", "simulate", "tc_needed_for", "rounds_that_fit"):
			self.assertTrue(callable(getattr(ms, name, None)), name)

	def test_figures_match_live(self):
		from upande_production.summer_flowers import motherstock_sim as ms

		try:
			from upande_summer_flowers.summer_flowers import motherstock_sim as live
		except ImportError:
			self.skipTest("live app not on the path")
		for args in ((10000, 3, 4.0), (10000, 3, 4.0, 90), (500, 1, 2.5), (0, 2, 3.0)):
			self.assertEqual(ms.tc_needed_for(*args), live.tc_needed_for(*args), args)
		p = {"weeks_to_field_ready": 5, "weeks_to_productive_ms": 6, "cycle_time_weeks": 8,
		     "weeks_on_tray": 3, "hardening_weeks": 2, "establishment_weeks": 6}
		for weeks in (0, 10, 30, 52):
			self.assertEqual(ms.rounds_that_fit(weeks, dict(p)), live.rounds_that_fit(weeks, dict(p)), weeks)


class TestCycleDetailWithoutVersion(unittest.TestCase):
	def test_no_version_reads_blank(self):
		from unittest import mock

		import frappe

		from upande_production.summer_flowers import operations_api

		db = mock.MagicMock()
		with mock.patch.object(frappe, "db", db), \
				mock.patch.object(frappe, "get_cached_doc") as get:
			db.exists.return_value = False
			for name in (None, "", "Gone-v1"):
				v = operations_api.version_or_blank(name)
				self.assertEqual(v.weeks_to_pinch, None)
				self.assertEqual(v.is_current, None)
			get.assert_not_called()
			db.exists.return_value = True
			operations_api.version_or_blank("There-v1")
			get.assert_called_once_with("Crop Protocol Version", "There-v1")


class TestCyclesWithoutForecast(unittest.TestCase):
	"""Cycles with no version carry no flush schedule, as on live; the refusal says why."""

	def test_message_names_the_missing_version(self):
		from unittest import mock

		from upande_production.summer_flowers import crop_cycle
		from upande_production.summer_flowers.crop_cycle import missing_flush_message

		self.enterContext(mock.patch.object(crop_cycle, "_", lambda m: m))
		self.assertIn("no protocol version", missing_flush_message(1, None, False))
		self.assertIn("no flush schedule", missing_flush_message(1, "X-v1", False))
		self.assertEqual(missing_flush_message(9, "X-v1", True), "Flush 9 is not on this cycle.")

	def test_no_backfill_patch(self):
		# live leaves them unforecast; inventing a schedule would put stems in the plan nobody approved.
		self.assertFalse(any("backfill_flush" in p for p in install.INSTALL_PATCHES))


class TestAmendmentNumbering(unittest.TestCase):
	def test_next_number_is_past_every_version(self):
		from unittest import mock

		import frappe

		from upande_production.crop_production.doctype.crop_protocol_version import crop_protocol_version as m

		db = mock.MagicMock()
		db.sql.return_value = [[2]]
		with mock.patch.object(frappe, "db", db):
			self.assertEqual(m.next_version_no("P", "V", "F", 1), 3)   # amending v1 with v2 standing
			db.sql.return_value = [[0]]
			self.assertEqual(m.next_version_no("P", "V", "F", 4), 5)   # never below its own + 1

	def test_effective_from_clears_a_forward_dated_version(self):
		from upande_production.crop_production.doctype.crop_protocol_version.crop_protocol_version import (
			amendment_effective_from)

		self.assertEqual(str(amendment_effective_from("2026-12-10", None)), "2026-12-11")
		self.assertEqual(str(amendment_effective_from("2026-12-10", "2026-12-01")), "2026-12-11")
		self.assertEqual(str(amendment_effective_from("2026-12-10", "2026-12-13")), "2026-12-14")
		self.assertEqual(str(amendment_effective_from("2026-12-10", "2026-12-11")), "2026-12-12")


class TestApproveDoesNotCommit(unittest.TestCase):
	def test_no_commit_inside_approve(self):
		import ast
		import inspect

		from upande_production.summer_flowers import crop_protocol

		tree = ast.parse(inspect.getsource(crop_protocol.approve))
		calls = [ast.unparse(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)]
		self.assertNotIn("frappe.db.commit", calls)


class TestFormTours(unittest.TestCase):
	def _tours(self):
		import json

		here = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
		with open(os.path.join(here, "summer_flowers", "tour_data", "form_tour.json")) as f:
			return json.load(f)

	def test_every_tour_is_in_a_module_production_has(self):
		here = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
		with open(os.path.join(here, "modules.txt")) as f:
			modules = {m.strip() for m in f if m.strip()}
		for tour in self._tours():
			self.assertIn(tour["module"], modules, tour["name"])

	def test_no_step_points_at_a_retired_field(self):
		retired = {"custom_sf_rooting_success_pct", "custom_sf_field_establishment_pct",
		           "custom_sf_tc_order_loss_pct", "custom_sf_raised_from_pool"}
		for tour in self._tours():
			for step in tour.get("steps") or []:
				self.assertNotIn(step.get("fieldname"), retired, tour["name"])


class TestLateLinks(unittest.TestCase):
	"""Records arriving after the take-over are linked on every migrate."""

	def test_hooked_after_migrate_behind_the_guard(self):
		from upande_production import hooks
		from upande_production.production.logic import coexistence_hooks

		self.assertIn("upande_production.production.logic.coexistence_hooks.late_links_after_migrate",
		              hooks.after_migrate)
		self.assertTrue(callable(coexistence_hooks.late_links_after_migrate))

	def test_steps_are_take_over_patches(self):
		from upande_production.summer_flowers import late_links

		for path in late_links.STEPS:
			self.assertIn(path, install.DEFERRED_PATCHES)

	def _run(self, coexisting, fail=()):
		from unittest import mock

		import frappe

		from upande_production.production.logic import coexistence
		from upande_production.summer_flowers import late_links

		ran = []

		def get_attr(path):
			def run():
				ran.append(path)
				if any(f in path for f in fail):
					raise RuntimeError("boom")
			return run

		db = mock.MagicMock()
		with mock.patch.object(coexistence, "coexisting", return_value=coexisting), \
				mock.patch.object(frappe, "db", db), \
				mock.patch.object(frappe, "get_attr", get_attr), \
				mock.patch.object(frappe, "log_error") as log:
			late_links.after_migrate()
		return ran, db, log

	def test_skipped_while_coexisting(self):
		ran, _db, _log = self._run(True)
		self.assertEqual(ran, [])

	def test_a_failing_step_is_rolled_back_alone(self):
		from upande_production.summer_flowers import late_links

		ran, db, log = self._run(False, fail=("link_flower_protocols",))
		self.assertEqual(ran, [p + ".execute" for p in late_links.STEPS])
		db.rollback.assert_called_once_with(save_point="late_links")
		db.commit.assert_not_called()
		self.assertEqual(log.call_count, 1)


class TestSpreadSeasonMessage(unittest.TestCase):
	"""Live derives neither figure; the refusal names what is missing, as the form labels it."""

	def setUp(self):
		from unittest import mock

		import frappe

		from upande_production.summer_flowers import crop_routes

		self.enterContext(mock.patch.object(crop_routes, "_", lambda m: m))
		self.enterContext(mock.patch.object(frappe, "bold", lambda m: m))
		self.m = crop_routes.season_inputs_missing

	def test_names_each_missing_field(self):
		self.assertIn("Harvest weeks (picking window) and Stems per Plant, Lifetime", self.m("P", 0, 0))
		msg = self.m("P", 6, 0)
		self.assertIn("Stems per Plant, Lifetime", msg)
		self.assertNotIn("Harvest weeks", msg)

	def test_a_flushing_crop_is_told_where_its_harvests_come_from(self):
		self.assertIn("Flush Schedule", self.m("P", 0, 10, "Perennial - distinct flushes"))
		self.assertNotIn("Flush Schedule", self.m("P", 0, 10, "Perennial - continuous"))
