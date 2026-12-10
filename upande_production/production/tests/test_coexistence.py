"""Coexistence with upande_agriculture / upande_summer_flowers, faked on a site that has neither (production owns
everything there): a DocType row is put back in an old app's module and coexistence.legacy_apps() says the old app
is installed. Every change is undone in cleanup. Those classes skip on a site where an old app is really installed.

TestOnACoexistingSite is the other way round: read-only checks that run only where production really coexists with
the old apps (a restored copy of live with production installed beside them); it writes nothing.

bench --site <site> run-tests --app upande_production --module upande_production.production.tests.test_coexistence
"""

import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production import install
from upande_production.production.logic import coexistence, coexistence_classes, coexistence_hooks, coexistence_sync
from upande_production.production.logic import takeover
from upande_production.tests import only_coexisting, without_old_apps

AG, SF = "upande_agriculture", "upande_summer_flowers"


@without_old_apps
class CoexistenceCase(IntegrationTestCase):
	def setUp(self):
		coexistence.clear()
		self.addCleanup(coexistence.clear)

	def fake_legacy(self, apps=(SF,), owned=None):
		"""Pretend `apps` are installed, and give them the DocType rows `owned` ({doctype: old module})."""
		patcher = mock.patch.object(coexistence, "legacy_apps", return_value=tuple(apps))
		patcher.start()
		self.addCleanup(patcher.stop)
		for doctype, module in (owned or {}).items():
			before = frappe.db.get_value("DocType", doctype, "module")
			frappe.db.set_value("DocType", doctype, "module", module, update_modified=False)
			self.addCleanup(frappe.db.set_value, "DocType", doctype, "module", before, update_modified=False)
		self.addCleanup(frappe.clear_cache)
		frappe.clear_cache()
		coexistence.clear()

	def coexist(self):
		self.fake_legacy((AG, SF), {"Crop Cycle": "Upande Agriculture", "Planting Calendar": "Summer Flowers"})
		self.assertTrue(coexistence.coexisting())


class TestHelper(CoexistenceCase):
	def test_ownership_decides(self):
		self.assertFalse(coexistence.coexisting())  # this site: no old app
		self.fake_legacy((SF,), {"Planting Calendar": "Summer Flowers"})
		self.assertEqual(coexistence.legacy_owned(), ["Planting Calendar"])
		self.assertTrue(coexistence.legacy_owns("Planting Calendar"))
		self.assertFalse(coexistence.legacy_owns("Crop Cycle"))
		self.assertTrue(coexistence.coexisting())
		# the take-over moves the row: production runs again
		frappe.db.set_value("DocType", "Planting Calendar", "module", "Crop Production", update_modified=False)
		coexistence.clear()
		self.assertFalse(coexistence.coexisting())

	def test_installed_but_owning_nothing_is_not_coexisting(self):
		self.fake_legacy((AG, SF), {})
		self.assertFalse(coexistence.coexisting())

	def test_boot_flag(self):
		boot = frappe._dict()
		coexistence.boot_session(boot)
		self.assertEqual(boot.upande_production_coexisting, 0)
		self.coexist()
		coexistence.boot_session(boot)
		self.assertEqual(boot.upande_production_coexisting, 1)


class TestHandlers(CoexistenceCase):
	def test_shared_doc_events_noop_while_coexisting(self):
		doc = frappe._dict(doctype="Crop Protocol", name="X")
		names = [n for n in dir(coexistence_hooks) if hasattr(getattr(coexistence_hooks, n), "guarded")]
		self.assertGreaterEqual(len(names), 18)
		self.coexist()
		with mock.patch.object(frappe, "get_attr") as get_attr:
			for n in names:
				self.assertIsNone(getattr(coexistence_hooks, n)(doc, "validate"), n)
			get_attr.assert_not_called()

	def test_guarded_paths_resolve(self):
		for n in dir(coexistence_hooks):
			handler = getattr(coexistence_hooks, n)
			if hasattr(handler, "guarded"):
				self.assertTrue(callable(frappe.get_attr(handler.guarded)), handler.guarded)

	def test_hooked_events_reach_production_when_not_coexisting(self):
		with mock.patch("upande_production.controllers.crop_cycle_on_update") as target:
			coexistence_hooks.crop_cycle_on_update("doc", "on_update")
		target.assert_called_once_with("doc", "on_update")

	def test_merged_hooks_send_shared_doctypes_through_the_guard(self):
		"""Every production handler Frappe runs on a shared doctype is a coexistence_hooks one."""
		merged = frappe.get_hooks("doc_events")
		for dt in ("Crop Cycle", "Crop Protocol", "Block", "Bed", "Greenhouse", "Production Plan Form"):
			for event, paths in (merged.get(dt) or {}).items():
				for path in paths:
					if path.startswith("upande_production."):
						self.assertTrue(path.startswith(coexistence_hooks.__name__ + "."), (dt, event, path))


