from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from upande_production.production.logic import plugins


def ok_source(unit, limit):
	return [{"date": "2026-03-01", "title": "Older", "source": "A"}, {"date": "2026-05-01", "title": "Newer", "detail": "d",
		"source": "A", "url": "/a"}, {"title": "no date"}, "not a dict"]


def broken_source(unit, limit):
	raise RuntimeError("plug-in fault")


class TestPluginActivity(IntegrationTestCase):
	"""Installed plug-in apps put their records on production's block through production_unit_activity, and read
	where each block stands through units_context."""

	def _activity(self, paths, unit="X"):
		real = frappe.get_hooks

		def hooks(name=None, *a, **kw):
			return paths if name == "production_unit_activity" else real(name, *a, **kw)

		with mock.patch("frappe.get_hooks", side_effect=hooks):
			return plugins.unit_activity(unit)

	def test_no_plugins_nothing_shown(self):
		self.assertEqual(self._activity([]), [])

	def test_rows_newest_first_malformed_dropped(self):
		out = self._activity([f"{__name__}.ok_source"])
		self.assertEqual([r["title"] for r in out], ["Newer", "Older"])
		self.assertEqual(out[0], {"date": "2026-05-01", "title": "Newer", "detail": "d", "source": "A", "url": "/a"})

	def test_a_broken_plugin_costs_only_its_rows(self):
		with mock.patch("frappe.log_error"):
			out = self._activity([f"{__name__}.broken_source", f"{__name__}.ok_source"])
		self.assertEqual(len(out), 2)

	def test_units_context(self):
		self.assertEqual(plugins.units_context([]), {})
		unit = frappe.db.get_value("Production Unit", {"is_group": 0}, "name")
		if not unit:
			self.skipTest("needs a Production Unit")
		c = plugins.units_context([unit, "_No Such Unit"])
		self.assertEqual(set(c), {unit})
		for key in ("unit_name", "farm", "section", "variety", "area_ha", "plant_count", "current_stage", "cycle_week", "labour"):
			self.assertIn(key, c[unit])
		self.assertEqual(set(c[unit]["labour"]), {"entries", "workers", "person_days", "days"})
