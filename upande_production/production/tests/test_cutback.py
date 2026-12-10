import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.api import cycle_setup as setup_api
from upande_production.production.doctype.production_protocol.production_protocol import validate_tables
from upande_production.production.logic import cutback, plans, rules
from upande_production.production.tests.test_key_events import _make, flower_fixtures

DT = "Production Crop Cycle"


class TestCutback(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		flower_fixtures(cls, "CB")

	def _cycle(self, variety=None, start=None, **kw):
		unit = _make("Production Unit", unit_name=f"CB Block {frappe.generate_hash(length=6)}", unit_type="Orchard Block",
			crop=self.crop.name, farm=self.farm.name, company=self.company)
		return _make(DT, unit=unit.name, crop=self.crop.name, variety=variety or self.interval,
			start_date=start or add_days(today(), -80), status="Active", **kw)

	def _task(self, cycle, op=None):
		y, w = getdate(today()).isocalendar()[:2]
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		plan.append("tasks", {"unit": cycle.unit, "cycle": cycle.name, "operation": op or self.cut, "planned_qty": 1,
			"uom": "Kg", "due_date": today(), "status": "Open"})
		plan.save()
		return plan, plan.tasks[-1].name

	def _set(self, plan, task, status):
		plan = frappe.get_doc("Production Work Plan", plan.name)
		row = next(r for r in plan.tasks if r.name == task)
		row.status = status
		row.completed_at = frappe.utils.now_datetime() if status == "Done" else None
		plan.save()
		return plan

	def _next(self, cycle):
		return frappe.get_all(DT, filters={"previous_cycle": cycle}, fields=["name", "status", "start_date", "cycle_no",
			"protocol", "unit", "variety"])

	def test_done_cutback_task_closes_and_starts_next(self):
		c = self._cycle(protocol=self.proto)
		plan, task = self._task(c)
		plan = self._set(plan, task, "Done")
		c.reload()
		self.assertEqual(c.status, "Closed")
		self.assertEqual(getdate(c.actual_harvest_end), getdate(today()))
		self.assertFalse(c.close_reason)
		self.assertFalse(c.closed_on)
		nxt = self._next(c.name)
		self.assertEqual(len(nxt), 1)
		n = nxt[0]
		self.assertEqual((n.status, getdate(n.start_date), n.cycle_no, n.protocol, n.unit, n.variety),
			("Active", getdate(today()), 2, self.proto, c.unit, self.interval))
		self.assertEqual(c.proposed_next_cycle, n.name)
		self.assertTrue(frappe.db.exists("Comment", {"reference_doctype": DT, "reference_name": c.name,
			"content": ("like", "Cut back on%")}))
		# reopened and done again, or cut back again: still one next cycle
		plan = self._set(plan, task, "Open")
		self._set(plan, task, "Done")
		self.assertEqual(cutback.cut_back(c.name, today())["reason"], "not running")
		self.assertEqual(len(self._next(c.name)), 1)
		self.assertEqual(frappe.db.get_value(DT, c.name, "status"), "Closed")

	def test_planned_proposal_is_activated_not_duplicated(self):
		c = self._cycle(protocol=self.proto, actual_flowering_date=add_days(today(), -40))
		planned = frappe.db.get_value(DT, c.name, "proposed_next_cycle")
		self.assertTrue(planned)
		self.assertEqual(frappe.db.get_value(DT, planned, "status"), "Planned")
		on = add_days(today(), -2)
		res = cutback.cut_back(c.name, on, manual=True)
		self.assertTrue(res["activated"])
		self.assertEqual(res["next"], planned)
		self.assertEqual(frappe.db.get_value(DT, planned, ["status", "start_date"]), ("Active", getdate(on)))
		self.assertEqual(len(self._next(c.name)), 1)

	def test_lifespan_reached_marks_uprooting(self):
		c = self._cycle(protocol=self.proto, existing_cycle=1, planting_date="2019-01-07")
		res = cutback.cut_back(c.name, today(), manual=True)
		self.assertTrue(res["due_for_uprooting"])
		self.assertIsNone(res["next"])
		self.assertEqual(frappe.db.get_value(DT, c.name, ["status", "due_for_uprooting"]), ("Closed", 1))
		self.assertFalse(self._next(c.name))

	def test_continuous_cutback_task_changes_nothing(self):
		c = self._cycle(variety=self.continuous, protocol=self.rose_proto)
		plan, task = self._task(c)
		self._set(plan, task, "Done")
		self.assertEqual(frappe.db.get_value(DT, c.name, "status"), "Active")
		self.assertFalse(self._next(c.name))
		with self.assertRaises(frappe.ValidationError):
			cutback.cut_back(c.name, today(), manual=True)

	def test_other_done_task_changes_nothing(self):
		c = self._cycle(protocol=self.proto)
		plan, task = self._task(c, op=self.weed)
		self._set(plan, task, "Done")
		self.assertEqual(frappe.db.get_value(DT, c.name, "status"), "Active")

	def test_manual_endpoint(self):
		c = self._cycle()  # no protocol cutback row needed
		on = add_days(today(), -1)
		res = setup_api.cut_back(c.name, on)
		self.assertEqual(frappe.db.get_value(DT, c.name, "status"), "Closed")
		self.assertEqual(frappe.db.get_value(DT, res["next"], ["status", "start_date", "cycle_no"]),
			("Active", getdate(on), 2))
		with self.assertRaises(frappe.ValidationError):
			cutback.cut_back(self._cycle().name, add_days(today(), 3), manual=True)  # future

	def test_protocol_rules(self):
		base = {"version_status": "Draft", "key_activities": [{"operation": self.weed, "week": 2},
			{"operation": self.cut, "week": 10}, {"operation": self.cut, "week": 12}]}
		with self.assertRaises(frappe.ValidationError):
			validate_tables(frappe._dict(base))
		once = {"version_status": "Draft", "key_activities": [{"operation": self.cut, "week": 10, "repeats": "First cycle only"}]}
		with self.assertRaises(frappe.ValidationError):
			validate_tables(frappe._dict(once))
		validate_tables(frappe._dict(version_status="Active", key_activities=once["key_activities"]))  # approved: warn only
		p = frappe.get_doc({"doctype": "Production Protocol", "protocol_name": "CB Late", "crop": self.crop.name,
			"variety": self.interval, "key_activities": [{"operation": self.cut, "week": 10},
				{"operation": self.weed, "week": 12}]})
		msgs = [b["message"] for w in rules.rule_check(p) for b in w["breaches"] if b["rule_type"] == "Cutback"]
		self.assertTrue(any("after the cutback in week 10" in m for m in msgs), msgs)
		rose = frappe.get_doc("Production Protocol", self.rose_proto)
		self.assertTrue(any("does not end its cycle" in b["message"] for w in rules.rule_check(rose) for b in w["breaches"]))