class TestControllers(CoexistenceCase):
	def tearDown(self):
		from frappe.cache_manager import clear_controller_cache

		clear_controller_cache()

	def test_class_override_falls_back_while_coexisting(self):
		from frappe.cache_manager import clear_controller_cache
		from frappe.model.base_document import import_controller
		from upande_core.upande_core.doctype.bed.bed import Bed as CoreBed

		from upande_production.crop_production.doctype.crop_cycle.crop_cycle import CropCycle
		from upande_production.summer_flowers.bed import SummerFlowerBed
		from upande_production.summer_flowers.crop_cycle import SummerFlowerCropCycle

		# production's classes on this site
		self.assertTrue(issubclass(import_controller("Bed"), SummerFlowerBed))
		self.assertTrue(issubclass(import_controller("Crop Cycle"), SummerFlowerCropCycle))
		# coexisting, with no other app overriding them: the DocType module's own controller runs
		self.coexist()
		clear_controller_cache()
		bed = import_controller("Bed")
		self.assertTrue(issubclass(bed, CoreBed))
		self.assertFalse(issubclass(bed, SummerFlowerBed))
		# Crop Cycle's row says "Upande Agriculture" here but the module's code is production's on this bench:
		# the fallback is the plain module class, never the summer flower lifecycle
		with mock.patch.object(coexistence_classes, "module_class", return_value=CropCycle):
			cycle = coexistence_classes.CropCycle
		self.assertIs(cycle, CropCycle)

	def test_other_apps_override_wins_while_coexisting(self):
		self.coexist()
		hooks = {"Bed": ["upande_summer_flowers.summer_flowers.bed.SummerFlowerBed",
			"upande_production.production.logic.coexistence_classes.Bed"]}
		legacy = type("LegacyBed", (), {})
		with mock.patch.object(frappe, "get_hooks", return_value=hooks), \
				mock.patch.object(frappe, "get_attr", return_value=legacy) as get_attr:
			self.assertIs(coexistence_classes.Bed, legacy)
		get_attr.assert_called_once_with("upande_summer_flowers.summer_flowers.bed.SummerFlowerBed")


class TestInstallPath(CoexistenceCase):
	def test_before_install_takes_nothing_over(self):
		self.coexist()
		ran = []
		real_get_attr = frappe.get_attr

		def spy(path):
			if path.startswith("upande_production.patches."):
				ran.append(path.rsplit(".", 1)[0])
				return lambda *a, **k: None
			return real_get_attr(path)

		with mock.patch.object(coexistence_sync, "install", return_value=True) as guard, \
				mock.patch.object(takeover, "mark_coexisting") as mark, \
				mock.patch.object(install, "preserve_site_perms"), \
				mock.patch.object(frappe, "get_attr", side_effect=spy):
			self.assertIsNone(install.before_install())
			install.run_after_sync_patches()
		guard.assert_called_once()
		mark.assert_called_once()
		self.assertFalse(set(ran) & set(install.DEFERRED_PATCHES), ran)
		self.assertIn("upande_production.patches.cycle_crop_groups", ran)

	def test_deferred_patches_hold_back_on_migrate(self):
		from upande_production.patches import remove_unowned_crop_scripts, take_over_from_upande_agriculture

		self.coexist()
		with mock.patch.object(take_over_from_upande_agriculture, "take_over") as take_over, \
				mock.patch.object(remove_unowned_crop_scripts, "_remove") as remove:
			take_over_from_upande_agriculture.execute()
			remove_unowned_crop_scripts.execute()
		take_over.assert_not_called()
		remove.assert_not_called()

	def test_shared_fields_workflows_and_after_sync_steps_wait(self):
		from upande_production.production.setup import shared_fields, workflows

		self.coexist()
		with mock.patch.object(shared_fields, "ensure_stock_entry_fields") as fields:
			shared_fields.ensure_all()
		fields.assert_not_called()
		with mock.patch.object(frappe.db, "exists", side_effect=lambda dt, *a, **k: dt == "DocType"):
			self.assertFalse(workflows.ensure_workflow("Planting Calendar Approval"))
		with mock.patch("upande_production.summer_flowers.protocol_merge.after_migrate") as merge, \
				mock.patch("upande_production.summer_flowers.tours.sync_form_tours") as tours:
			coexistence_hooks.protocol_merge_after_migrate()
			coexistence_hooks.sync_form_tours()
		merge.assert_not_called()
		tours.assert_not_called()


