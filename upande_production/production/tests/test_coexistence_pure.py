"""Pure tests for coexistence with upande_agriculture / upande_summer_flowers (no site):
python -m unittest upande_production.production.tests.test_coexistence_pure

The integration side (a faked coexistence on a site) is test_coexistence.py."""

import os
import unittest
from unittest import mock

from upande_production import hooks, install, legacy_paths
from upande_production.production.logic import coexistence, coexistence_classes, coexistence_hooks, coexistence_sync

APP = os.path.dirname(hooks.__file__)
P, AG, SF = "upande_production", "upande_agriculture", "upande_summer_flowers"


def _read(path):
	with open(path) as f:
		return f.read()


class TestHelper(unittest.TestCase):
	def test_is_coexisting(self):
		self.assertTrue(coexistence.is_coexisting((SF,), ["Planting Calendar"]))
		self.assertTrue(coexistence.is_coexisting((AG, SF), ["Crop Cycle", "Crop Protocol"]))
		# taken over: the old apps still installed, owning nothing production ships
		self.assertFalse(coexistence.is_coexisting((AG, SF), []))
		# the old apps gone (Mutara, or after the removal)
		self.assertFalse(coexistence.is_coexisting((), []))
		self.assertFalse(coexistence.is_coexisting((), ["Crop Cycle"]))

	def test_module_app(self):
		defs = {"Crop Production": P, "Upande Core": "upande_core"}
		self.assertEqual(coexistence.module_app("Crop Production", defs), P)
		self.assertEqual(coexistence.module_app("Upande Core", defs), "upande_core")
		# the old modules are known even without their Module Def row
		self.assertEqual(coexistence.module_app("Upande Agriculture", defs), AG)
		self.assertEqual(coexistence.module_app("Summer Flowers", defs), SF)
		self.assertIsNone(coexistence.module_app("", defs))
		self.assertIsNone(coexistence.module_app("Nowhere", defs))

	def test_guard_skips_only_while_coexisting(self):
		handler = coexistence.guard("some.module.fn")
		self.assertEqual(handler.guarded, "some.module.fn")
		target = mock.Mock(return_value="ran")
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence.frappe, "get_attr", return_value=target) as get_attr:
			self.assertIsNone(handler("doc", "validate"))
			get_attr.assert_not_called()
		with mock.patch.object(coexistence, "coexisting", return_value=False), \
				mock.patch.object(coexistence.frappe, "get_attr", return_value=target) as get_attr:
			self.assertEqual(handler("doc", "validate"), "ran")
			get_attr.assert_called_once_with("some.module.fn")
			target.assert_called_once_with("doc", "validate")

	def test_held_back(self):
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence, "legacy_apps", return_value=(SF,)):
			self.assertTrue(coexistence.held_back("a_patch"))
		with mock.patch.object(coexistence, "coexisting", return_value=False):
			self.assertFalse(coexistence.held_back("a_patch"))

	def test_summer_flowers_api_root(self):
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence, "legacy_apps", return_value=(AG, SF)):
			self.assertEqual(coexistence.summer_flowers_api_root(), "upande_summer_flowers.summer_flowers")
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence, "legacy_apps", return_value=(AG,)):
			self.assertEqual(coexistence.summer_flowers_api_root(), "upande_production.summer_flowers")
		with mock.patch.object(coexistence, "coexisting", return_value=False):
			self.assertEqual(coexistence.summer_flowers_api_root(), "upande_production.summer_flowers")


