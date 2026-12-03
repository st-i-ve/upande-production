"""Pure tests for the labour connection (Built-in / Work Management) and the plan-task mapping that production sends
to Work Management's inbound.receive_tasks (no site):
python -m unittest upande_production.production.tests.test_labour_connection_pure"""

import unittest
from datetime import date

from upande_production.production.logic import labour, wm_bridge
from upande_production.production.logic.labour import BUILTIN, CONNECTED, LEGACY_AUTO, LEGACY_BUILTIN


class TestConnectionStates(unittest.TestCase):
	def test_effective(self):
		cases = [
			# mode, installed, inbound -> state
			(BUILTIN, False, False, BUILTIN),
			(BUILTIN, True, True, BUILTIN),  # opt-in: installed alone never connects
			(CONNECTED, True, True, CONNECTED),
			(CONNECTED, True, False, BUILTIN),  # an older WM that cannot receive tasks
			(CONNECTED, False, False, BUILTIN),  # WM uninstalled after connecting: forced back
			(LEGACY_AUTO, True, True, CONNECTED),
			(LEGACY_AUTO, True, False, BUILTIN),
			(LEGACY_AUTO, False, False, BUILTIN),
			(LEGACY_BUILTIN, True, True, BUILTIN),
			(None, True, True, BUILTIN),
			("", False, False, BUILTIN),
		]
		for mode, installed, inbound, want in cases:
			self.assertEqual(labour.effective(mode, installed, inbound), want, (mode, installed, inbound))

	def test_settled_rewrites_legacy_only(self):
		self.assertEqual(labour.settled(LEGACY_AUTO, True, True), CONNECTED)
		self.assertEqual(labour.settled(LEGACY_AUTO, True, False), BUILTIN)
		self.assertEqual(labour.settled(LEGACY_AUTO, False, False), BUILTIN)
		self.assertEqual(labour.settled(LEGACY_BUILTIN, True, True), BUILTIN)
		self.assertEqual(labour.settled(None, False, False), BUILTIN)
		# chosen modes are kept as chosen (effective() still forces Built-in when WM goes away)
		self.assertEqual(labour.settled(CONNECTED, False, False), CONNECTED)
		self.assertEqual(labour.settled(BUILTIN, True, True), BUILTIN)
		# idempotent
		for mode in (LEGACY_AUTO, LEGACY_BUILTIN, CONNECTED, BUILTIN, None):
			once = labour.settled(mode, True, True)
			self.assertEqual(labour.settled(once, True, True), once)

	def test_describe_not_installed_says_nothing_about_wm(self):
		d = labour.describe(BUILTIN, False, False)
		self.assertEqual((d["mode"], d["advice"], d["can_connect"], d["connected"]), (BUILTIN, False, False, False))
		self.assertIsNone(d["advice_message"])
		self.assertIsNone(d["message"])
		self.assertFalse(d["labour_in_work_management"])

	def test_describe_installed_not_connected_advises(self):
		d = labour.describe(BUILTIN, True, True)
		self.assertTrue(d["advice"])
		self.assertTrue(d["can_connect"])
		self.assertEqual(d["advice_message"], labour.ADVICE)
		old = labour.describe(BUILTIN, True, False)
		self.assertTrue(old["advice"])
		self.assertFalse(old["can_connect"])
		self.assertEqual(old["advice_message"], labour.OLD_WM)

	def test_describe_connected(self):
		d = labour.describe(CONNECTED, True, True)
		self.assertTrue(d["connected"])
		self.assertTrue(d["labour_in_work_management"])
		self.assertFalse(d["advice"])
		self.assertFalse(d["can_connect"])
		self.assertEqual(d["message"], labour.MESSAGE)


def row(**kw):
	base = {"name": "R1", "unit": "U1", "operation": "OP1", "planned_qty": 16}
	base.update(kw)
	return base