class TestSyncGuard(CoexistenceCase):
	def setUp(self):
		super().setUp()
		self.addCleanup(coexistence_sync.uninstall)

	def test_production_json_left_alone_for_an_old_apps_doctype(self):
		from frappe.modules import import_file

		self.coexist()
		self.assertTrue(coexistence_sync.install())
		path = frappe.get_app_path("upande_production", "crop_production", "doctype", "planting_calendar",
			"planting_calendar.json")
		before = frappe.db.get_value("DocType", "Planting Calendar", ["module", "modified", "migration_hash"])
		with mock.patch.object(coexistence_sync, "_originals",
				{**coexistence_sync._originals, "import_file_by_path": mock.Mock(return_value=True)}) as orig:
			self.assertFalse(import_file.import_file_by_path(path, force=True))
			orig["import_file_by_path"].assert_not_called()
			# production's own doctype goes through
			own = frappe.get_app_path("upande_production", "production", "doctype", "production_section",
				"production_section.json")
			self.assertTrue(import_file.import_file_by_path(own, force=True))
		self.assertEqual(before, frappe.db.get_value("DocType", "Planting Calendar",
			["module", "modified", "migration_hash"]))
		# the doctype sync and the fixture import call the same guarded function
		from frappe.core.doctype.data_import import data_import
		from frappe.model import sync

		self.assertIs(sync.import_file_by_path, coexistence_sync.guarded_import_file_by_path)
		self.assertIs(data_import.import_file_by_path, coexistence_sync.guarded_import_file_by_path)

	def test_fixtures_only_add_while_coexisting(self):
		from frappe.modules import import_file

		self.coexist()
		coexistence_sync.install()
		path = frappe.get_app_path("upande_production", "fixtures", "role.json")
		roles = [r["name"] for r in frappe.get_file_json(path) if frappe.db.exists("Role", r["name"])]
		if not roles:
			self.skipTest("no production role on this site")
		before = {r: frappe.db.get_value("Role", r, "modified") for r in roles}
		frappe.flags.in_fixtures = True
		self.addCleanup(setattr, frappe.flags, "in_fixtures", False)
		import_file.import_file_by_path(path, data_import=True, force=True, reset_permissions=True)
		self.assertEqual(before, {r: frappe.db.get_value("Role", r, "modified") for r in roles})

	def test_customisation_file_skipped_for_an_old_apps_doctype(self):
		from frappe.modules import utils

		self.fake_legacy((AG,), {"Crop Cycle": "Upande Agriculture"})
		coexistence_sync.install()
		folder = frappe.get_app_path("upande_production", "crop_production", "custom")
		data = frappe.get_file_json(os.path.join(folder, "crop_cycle.json"))
		original = mock.Mock()
		with mock.patch.dict(coexistence_sync._originals, {"sync_customizations_for_doctype": original}):
			utils.sync_customizations_for_doctype(data, folder, "crop_cycle.json")
			original.assert_not_called()
			# a doctype no old app owns or customises: synced as usual
			emp = frappe.get_file_json(os.path.join(folder, "farm.json"))
			utils.sync_customizations_for_doctype(emp, folder, "farm.json")
			original.assert_called_once()

	def test_taken_over_field_activity_is_not_made_again(self):
		from frappe.modules import import_file

		try:
			path = frappe.get_app_path(SF, "summer_flowers", "doctype", "field_activity", "field_activity.json")
		except Exception:
			path = None
		if not path or not os.path.exists(path):
			self.skipTest("upande_summer_flowers' Field Activity is not on this bench")
		self.fake_legacy((SF,), {})  # installed, owning nothing: taken over
		self.assertFalse(coexistence.coexisting())
		coexistence_sync.install()
		with mock.patch.dict(coexistence_sync._originals, {"import_file_by_path": mock.Mock(return_value=True)}):
			self.assertFalse(import_file.import_file_by_path(path, force=True))
			coexistence_sync._originals["import_file_by_path"].assert_not_called()

	def test_no_guard_without_the_old_apps(self):
		self.assertFalse(coexistence_sync.install())
		from frappe.model import sync

		self.assertIsNot(sync.import_file_by_path, coexistence_sync.guarded_import_file_by_path)


