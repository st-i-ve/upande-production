import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import labourers as api
from upande_production.mobile import api as mobile
from upande_production.patches import crews_to_production_teams
from upande_production.production.logic import production_teams as pt


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


class TestProductionTeamsPure(IntegrationTestCase):
	def test_matches_blank_means_every(self):
		self.assertTrue(pt.matches({"crop": None, "farm": None}, "A", "F"))
		self.assertTrue(pt.matches({"crop": "A", "farm": None}, "A", "F"))
		self.assertFalse(pt.matches({"crop": "B", "farm": None}, "A", "F"))
		self.assertFalse(pt.matches({"crop": None, "farm": "G"}, "A", "F"))
		self.assertTrue(pt.matches({"crop": "B", "farm": "G"}, None, None))


class TestProductionTeams(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		cls.crop = _make("Production Section", crop_name="PT Crop", crop_key="pt-crop", unit_label="Block", yield_uom="Kg")
		cls.other = _make("Production Section", crop_name="PT Other", crop_key="pt-other", unit_label="Block", yield_uom="Kg")
		cls.emps = [_make("Employee", first_name=f"PTE{i}", gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company) for i in range(3)]
		for e in cls.emps:
			_make("Casual Labourer", employee=e.name, active=1)

	def test_save_list_and_crop_narrowing(self):
		api.save_team.__wrapped__("PT Weeding", crop=self.crop.name, team_leader=self.emps[0].name,
			members=[self.emps[1].name, self.emps[2].name])
		api.save_team.__wrapped__("PT Pruning", crop=self.other.name, members=[self.emps[1].name])
		names = {t.name for t in pt.list_teams(self.crop.name)}
		self.assertIn("PT Weeding", names)
		self.assertNotIn("PT Pruning", names)
		(t,) = [t for t in pt.list_teams(self.crop.name) if t.name == "PT Weeding"]
		self.assertEqual([m["employee"] for m in t["members"]], [self.emps[1].name, self.emps[2].name])
		self.assertEqual(t["team_leader_name"], self.emps[0].employee_name)

	def test_duplicate_member_refused(self):
		doc = frappe.new_doc("Production Team")
		doc.team_name = "PT Dup"
		doc.append("members", {"employee": self.emps[0].name})
		doc.append("members", {"employee": self.emps[0].name})
		self.assertRaises(frappe.ValidationError, doc.insert)

	def test_rename_and_membership_follow_labourer(self):
		api.save_team.__wrapped__("PT A", members=[self.emps[0].name])
		r = api.save_team.__wrapped__("PT A2", name="PT A")
		self.assertEqual(r["name"], "PT A2")
		self.assertFalse(frappe.db.exists("Production Team", "PT A"))
		api.save_team.__wrapped__("PT B")
		api.save_labourer.__wrapped__(self.emps[0].name, teams=["PT B"])
		self.assertEqual(pt.teams_of([self.emps[0].name]).get(self.emps[0].name), ["PT B"])
		rows = api.list_labourers.__wrapped__(self.crop.name)
		row = next(r for r in rows["rows"] if r["employee"] == self.emps[0].name) if isinstance(rows, dict) and "rows" in rows else None
		if row:
			self.assertEqual(row["crew"], "PT B")

	def test_add_labourers_joins_team(self):
		api.save_team.__wrapped__("PT Join")
		api.add_labourers.__wrapped__([self.emps[2].name], crew="PT Join")
		self.assertIn("PT Join", pt.teams_of([self.emps[2].name])[self.emps[2].name])

	def test_mobile_list_fills_people(self):
		api.save_team.__wrapped__("PT Mobile", crop=self.crop.name, members=[self.emps[0].name, self.emps[1].name])
		from types import SimpleNamespace
		from unittest.mock import patch

		frappe.response.pop("data", None)
		with patch.object(frappe.local, "request", SimpleNamespace(get_json=lambda: {"crop": self.crop.name}), create=True):
			mobile.productionListTeams()
		teams = frappe.response["data"]
		team = next(t for t in teams if t["name"] == "PT Mobile")
		self.assertEqual({m["name"] for m in team["members"]}, {self.emps[0].name, self.emps[1].name})
		self.assertIn("targets", team["members"][0])

	def test_patch_moves_crew_text(self):
		frappe.db.sql("update `tabCasual Labourer` set crew='PT Old Crew' where name=%s", self.emps[1].name)
		crews_to_production_teams.execute()
		crews_to_production_teams.execute()  # idempotent
		doc = frappe.get_doc("Production Team", "PT Old Crew")
		self.assertEqual([m.employee for m in doc.members], [self.emps[1].name])
