"""Margin Par safety: the summer flowers take-over moves ownership only, every doctype this app ships belongs to an
installed app's module, permissions are only ever added, the plan workflow is completed on migrate."""

import json
import os
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production import hooks, install, plan_workflow
from upande_production.patches import take_over_from_upande_summer_flowers as sf
from upande_production.production.setup import ownership, permissions
from upande_production.tests import not_coexisting

APP = os.path.dirname(install.__file__)
PATCHES = os.path.join(APP, "patches.txt")


class TestPatchContract(IntegrationTestCase):
	def test_install_patches_follow_patches_txt_sections(self):
		pre, post = open(PATCHES).read().split("[post_model_sync]")
		entries = lambda text: [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.startswith(("#", "["))]  # noqa: E731
		self.assertEqual(entries(pre) + entries(post), list(install.INSTALL_PATCHES))
		for path in install.AFTER_SYNC_PATCHES:
			self.assertIn(path, entries(post), "an after_sync patch must be post_model_sync")
		for path in ("take_over_from_upande_agriculture", "take_over_from_upande_summer_flowers"):
			self.assertIn(f"upande_production.patches.{path}", entries(pre))
			self.assertNotIn(f"upande_production.patches.{path}", install.AFTER_SYNC_PATCHES)

	def test_uninstall_hook_is_registered(self):
		self.assertEqual(hooks.before_app_uninstall, ["upande_production.install.before_app_uninstall"])

	def test_no_customisation_file_ships_permissions(self):
		"""custom_perms are synced by deleting a doctype's Custom DocPerm rows: they would overwrite the site's."""
		for root, _dirs, files in os.walk(APP):
			if os.path.basename(root) != "custom":
				continue
			for f in files:
				if f.endswith(".json"):
					self.assertFalse(json.load(open(os.path.join(root, f))).get("custom_perms"), f)


@not_coexisting
class TestOwnership(IntegrationTestCase):
	def setUp(self):
		patcher = mock.patch.object(frappe.db, "commit")
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_every_shipped_doctype_is_in_an_installed_apps_module(self):
		"""After the take-overs every doctype JSON of this app is, on the site, in the JSON's module, and that
		module belongs to an installed app (nothing is left where an uninstall would drop it)."""
		installed = set(frappe.get_installed_apps())
		own = set(ownership.modules())
		wrong = []
		for name, module in ownership.shipped()["DocType"].items():
			self.assertIn(module, own, name)
			site_module = frappe.db.get_value("DocType", name, "module")
			app = frappe.db.get_value("Module Def", site_module, "app_name") if site_module else None
			if site_module != module or app not in installed:
				wrong.append((name, site_module, app))
		self.assertEqual(wrong, [])

	def test_summer_flowers_take_over_moves_ownership_only(self):
		frappe.db.set_value("DocType", "Planting Calendar", {"module": "Summer Flowers", "custom": 1}, update_modified=False)
		frappe.db.set_value("Report", "Crop Protocol Yield", "module", "Summer Flowers", update_modified=False)
		cf = frappe.db.get_value("Custom Field", {"dt": "Crop Cycle"}, "name")
		frappe.db.set_value("Custom Field", cf, "module", "Summer Flowers", update_modified=False)
		# a field on a doctype that is not ours and that we do not ship: listed, not moved
		ours = set(frappe.get_all("DocType", filters={"module": ("in", ownership.modules())}, pluck="name"))
		ours |= set(sf.CUSTOMISED)
		shipped = ownership.shipped()["Custom Field"]
		other = next((r.name for r in frappe.get_all("Custom Field", fields=["name", "dt"])
			if r.dt not in ours and r.name not in shipped), None)
		if other:
			frappe.db.set_value("Custom Field", other, "module", "Summer Flowers", update_modified=False)
		rows = frappe.db.count("Planting Calendar")

		report = sf.take_over(verbose=False)
		self.assertIn("Planting Calendar", report["DocType"])
		self.assertEqual(frappe.db.get_value("DocType", "Planting Calendar", ["module", "custom"]), ("Crop Production", 0))
		self.assertEqual(frappe.db.get_value("Report", "Crop Protocol Yield", "module"), "Crop Production")
		self.assertEqual(frappe.db.get_value("Custom Field", cf, "module"), "Crop Production")
		if other:
			self.assertEqual(frappe.db.get_value("Custom Field", other, "module"), "Summer Flowers")
			self.assertIn(f"Custom Field: {other}", report["left"])
		self.assertEqual(frappe.db.count("Planting Calendar"), rows)
		# idempotent, and the install path runs it too
		self.assertIsNone(install.before_install())
		again = sf.take_over(verbose=False)
		self.assertEqual([k for k, v in again.items() if v and k != "left"], [])

	def test_noop_without_summer_flowers(self):
		before = frappe.db.sql("select name, module, custom from tabDocType order by name")
		report = sf.take_over(verbose=False)
		self.assertEqual([k for k, v in report.items() if v and k != "left"], [])
		self.assertEqual(before, frappe.db.sql("select name, module, custom from tabDocType order by name"))

	def test_before_app_uninstall_takes_over_without_committing(self):
		frappe.db.set_value("DocType", "Bed Work Order", "module", "Summer Flowers", update_modified=False)
		frappe.db.commit.reset_mock()
		install.before_app_uninstall("upande_summer_flowers")
		self.assertEqual(frappe.db.get_value("DocType", "Bed Work Order", "module"), "Crop Production")
		frappe.db.commit.assert_not_called()
		install.before_app_uninstall("some_other_app")  # nothing to do

	def test_guarded_patches_are_noops_without_their_data(self):
		from upande_production.patches import merge_field_activity_into_field_operation as merge
		from upande_production.patches import retire_crop_type

		if not frappe.db.table_exists("Field Activity"):
			before = frappe.db.count("Field Operation")
			merge.execute()
			self.assertEqual(frappe.db.count("Field Operation"), before)
		if not frappe.db.exists("DocType", "Crop Type"):
			retire_crop_type.execute()