class TestLegacyPaths(CoexistenceCase):
	def test_old_path_answers_with_production_when_not_coexisting(self):
		from upande_production import hooks, legacy_paths

		old = "upande_summer_flowers.summer_flowers.api.filters"
		self.assertIs(legacy_paths.resolve(old), frappe.get_attr(hooks.LEGACY_PATHS[old]))
		dispatcher = frappe.get_attr(frappe.get_hooks("override_whitelisted_methods")[old][-1])
		self.assertIn(dispatcher, frappe.whitelisted)

	def test_old_path_answers_with_the_old_app_while_coexisting(self):
		from upande_production import legacy_paths

		self.coexist()
		old_fn = frappe.whitelist()(lambda **kw: {"from": "old", **kw})
		with mock.patch.object(legacy_paths, "_loadable", return_value=old_fn):
			fn = legacy_paths.resolve("upande_summer_flowers.summer_flowers.api.filters")
			self.assertIs(fn, old_fn)


	def test_plan_action_refuses_while_the_old_app_owns_the_plan(self):
		"""upande_agriculture live (54bdaad) has no productionPlanAction, so its old path falls through to
		production's while coexisting; that one writes to Production Plan Form, which the old app still runs."""
		from types import SimpleNamespace

		from upande_production.mobile import crop_production

		self.fake_legacy((AG,), {"Production Plan Form": "Upande Agriculture"})
		request = SimpleNamespace(get_json=lambda: {"name": "PPF-ANY", "action": "Approve"})
		with mock.patch.object(frappe.local, "request", request, create=True), \
				mock.patch("frappe.model.workflow.apply_workflow") as apply_workflow, \
				mock.patch.object(frappe.db, "set_value") as set_value, mock.patch.object(frappe.db, "rollback"):
			frappe.local.response = frappe._dict()
			crop_production.productionPlanAction()
		apply_workflow.assert_not_called()
		set_value.assert_not_called()
		self.assertIn("still belongs to the old app", frappe.local.response["data"]["error"])


class TestRecordModal(CoexistenceCase):
	def test_old_apps_records_are_read_only(self):
		from upande_production.api import record

		self.assertFalse(record.read_only("Crop Cycle"))
		self.coexist()
		self.assertTrue(record.read_only("Crop Cycle"))
		self.assertFalse(record.read_only("Harvest Batch"))
		with self.assertRaises(frappe.ValidationError):
			record.act("Crop Cycle", "anything", "end_cycle")
		# a record of a doctype the fake left in place (Crop Cycle's own row now names a module this bench lacks)
		for dt in ("Block", "Greenhouse", "Bed"):
			name = frappe.db.get_value(dt, {}, "name")
			if name:
				out = record.record(dt, name)
				self.assertTrue(out["read_only"])
				self.assertFalse(out["perms"]["write"])
				self.assertEqual(out["operations"], [])
				break

	def test_recalculate_refused(self):
		from upande_production.summer_flowers import crop_protocol

		self.fake_legacy((SF,), {"Crop Protocol": "Summer Flowers"})
		with self.assertRaises(frappe.ValidationError):
			crop_protocol.recalculate("anything")