class TestSyncRules(unittest.TestCase):
	def test_production_file_never_overwrites_another_apps_record(self):
		for coexisting in (True, False):
			self.assertTrue(coexistence_sync.decide_doc(P, AG, True, coexisting, (AG, SF), False))
			self.assertTrue(coexistence_sync.decide_doc(P, SF, True, coexisting, (AG, SF), False))
			self.assertTrue(coexistence_sync.decide_doc(P, "upande_propagation", True, coexisting, (AG,), False))
		# its own record, a new record, a record nobody owns outside fixtures: imported
		self.assertIsNone(coexistence_sync.decide_doc(P, P, True, True, (AG, SF), False))
		self.assertIsNone(coexistence_sync.decide_doc(P, AG, False, True, (AG, SF), False))
		self.assertIsNone(coexistence_sync.decide_doc(P, None, True, True, (AG, SF), False))

	def test_old_app_file_never_overwrites_a_taken_over_record(self):
		self.assertTrue(coexistence_sync.decide_doc(SF, P, True, False, (AG, SF), False))
		self.assertTrue(coexistence_sync.decide_doc(AG, P, True, False, (AG, SF), True))
		# its own record: the old app keeps syncing it
		self.assertIsNone(coexistence_sync.decide_doc(SF, SF, True, True, (AG, SF), False))
		# another app's file: not this guard's business
		self.assertIsNone(coexistence_sync.decide_doc("erpnext", P, True, True, (AG, SF), False))
		self.assertIsNone(coexistence_sync.decide_doc(None, P, True, True, (AG, SF), False))

	def test_old_app_file_never_brings_back_what_production_retired(self):
		"""Field Activity: merged into Field Operation by the take-over, its DocType row deleted. upande_summer_flowers
		still ships it; after the take-over its sync would make it again, in module Summer Flowers."""
		d = coexistence_sync.decide_doc
		why = "merged into Field Operation"
		self.assertTrue(d(SF, None, False, False, (AG, SF), False, retired=why))  # gone: not made again
		self.assertTrue(d(SF, SF, True, False, (AG, SF), False, retired=why))  # back already: not refreshed
		# while coexisting it is the old app's, as everything else it ships
		self.assertIsNone(d(SF, SF, True, True, (AG, SF), False, retired=why))
		self.assertIsNone(d(SF, None, False, True, (AG, SF), False, retired=why))
		# production's own files, other apps' files: not this rule
		self.assertIsNone(d(P, None, False, False, (AG, SF), False, retired=why))
		self.assertIsNone(d("erpnext", None, False, False, (AG, SF), False, retired=why))
		self.assertIn(("DocType", "Field Activity"), coexistence_sync.RETIRED)

	def test_fixtures_only_add_while_coexisting(self):
		# a role / navigation block / workflow state (no module): left alone while coexisting
		self.assertTrue(coexistence_sync.decide_doc(P, None, True, True, (AG, SF), True))
		self.assertIsNone(coexistence_sync.decide_doc(P, None, False, True, (AG, SF), True))  # missing: added
		self.assertIsNone(coexistence_sync.decide_doc(P, P, True, True, (AG, SF), True))  # production's own
		self.assertIsNone(coexistence_sync.decide_doc(P, None, True, False, (AG, SF), True))  # taken over

	def test_customisation_files(self):
		d = coexistence_sync.decide_customization
		# coexisting: production's file for a doctype an old app owns or customises is skipped
		self.assertTrue(d(P, "Crop Cycle", True, (AG, SF), AG, set(), set()))
		self.assertTrue(d(P, "Bed", True, (SF,), "upande_core", {"Bed"}, {"Bed"}))
		self.assertIsNone(d(P, "Item", True, (AG,), "erpnext", set(), {"Item"}))
		self.assertIsNone(d(P, "Crop Cycle", False, (AG, SF), P, {"Crop Cycle"}, {"Crop Cycle"}))
		# taken over: the old app's file for a doctype production customises is skipped
		self.assertTrue(d(SF, "Crop Protocol", False, (SF,), P, {"Crop Protocol"}, {"Crop Protocol"}))
		self.assertTrue(d(SF, "Bed", False, (SF,), "upande_core", {"Bed"}, {"Bed"}))
		self.assertIsNone(d(SF, "Material Request", False, (SF,), "erpnext", {"Material Request"}, set()))
		self.assertIsNone(d(SF, "Crop Protocol", True, (SF,), SF, {"Crop Protocol"}, {"Crop Protocol"}))

	def test_app_of_path(self):
		paths = {P: "/b/apps/upande_production/upande_production", SF: "/b/apps/upande_summer_flowers/upande_summer_flowers"}
		self.assertEqual(coexistence_sync.app_of_path(
			"/b/apps/upande_production/upande_production/crop_production/doctype/crop_cycle/crop_cycle.json", paths), P)
		self.assertEqual(coexistence_sync.app_of_path(
			"/b/apps/upande_summer_flowers/upande_summer_flowers/summer_flowers/custom", paths), SF)
		self.assertIsNone(coexistence_sync.app_of_path("/b/apps/upande_production/upande_production_x/a.json", paths))
		self.assertIsNone(coexistence_sync.app_of_path("/b/apps/erpnext/erpnext/x.json", paths))