class TestPayload(unittest.TestCase):
	def test_task_payload_carries_source_and_mapping(self):
		p = wm_bridge.task_payload("PWP-0001", "R1", "Farm A", "Block 1 - X", "TASK-0001", "16", date(2026, 11, 30),
			date(2026, 12, 6), "sup@example.com")
		self.assertEqual(p, {"source_doctype": "Work Plan", "source_name": "PWP-0001", "source_row": "R1",
			"farm": "Farm A", "block": "Block 1 - X", "task": "TASK-0001", "quantity": 16.0,
			"from_date": "2026-11-30", "to_date": "2026-12-06", "requested_by": "sup@example.com"})
		self.assertNotIn("requested_by", wm_bridge.task_payload("P", "R", "F", "B", "T", 1, "2026-01-05", "2026-01-11"))
		self.assertEqual(wm_bridge.SOURCE_APP, "Production")

	def test_row_update(self):
		self.assertEqual(wm_bridge.row_update({"status": "created", "planner": "WMP-1", "workflow_state": "Draft"}),
			{"wm_delivery_status": "created", "wm_delivery_message": None, "wm_planner": "WMP-1", "wm_state": "Draft"})
		# a refusal keeps the planner WM names, with WM's words
		out = wm_bridge.row_update({"status": "refused", "planner": "WMP-1", "workflow_state": "Approved",
			"message": "Planner WMP-1 is Approved in Work Management"})
		self.assertEqual((out["wm_delivery_status"], out["wm_planner"], out["wm_state"]), ("refused", "WMP-1", "Approved"))
		self.assertIn("Approved", out["wm_delivery_message"])
		# an error with no planner leaves wm_planner out (the row keeps the one it had)
		self.assertNotIn("wm_planner", wm_bridge.row_update({"status": "error", "message": "no master plan"}))
		self.assertEqual(wm_bridge.row_update(None)["wm_delivery_status"], "error")
		self.assertEqual(wm_bridge.row_update({"status": "weird"})["wm_delivery_status"], "error")

	def test_needs_delivery(self):
		nd = wm_bridge.needs_delivery
		self.assertTrue(nd(None, row()))  # new
		self.assertFalse(nd(None, row(planned_qty=0)))
		self.assertFalse(nd(None, row(unit=None)))
		self.assertFalse(nd(None, row(operation="")))
		sent = row(wm_planner="WMP-1", wm_delivery_status="created")
		self.assertFalse(nd(sent, sent))  # unchanged: no call
		self.assertTrue(nd(sent, {**sent, "planned_qty": 20}))
		self.assertTrue(nd(sent, {**sent, "unit": "U2"}))
		self.assertTrue(nd(sent, sent, forced=True))
		failed = row(wm_delivery_status="error")
		self.assertTrue(nd(failed, failed))  # never got through: try again
		refused = row(wm_planner="WMP-1", wm_delivery_status="refused")
		self.assertFalse(nd(refused, refused))  # a refusal stands until the task changes
		self.assertTrue(nd(refused, {**refused, "planned_qty": 1}))
		legacy = row(wm_planner="WMP-OLD")  # raised by the earlier bridge: WM does not know its source
		self.assertTrue(wm_bridge.is_legacy(legacy))
		self.assertFalse(nd(legacy, {**legacy, "planned_qty": 99}))

	def test_status_update_and_quantities(self):
		t = {"planner": "WMP-1", "workflow_state": "Approved", "close_state": None, "quantity": 16,
			"fulfilled_qty": 12, "confirmed": {"quantity": 8, "amount": 640, "person_days": 2},
			"paid": {"amount": 320, "person_days": 1}}
		u = wm_bridge.status_update(t)
		self.assertEqual(u, {"wm_planner": "WMP-1", "wm_state": "Approved", "wm_fulfilled_qty": 12,
			"wm_confirmed_qty": 8, "wm_person_days": 2})
		self.assertNotIn("amount", str(u))  # no money kept on production's rows
		self.assertEqual(wm_bridge.status_update({**t, "close_state": "Closed"})["wm_state"], "Approved (Closed)")
		self.assertEqual(wm_bridge.with_wm_qty(3, 1, u), (11, 5))  # own 3 + WM 8 done; own 1 + (12 - 8) pending
		self.assertEqual(wm_bridge.with_wm_qty(3, 1, {}), (3, 1))
		self.assertEqual(wm_bridge.with_wm_qty(0, 0, {"wm_fulfilled_qty": 2, "wm_confirmed_qty": 5}), (5, 0))


if __name__ == "__main__":
	unittest.main()