class TestTakeOver(CoexistenceCase):
	def test_take_over_moves_ownership_and_ends_coexistence(self):
		self.coexist()
		before_done = frappe.db.get_default(takeover.DONE_KEY)
		self.addCleanup(frappe.db.set_default, takeover.DONE_KEY, before_done)
		with mock.patch.object(takeover, "_sync_definitions") as sync_defs, \
				mock.patch.object(takeover, "_after_sync_steps") as steps, \
				mock.patch.object(frappe.db, "commit"):
			report = takeover.run(commit=False)
		sync_defs.assert_called_once()
		steps.assert_called_once()
		self.assertTrue(report["was_coexisting"])
		self.assertEqual(set(report["legacy_owned_before"]), {"Crop Cycle", "Planting Calendar"})
		self.assertEqual(report["legacy_owned_after"], [])
		self.assertEqual(frappe.db.get_value("DocType", "Crop Cycle", "module"), "Crop Production")
		self.assertEqual(frappe.db.get_value("DocType", "Planting Calendar", "module"), "Crop Production")
		self.assertFalse(coexistence.coexisting())
		self.assertTrue(frappe.db.get_default(takeover.DONE_KEY))
		# idempotent: nothing left to move
		with mock.patch.object(takeover, "_sync_definitions"), mock.patch.object(takeover, "_after_sync_steps"), \
				mock.patch.object(frappe.db, "commit"):
			again = takeover.run(commit=False)
		self.assertEqual(again["legacy_owned_before"], [])

	def test_definitions_sync_as_in_a_migrate(self):
		"""Outside a migrate Frappe validates every Link's options, and live's Employee carries Links to doctypes it
		no longer has: the take-over's sync runs under in_migrate, as migrate's own does, and restores the flag."""
		seen = []
		record = lambda *a, **k: seen.append(bool(frappe.flags.in_migrate))
		before = frappe.flags.in_migrate
		with mock.patch("frappe.model.sync.sync_for", side_effect=record), \
				mock.patch("frappe.modules.utils.sync_customizations", side_effect=record), \
				mock.patch("frappe.utils.fixtures.sync_fixtures", side_effect=record):
			takeover._sync_definitions()
		self.assertEqual(seen, [True, True, True])
		self.assertEqual(frappe.flags.in_migrate, before)
		with mock.patch("frappe.model.sync.sync_for", side_effect=frappe.ValidationError("boom")):
			with self.assertRaises(frappe.ValidationError):
				takeover._sync_definitions()
		self.assertEqual(frappe.flags.in_migrate, before)
		self.assertFalse(coexistence_sync.installed())  # no old app here: the guard was never put in

	def test_a_take_over_that_stops_half_way_says_so_and_finishes_on_a_second_run(self):
		self.coexist()
		for key in (takeover.DONE_KEY, takeover.STARTED_KEY):
			self.addCleanup(frappe.db.set_default, key, frappe.db.get_default(key))
			frappe.db.set_default(key, None)
		with mock.patch.object(takeover, "_sync_definitions", side_effect=frappe.ValidationError("boom")), \
				mock.patch.object(takeover, "_after_sync_steps") as steps, \
				mock.patch.object(frappe.db, "commit"), mock.patch.object(frappe.db, "rollback"), \
				mock.patch.object(frappe, "log_error"):
			with self.assertRaises(frappe.ValidationError):
				takeover.run(commit=False)
		steps.assert_not_called()
		self.assertTrue(frappe.db.get_default(takeover.STARTED_KEY))
		self.assertFalse(frappe.db.get_default(takeover.DONE_KEY))
		self.assertFalse(coexistence.coexisting())  # the ownership moved: a migrate finishes it (finish_if_needed)
		self.assertTrue(coexistence.status()["take_over_started_on"])
		with mock.patch.object(takeover, "_sync_definitions"), mock.patch.object(takeover, "_after_sync_steps"), \
				mock.patch.object(frappe.db, "commit"):
			again = takeover.run(commit=False)
		self.assertEqual(again["legacy_owned_before"], [])
		self.assertTrue(frappe.db.get_default(takeover.DONE_KEY))

	def test_after_sync_steps_run_the_deferred_patches(self):
		ran = []
		with mock.patch.object(frappe, "get_attr", side_effect=lambda p: (lambda *a, **k: ran.append(p))), \
				mock.patch("upande_production.production.setup.shared_fields.ensure_all"), \
				mock.patch("upande_production.production.setup.workflows.ensure_all"), \
				mock.patch("upande_production.summer_flowers.protocol_merge.after_migrate"), \
				mock.patch("upande_production.summer_flowers.tours.sync_form_tours"), \
				mock.patch.object(install, "setup_permissions_and_workflows"):
			takeover._after_sync_steps()
		self.assertEqual(ran, [p + ".execute" for p in install.DEFERRED_PATCHES])

	def test_take_over_now_is_for_system_managers_with_an_old_app(self):
		frappe.set_user("Guest")
		self.addCleanup(frappe.set_user, "Administrator")
		with self.assertRaises(frappe.PermissionError):
			takeover.take_over_now()
		frappe.set_user("Administrator")
		with self.assertRaises(frappe.ValidationError):  # no old app on this site
			takeover.take_over_now()
		self.coexist()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			out = takeover.take_over_now()
		self.assertTrue(out["queued"])
		self.assertEqual(enqueue.call_args.args[0], "upande_production.production.logic.takeover.run")

	def test_migrate_finishes_a_take_over_the_uninstall_started(self):
		self.addCleanup(frappe.db.set_default, takeover.COEXISTED_KEY, frappe.db.get_default(takeover.COEXISTED_KEY))
		self.addCleanup(frappe.db.set_default, takeover.DONE_KEY, frappe.db.get_default(takeover.DONE_KEY))
		frappe.db.set_default(takeover.COEXISTED_KEY, None)
		with mock.patch.object(takeover, "run") as run:
			self.assertFalse(takeover.finish_if_needed())  # never coexisted (this site, Mutara)
			frappe.db.set_default(takeover.COEXISTED_KEY, 1)
			frappe.db.set_default(takeover.DONE_KEY, None)
			self.assertTrue(takeover.finish_if_needed())
			run.assert_called_once()
			frappe.db.set_default(takeover.DONE_KEY, "2026-12-10")
			self.assertFalse(takeover.finish_if_needed())
		self.coexist()
		frappe.db.set_default(takeover.DONE_KEY, None)
		with mock.patch.object(takeover, "run") as run:
			self.assertFalse(takeover.finish_if_needed())  # still coexisting: wait for the take-over
		run.assert_not_called()