class TestInstall(unittest.TestCase):
	def test_deferred_patches(self):
		self.assertTrue(set(install.DEFERRED_PATCHES) <= set(install.INSTALL_PATCHES))
		for name in ("take_over_from_upande_agriculture", "take_over_from_upande_summer_flowers",
				"move_out_post_harvest_doctypes", "remove_unowned_crop_scripts",
				"merge_field_activity_into_field_operation", "retire_crop_type", "link_flower_protocols_to_production"):
			self.assertIn(f"upande_production.patches.{name}", install.DEFERRED_PATCHES)
		kept = install.patches_to_run(install.INSTALL_PATCHES, True)
		self.assertFalse(set(kept) & set(install.DEFERRED_PATCHES))
		self.assertIn("upande_production.patches.cycle_crop_groups", kept)
		self.assertEqual(install.patches_to_run(install.INSTALL_PATCHES, False), list(install.INSTALL_PATCHES))

	def test_deferred_patches_hold_themselves_back(self):
		"""Also when a migrate runs them (patches.txt): each asks coexistence.held_back first."""
		for path in install.DEFERRED_PATCHES:
			src = _read(os.path.join(APP, "patches", path.rsplit(".", 1)[1] + ".py"))
			body = src.split("\ndef execute():\n", 1)[1]
			self.assertIn("coexistence.held_back(", body.split("\ndef ", 1)[0], path)


