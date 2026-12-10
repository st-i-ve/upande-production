"""Install contract: before_install adopts what upande_agriculture owned and drops its leftover scripts;
after_sync / after_migrate make what a fresh site needs from code, never client records."""

import json
import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production import hooks, install
from upande_production.patches import remove_unowned_crop_scripts as scripts_patch
from upande_production.production.setup import shared_fields, workflows
from upande_production.tests import not_coexisting

APP = os.path.dirname(install.__file__)


@not_coexisting
class TestInstallHooks(IntegrationTestCase):
	def setUp(self):
		patcher = mock.patch.object(frappe.db, "commit")
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_hooks_are_registered(self):
		self.assertEqual(hooks.before_install, "upande_production.install.before_install")
		self.assertEqual(hooks.after_sync, ["upande_production.install.after_sync"])
		self.assertEqual(hooks.after_migrate[0], "upande_production.install.after_migrate")
		self.assertFalse(getattr(hooks, "after_install", None))

	def test_old_api_paths_still_resolve(self):
		overrides = frappe.get_hooks("override_whitelisted_methods")
		for old in hooks.RENAMED_API_PATHS:
			self.assertIn(frappe.get_attr(overrides[old][-1]), frappe.whitelisted)

	def test_patches_txt_is_only_what_an_install_needs(self):
		lines = [ln.strip() for ln in open(os.path.join(APP, "patches.txt"))
			if ln.strip() and not ln.startswith(("#", "["))]
		self.assertEqual(lines, list(install.INSTALL_PATCHES))
		pre = open(os.path.join(APP, "patches.txt")).read().split("[post_model_sync]")[0]
		self.assertIn("take_over_from_upande_agriculture", pre)

	def test_noop_when_nothing_was_owned_elsewhere(self):
		before = frappe.db.sql("select name, module, custom from tabDocType order by name")
		self.assertIsNone(install.before_install())  # False would abort the install
		self.assertEqual(before, frappe.db.sql("select name, module, custom from tabDocType order by name"))

	def test_adopts_doctypes_from_upande_agriculture(self):
		frappe.db.set_value("DocType", "Greenhouse", "module", "Upande Agriculture", update_modified=False)
		self.assertIsNone(install.before_install())
		self.assertEqual(frappe.db.get_value("DocType", "Greenhouse", "module"), "Crop Production")
		self.assertIsNone(install.before_install())  # idempotent

	def test_after_sync_and_after_migrate_are_idempotent(self):
		install.after_sync()
		install.after_sync()
		install.after_migrate()

	def test_no_client_fixtures(self):
		fixtures = os.path.join(APP, "fixtures")
		self.assertFalse(os.path.exists(os.path.join(fixtures, "scan_location_mapping.json")))
		names = " ".join(sorted(os.listdir(fixtures)))
		for f in os.listdir(fixtures):
			names += open(os.path.join(fixtures, f)).read()
		for client in ("Kaitet", "Karen", "Simotwo", "Chepsito", "Mutara", "Margin Par", "Kariki", "Lokitela"):
			self.assertNotIn(client, names)


class TestDesktopIcon(IntegrationTestCase):
	def test_production_icon_survives_the_duplicate_clean_up(self):
		"""Every migrate deletes an app's App icons that have no desktop_icon/<name>.json once the app has more than
		one (frappe.model.sync.delete_duplicate_icons): Frappe adds "Upande Production" from add_to_apps_screen, so
		"Production" has to be a file, not a fixture (fixtures run after that clean-up's check would)."""
		from frappe.model.sync import check_if_record_exists

		path = os.path.join(APP, "desktop_icon", "production.json")
		icon = json.load(open(path))
		self.assertEqual((icon["name"], icon["icon_type"], icon["app"]), ("Production", "App", "upande_production"))
		self.assertEqual(icon["link_to"], "Production")
		self.assertTrue(check_if_record_exists(type="app", path=APP, entity_type="Desktop Icon", name="Production"))
		self.assertNotIn("Desktop Icon", [f["doctype"] for f in hooks.fixtures])
		self.assertFalse(os.path.exists(os.path.join(APP, "fixtures", "desktop_icon.json")))


@not_coexisting
class TestScriptCleanup(IntegrationTestCase):
	def _client(self, name, dt="Crop Cycle", module=None):
		frappe.get_doc({"doctype": "Client Script", "name": name, "dt": dt, "module": module, "enabled": 1,
			"script": "// test"}).insert(ignore_permissions=True, set_name=name)

	def test_only_named_unowned_scripts_go(self):
		self._client("Crop Cycle Automation")                      # unowned: goes
		self._client("Updated Crop Cycle", module="Crop Production")  # an app's module: stays
		self._client("Crop Cycle Something Else")                  # another name: stays
		removed = scripts_patch.execute()
		self.assertEqual(removed, ["Crop Cycle Automation"])
		self.assertFalse(frappe.db.exists("Client Script", "Crop Cycle Automation"))
		self.assertTrue(frappe.db.exists("Client Script", "Updated Crop Cycle"))
		self.assertTrue(frappe.db.exists("Client Script", "Crop Cycle Something Else"))
		self.assertEqual(scripts_patch.execute(), [])

	def test_a_name_on_another_doctype_stays(self):
		self._client("Crop Cycle - Source & Bay Manager", dt="Item")
		self.assertEqual(scripts_patch.execute(), [])


@not_coexisting
class TestSharedFields(IntegrationTestCase):
	def test_no_customisation_file_points_at_another_apps_doctype(self):
		"""install-app validates every Link / Table on a customised doctype: none of ours may name a doctype
		this app does not ship unless it is a core doctype (frappe, erpnext, hrms, upande_core)."""
		ours = {json.load(open(os.path.join(root, f)))["name"]
			for root, _d, files in os.walk(APP) if os.path.basename(root) != "custom"
			for f in files if f.endswith(".json") and f[:-5] == os.path.basename(root) and "doctype" in root}
		core = {"Warehouse", "Item", "Company", "User", "Currency", "Supplier", "Asset", "Purchase Invoice",
			"Employee", "UOM", "Stock Entry", "Farm", "Bed", "Material Request"}
		custom = os.path.join(APP, "crop_production", "custom")
		for f in os.listdir(custom):
			data = json.load(open(os.path.join(custom, f)))
			self.assertFalse(data.get("links"), f)
			self.assertNotIn(data["doctype"], ("Stock Entry", "Stock Entry Detail"))
			for cf in data["custom_fields"]:
				if cf["fieldtype"] in ("Link", "Table", "Table MultiSelect"):
					self.assertIn(cf["options"], ours | core, f"{f}: {cf['fieldname']}")

	def test_linked_fields_only_where_the_target_exists(self):
		with mock.patch.object(shared_fields, "_doctype_exists", side_effect=lambda n: n != "Block"):
			with mock.patch.object(shared_fields, "create_custom_fields") as ccf:
				made = shared_fields.ensure_linked_fields()
		self.assertNotIn("Crop Cycle.custom_block", made)
		self.assertNotIn("Bed.custom_block", made)
		self.assertIn("Crop Protocol.custom_sf_m1_steps", made)
		ccf.assert_called_once()

	def test_workflows_kept_when_present(self):
		self.assertEqual([w for w in workflows.WORKFLOWS if frappe.db.exists("Workflow", w) and workflows.ensure_workflow(w)], [])