@only_coexisting
class TestOnACoexistingSite(IntegrationTestCase):
	"""Read-only: what production does beside the real old apps. Nothing is written (no commit, no ALTER)."""

	def setUp(self):
		coexistence.clear()
		self.addCleanup(coexistence.clear)

	def test_the_old_apps_own_the_shared_doctypes(self):
		status = coexistence.status()
		self.assertTrue(status["coexisting"])
		self.assertTrue(set(status["legacy_owned"]) & {"Crop Cycle", "Crop Protocol", "Planting Calendar"})
		self.assertFalse(status["taken_over_on"])
		boot = frappe._dict()
		coexistence.boot_session(boot)
		self.assertEqual(boot.upande_production_coexisting, 1)

	def test_production_yields(self):
		from upande_production.api import record

		self.assertTrue(coexistence.held_back("a_patch"))
		owned = coexistence.legacy_owned()
		self.assertTrue(record.read_only(owned[0]))
		with mock.patch.object(frappe, "get_attr") as get_attr:
			self.assertIsNone(coexistence_hooks.crop_cycle_on_update(frappe._dict(doctype="Crop Cycle"), "on_update"))
		get_attr.assert_not_called()

	def test_production_files_left_alone_for_the_old_apps_records(self):
		from frappe.modules.import_file import read_doc_from_file

		owned = coexistence.legacy_owned()
		dt = "Planting Calendar" if "Planting Calendar" in owned else owned[0]
		folder = frappe.scrub(dt)
		path = frappe.get_app_path("upande_production", "crop_production", "doctype", folder, folder + ".json")
		if not os.path.exists(path):
			self.skipTest(f"{dt} is not in crop_production")
		self.assertIn(("DocType", dt), coexistence_sync._decide(path, [read_doc_from_file(path)]))

	def test_old_paths_go_to_the_old_app(self):
		from upande_production import hooks, legacy_paths

		answered = 0
		for old in hooks.LEGACY_PATHS:
			fn = legacy_paths._loadable(old)
			if fn is not None:
				self.assertIs(legacy_paths.resolve(old), fn, old)
				answered += 1
		self.assertTrue(answered)

	def test_plan_action_refused(self):
		from types import SimpleNamespace

		from upande_production.mobile import crop_production

		if not coexistence.legacy_owns("Production Plan Form"):
			self.skipTest("Production Plan Form is not the old app's here")
		request = SimpleNamespace(get_json=lambda: {"name": "PPF-ANY", "action": "Approve"})
		with mock.patch.object(frappe.local, "request", request, create=True), \
				mock.patch("frappe.model.workflow.apply_workflow") as apply_workflow, \
				mock.patch.object(frappe.db, "set_value") as set_value, mock.patch.object(frappe.db, "rollback"):
			frappe.local.response = frappe._dict()
			crop_production.productionPlanAction()
		apply_workflow.assert_not_called()
		set_value.assert_not_called()
		self.assertIn("still belongs to the old app", frappe.local.response["data"]["error"])