@not_coexisting
class TestAdditivePermissions(IntegrationTestCase):
	def setUp(self):
		patcher = mock.patch.object(frappe.db, "commit")
		patcher.start()
		self.addCleanup(patcher.stop)

	def _rows(self):
		out = {}
		for table in ("DocPerm", "Custom DocPerm"):
			for r in frappe.get_all(table, fields=["parent", "role", "permlevel", "if_owner", *permissions.PTYPES]):
				out[(table, r.parent, r.role, r.permlevel, r.if_owner)] = {p for p in permissions.PTYPES if r.get(p)}
		return out

	def test_grants_only_add(self):
		before = self._rows()
		permissions.ensure_all()
		after = self._rows()
		for key, ptypes in before.items():
			self.assertIn(key, after, f"row removed: {key}")
			self.assertLessEqual(ptypes, after[key], f"permission switched off: {key}")
		self.assertEqual(permissions.ensure_all(), [])  # idempotent

	def test_approvers_and_production_roles_read_the_field_doctypes(self):
		permissions.ensure_all()
		for dt in ("Crop Cycle", "Greenhouse", "Bed", "Cut Stage"):
			if not frappe.db.exists("DocType", dt):
				continue
			for role in (*permissions.APPROVERS, *permissions.PRODUCTION):
				if frappe.db.exists("Role", role):
					self.assertIn(role, _read_roles(dt), f"{role} cannot read {dt}")

	def test_grant_goes_to_custom_docperm_only_where_the_site_has_some(self):
		dt = "Cut Stage"
		custom = frappe.db.exists("Custom DocPerm", {"parent": dt})
		frappe.db.delete("DocPerm", {"parent": dt, "role": "Production Viewer"})
		frappe.db.delete("Custom DocPerm", {"parent": dt, "role": "Production Viewer"})
		self.assertTrue(permissions.grant(dt, "Production Viewer", permissions.READ))
		table = "Custom DocPerm" if custom else "DocPerm"
		self.assertTrue(frappe.db.exists(table, {"parent": dt, "role": "Production Viewer", "read": 1}))
		self.assertEqual(bool(frappe.db.exists("Custom DocPerm", {"parent": dt})), bool(custom))
		self.assertFalse(permissions.grant(dt, "Production Viewer", permissions.READ))

	def test_restore_grants_back_a_reset_row(self):
		dt = "Greenhouse"
		if frappe.db.exists("Custom DocPerm", {"parent": dt}):
			self.skipTest("Greenhouse has Custom DocPerm here")
		frappe.db.delete("DocPerm", {"parent": dt, "role": "Stock User"})
		saved = {dt: [frappe._dict(role="Stock User", permlevel=0, read=1, write=1)]}
		self.assertEqual(permissions.restore(saved), 1)
		self.assertTrue(frappe.db.exists("DocPerm", {"parent": dt, "role": "Stock User", "read": 1, "write": 1}))


@not_coexisting
class TestPlanWorkflow(IntegrationTestCase):
	def setUp(self):
		patcher = mock.patch.object(frappe.db, "commit")
		patcher.start()
		self.addCleanup(patcher.stop)

	def test_made_or_completed_on_migrate_and_idempotent(self):
		plan_workflow.ensure()
		self.assertTrue(frappe.db.exists("Workflow", plan_workflow.APPROVAL_WORKFLOW))
		self.assertIsNone(plan_workflow.ensure())
		wf = frappe.get_doc("Workflow", plan_workflow.APPROVAL_WORKFLOW)
		# a site's own extra transition stays; a missing standard one comes back
		wf.transitions = [t for t in wf.transitions if t.action != plan_workflow.VERIFY]
		wf.save(ignore_permissions=True)
		self.assertEqual(plan_workflow.ensure(), "updated")
		actions = {t.action for t in frappe.get_doc("Workflow", plan_workflow.APPROVAL_WORKFLOW).transitions}
		self.assertIn(plan_workflow.VERIFY, actions)

	def test_after_migrate_runs_it(self):
		with mock.patch.object(plan_workflow, "ensure", return_value=None) as ensure:
			install.after_migrate()
		ensure.assert_called()


def _read_roles(dt):
	table = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": dt}) else "DocPerm"
	return set(frappe.get_all(table, filters={"parent": dt, "read": 1, "permlevel": 0}, pluck="role"))