class TestHooks(unittest.TestCase):
	SHARED = ("Crop Cycle", "Crop Protocol", "Block", "Bed", "Greenhouse", "Production Plan Form",
		"Upande Production Settings")

	def test_shared_doc_events_are_guarded(self):
		prefix = "upande_production.production.logic.coexistence_hooks."
		for dt in self.SHARED:
			for event, paths in hooks.doc_events[dt].items():
				for path in [paths] if isinstance(paths, str) else paths:
					self.assertTrue(path.startswith(prefix), (dt, event, path))
					handler = getattr(coexistence_hooks, path[len(prefix):])
					self.assertTrue(handler.guarded.startswith("upande_production."), path)
		# production's own doctypes and Stock Entry are hooked directly
		self.assertFalse(hooks.doc_events["Stock Entry"]["before_submit"].startswith(prefix))

	def test_migrate_and_scheduler_hooks(self):
		self.assertIn("upande_production.production.logic.coexistence_sync.install", hooks.before_migrate)
		self.assertNotIn("upande_production.summer_flowers.protocol_merge.after_migrate", hooks.after_migrate)
		self.assertIn("upande_production.production.logic.coexistence_hooks.protocol_merge_after_migrate",
			hooks.after_migrate)
		self.assertNotIn("upande_production.scheduled.rollup_plan_tasks", hooks.scheduler_events["daily"])
		self.assertIn("upande_production.production.logic.coexistence.boot_session", hooks.boot_session)

	def test_class_overrides_resolve_dynamically(self):
		self.assertEqual(hooks.override_doctype_class, coexistence_classes.HOOK_PATHS)
		self.assertEqual(coexistence_classes.others_override(
			"Crop Cycle", {"Crop Cycle": ["upande_summer_flowers.summer_flowers.crop_cycle.SummerFlowerCropCycle",
				"upande_production.production.logic.coexistence_classes.CropCycle"]}),
			"upande_summer_flowers.summer_flowers.crop_cycle.SummerFlowerCropCycle")
		self.assertIsNone(coexistence_classes.others_override(
			"Bed", {"Bed": ["upande_production.production.logic.coexistence_classes.Bed"]}))
		self.assertIsNone(coexistence_classes.others_override("Bed", {}))

	def test_class_attribute_follows_coexistence(self):
		legacy, ours = type("LegacyBed", (), {}), type("SummerFlowerBed", (), {})
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(coexistence_classes, "legacy_class", return_value=legacy) as lc:
			self.assertIs(coexistence_classes.Bed, legacy)
			lc.assert_called_once_with("Bed")
		with mock.patch.object(coexistence, "coexisting", return_value=False), \
				mock.patch.object(coexistence_classes.frappe, "get_attr", return_value=ours) as get_attr:
			self.assertIs(coexistence_classes.CropCycle, ours)
			get_attr.assert_called_once_with("upande_production.summer_flowers.crop_cycle.SummerFlowerCropCycle")
		with self.assertRaises(AttributeError):
			coexistence_classes.Nothing  # noqa: B018

	def test_every_old_path_goes_through_a_dispatcher(self):
		for old, target in hooks.LEGACY_PATHS.items():
			self.assertTrue(old.startswith(("upande_agriculture.", "upande_summer_flowers.")), old)
			self.assertTrue(target.startswith("upande_production."), target)
			hooked = hooks.override_whitelisted_methods[old]
			self.assertEqual(hooked, f"upande_production.legacy_paths.{legacy_paths.dispatcher_name(old)}")
			self.assertTrue(callable(getattr(legacy_paths, legacy_paths.dispatcher_name(old))))
		# the post-harvest forwards and production's own renames stay hooked directly
		self.assertTrue(hooks.override_whitelisted_methods["upande_agriculture.mobile.api.getBucketStatus"]
			.startswith("upande_production.mobile.post_harvest_paths."))
		for old, new in hooks.RENAMED_API_PATHS.items():
			self.assertEqual(hooks.override_whitelisted_methods[old], new)

	def test_dispatcher_choice(self):
		self.assertEqual(legacy_paths.choose("old.fn", "new.fn", True, True), "old.fn")
		self.assertEqual(legacy_paths.choose("old.fn", "new.fn", True, False), "new.fn")  # the old code lacks it
		self.assertEqual(legacy_paths.choose("old.fn", "new.fn", False, True), "new.fn")

	def test_dispatcher_runs_the_old_function_while_coexisting(self):
		old = "upande_summer_flowers.summer_flowers.api.overview"
		legacy_fn, ours = mock.Mock(return_value="old"), mock.Mock(return_value="new")
		with mock.patch.object(coexistence, "coexisting", return_value=True), \
				mock.patch.object(legacy_paths, "_loadable", return_value=legacy_fn), \
				mock.patch.object(legacy_paths.frappe, "get_attr", return_value=ours):
			self.assertIs(legacy_paths.resolve(old), legacy_fn)
		with mock.patch.object(coexistence, "coexisting", return_value=False), \
				mock.patch.object(legacy_paths, "_loadable", return_value=legacy_fn) as loadable, \
				mock.patch.object(legacy_paths.frappe, "get_attr", return_value=ours) as get_attr:
			self.assertIs(legacy_paths.resolve(old), ours)
			loadable.assert_not_called()
			get_attr.assert_called_once_with(hooks.LEGACY_PATHS[old])


class TestDeskScripts(unittest.TestCase):
	def test_shared_doctype_scripts_stay_out_while_coexisting(self):
		files = [*(hooks.doctype_js["Crop Protocol"]), hooks.doctype_js["Crop Cycle"], hooks.doctype_list_js["Block"]]
		for rel in files:
			src = _read(os.path.join(APP, rel))
			head = src.split("\n(function () {\n", 1)
			self.assertEqual(len(head), 2, f"{rel}: not wrapped in a function scope")
			self.assertTrue(head[1].startswith("if (frappe.boot && frappe.boot.upande_production_coexisting) return;"),
				rel)
			self.assertTrue(src.rstrip().endswith("})();"), rel)
		self.assertIn("upande_production_coexisting", _read(os.path.join(APP, "public/js/sf_calendar.js")))

	def test_www_pages_call_the_old_app_while_coexisting(self):
		for page, ctx in (("crop-cycles.html", "crop_cycles.py"), ("summer-flowers-overview.html",
				"summer_flowers_overview.py")):
			html = _read(os.path.join(APP, "www", page))
			self.assertIn('"{{ sf_api }}.', html, page)
			self.assertNotIn('"upande_production.summer_flowers.', html, page)
			self.assertIn("summer_flowers_api_root()", _read(os.path.join(APP, "www", ctx)))


if __name__ == "__main__":
	unittest.main()
