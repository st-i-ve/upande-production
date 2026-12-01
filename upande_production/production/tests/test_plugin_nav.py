from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api.production import plugin_nav


class TestPluginNav(IntegrationTestCase):
	"""Installed plug-in apps (e.g. UpandeCNP) add sidebar entries through the production_nav hook."""

	def setUp(self):
		self.crops = frappe.get_all("Production Section", fields=["name"])
		if not self.crops:
			self.skipTest("needs a Production Section")

	def _nav(self, entries):
		real = frappe.get_hooks

		def hooks(name=None, *a, **kw):  # only production_nav is faked: permission checks read other hooks
			return entries if name == "production_nav" else real(name, *a, **kw)

		with mock.patch("frappe.get_hooks", side_effect=hooks):
			return plugin_nav(self.crops)

	def test_no_plugins_no_entries(self):
		self.assertEqual(self._nav([]), [])

	def test_entry_on_every_section_without_a_flag(self):
		out = self._nav([{"group": "G", "label": "L", "url": "/x", "doctype": "Production Section"}])
		self.assertEqual(out, [{"group": "G", "label": "L", "icon": "", "url": "/x", "sections": None}])

	def test_unreadable_or_missing_doctype_is_hidden(self):
		self.assertEqual(self._nav([{"label": "L", "url": "/x", "doctype": "No Such Doctype"}]), [])
		frappe.set_user("Guest")
		try:
			self.assertEqual(self._nav([{"label": "L", "url": "/x", "doctype": "Production Section"}]), [])
		finally:
			frappe.set_user("Administrator")

	def test_section_flag_limits_the_sections(self):
		on = set(frappe.get_all("Production Section", filters={"enabled": 1}, pluck="name"))
		out = self._nav([{"label": "L", "url": "/x", "section_flag": "enabled"}])
		if on & {c.name for c in self.crops}:
			self.assertEqual(set(out[0]["sections"]), on & {c.name for c in self.crops})
		self.assertEqual(self._nav([{"label": "L", "url": "/x", "section_flag": "no_such_flag"}]), [])

	def test_malformed_entries_are_skipped(self):
		self.assertEqual(self._nav(["a string", {"label": "no url"}, {"url": "/no-label"}]), [])
