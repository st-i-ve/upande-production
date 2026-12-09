"""Pure tests for wm_pay's mapping of Work Management's paid person-days onto production work (no site):
python -m unittest upande_production.production.tests.test_wm_pay_pure"""

import unittest
from datetime import date

from upande_production.production.logic import wm_pay


def row(name, actuals="AC1", employee="E1", day="2026-11-30", qty=8, **kw):
	return {"name": name, "wm_actuals": actuals, "employee": employee, "work_date": day, "qty": qty, **kw}


class TestAllocate(unittest.TestCase):
	def test_one_row_per_cell_gets_the_cell(self):
		rows = [row("W1"), row("W2", employee="E2")]
		cells = {("AC1", "E1", "2026-11-30"): 320, ("AC1", "E2", "2026-11-30"): 300}
		self.assertEqual(wm_pay.allocate(rows, cells), {"W1": 320, "W2": 300})

	def test_dates_match_whatever_their_type(self):
		rows = [row("W1", day=date(2026, 11, 30))]
		self.assertEqual(wm_pay.allocate(rows, {("AC1", "E1", date(2026, 11, 30)): 100}), {"W1": 100})
		self.assertEqual(wm_pay.allocate(rows, {wm_pay.cell_key("AC1", "E1", "2026-11-30"): 100}), {"W1": 100})

	def test_a_cell_keyed_twice_is_split_by_quantity(self):
		rows = [row("W1", qty=6), row("W2", qty=2)]
		out = wm_pay.allocate(rows, {wm_pay.cell_key("AC1", "E1", "2026-11-30"): 400})
		self.assertEqual(out, {"W1": 300, "W2": 100})

	def test_no_quantity_splits_equally(self):
		rows = [row("W1", qty=0), row("W2", qty=None)]
		out = wm_pay.allocate(rows, {wm_pay.cell_key("AC1", "E1", "2026-11-30"): 100})
		self.assertEqual(out, {"W1": 50, "W2": 50})

	def test_unpaid_or_unknown_cells_add_nothing(self):
		rows = [row("W1")]
		cells = {wm_pay.cell_key("AC1", "E1", "2026-12-01"): 320,  # another day
			wm_pay.cell_key("AC2", "E1", "2026-11-30"): 320,  # another actuals (WM's own work)
			wm_pay.cell_key("AC1", "E9", "2026-11-30"): 320,  # another worker
			wm_pay.cell_key("AC1", "E1", "2026-11-30"): 0}
		self.assertEqual(wm_pay.allocate(rows, cells), {})

	def test_same_person_day_on_two_actuals_is_two_cells(self):
		rows = [row("W1", actuals="AC1"), row("W2", actuals="AC2")]
		cells = {wm_pay.cell_key("AC1", "E1", "2026-11-30"): 200, wm_pay.cell_key("AC2", "E1", "2026-11-30"): 150}
		self.assertEqual(wm_pay.allocate(rows, cells), {"W1": 200, "W2": 150})


class TestTotals(unittest.TestCase):
	def test_sums_and_rounds(self):
		items = [{"unit": "U1", "amount": 100.004}, {"unit": "U1", "amount": 50}, {"unit": "U2", "amount": 0}]
		self.assertEqual(wm_pay.sum_by(items, lambda i: i["unit"]), {"U1": 150.0})

	def test_empty(self):
		self.assertEqual(wm_pay.sum_by([], lambda i: i["unit"]), {})


class TestPlace(unittest.TestCase):
	def paid(self, **kw):
		return {"planner": "PL1", "block": "WH1", "task": "T1", "work_date": "2026-11-30", "amount": 320, **kw}

	def test_planner_of_a_plan_task_wins(self):
		out = wm_pay.place([self.paid()], {"PL1": ("U1", "OP1")}, {"WH1": "U9"}, {"T1": "OP9"})
		self.assertEqual(out, [{"unit": "U1", "operation": "OP1", "work_date": date(2026, 11, 30), "amount": 320,
			"employee": None}])

	def test_the_person_paid_is_carried(self):
		out = wm_pay.place([self.paid(employee="E7")], {"PL1": ("U1", "OP1")}, {}, {})
		self.assertEqual(out[0]["employee"], "E7")
		self.assertEqual(wm_pay.sum_by(out + out, lambda i: i["employee"]), {"E7": 640})

	def test_block_and_activity_when_no_plan_task(self):
		out = wm_pay.place([self.paid(planner="PLX")], {"PL1": ("U1", "OP1")}, {"WH1": "U9"}, {"T1": "OP9"})
		self.assertEqual([(o["unit"], o["operation"]) for o in out], [("U9", "OP9")])

	def test_activity_without_operation_keeps_the_amount(self):
		out = wm_pay.place([self.paid(planner=None, task="TX")], {}, {"WH1": "U9"}, {})
		self.assertEqual([(o["unit"], o["operation"], o["amount"]) for o in out], [("U9", None, 320)])

	def test_not_production_work_or_nothing_paid_is_left_out(self):
		self.assertEqual(wm_pay.place([self.paid(planner=None, block="WH2")], {}, {"WH1": "U9"}, {}), [])
		self.assertEqual(wm_pay.place([self.paid(amount=0)], {"PL1": ("U1", "OP1")}, {}, {}), [])


if __name__ == "__main__":
	unittest.main()
