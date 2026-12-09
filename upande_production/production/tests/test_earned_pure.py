"""Pure tests for the earned-against-paid view and the free-text labour term (no site):
python -m unittest upande_production.production.tests.test_earned_pure"""

import unittest
from datetime import date
from frappe import _dict
from unittest import mock

from upande_production.production.logic import earned, labour

OPS = {
	"WEED": {"name": "Weeding", "rate": 10, "work_uom": "Row"},
	"PICK": {"name": "Picking", "rate": 2.5, "work_uom": "Kg"},
	"SCOUT": {"name": "Scouting", "rate": 0, "work_uom": "Row"},
}


def w(employee="E1", operation="WEED", qty=10, uom="Row", day="2026-12-01", name=None):
	return {"employee": employee, "employee_name": name or f"Name {employee}", "operation": operation, "qty": qty,
		"uom": uom, "work_date": day}


class TestRateFor(unittest.TestCase):
	def test_rate_in_the_work_unit(self):
		self.assertEqual(earned.rate_for(OPS["WEED"], "Row"), 10)
		self.assertEqual(earned.rate_for(OPS["WEED"], None), 10)  # a row with no unit is in the work unit

	def test_no_rate_or_another_unit_is_no_rate(self):
		self.assertIsNone(earned.rate_for(OPS["SCOUT"], "Row"))
		self.assertIsNone(earned.rate_for(OPS["PICK"], "Crate"))
		self.assertIsNone(earned.rate_for(None, "Row"))
		self.assertIsNone(earned.rate_for({"rate": -1}, "Row"))


class TestEarned(unittest.TestCase):
	def test_qty_times_rate_summed_per_person(self):
		out = earned.earned_by_person([w(qty=10), w(operation="PICK", qty=40, uom="Kg", day="2026-12-02"),
			w(employee="E2", qty=3)], OPS)
		self.assertEqual(out["E1"]["earned"], 200)  # 10 x 10 + 40 x 2.5
		self.assertEqual(out["E1"]["days"], 2)
		self.assertEqual(out["E1"]["entries"], 2)
		self.assertEqual(out["E1"]["qty_by_uom"], [{"uom": "Kg", "qty": 40}, {"uom": "Row", "qty": 10}])
		self.assertEqual(out["E2"]["earned"], 30)

	def test_work_with_no_rate_is_not_zero(self):
		out = earned.earned_by_person([w(operation="SCOUT", qty=5)], OPS)
		self.assertIsNone(out["E1"]["earned"])
		self.assertEqual((out["E1"]["unpriced_entries"], out["E1"]["unpriced"]), (1, ["Scouting"]))

	def test_partly_priced_counts_only_priced_work(self):
		out = earned.earned_by_person([w(qty=2), w(operation="SCOUT", qty=5), w(operation="PICK", qty=4, uom="Crate")], OPS)
		self.assertEqual(out["E1"]["earned"], 20)
		self.assertEqual(out["E1"]["unpriced"], ["Picking", "Scouting"])
		ops = {(o["operation"], o["uom"]): o for o in out["E1"]["operations"]}
		self.assertEqual(ops[("WEED", "Row")]["earned"], 20)
		self.assertIsNone(ops[("PICK", "Crate")]["earned"])

	def test_unknown_operation_has_no_rate(self):
		out = earned.earned_by_person([w(operation="GONE")], OPS)
		self.assertIsNone(out["E1"]["earned"])


class TestCompare(unittest.TestCase):
	def test_difference_is_earned_less_paid(self):
		e = earned.earned_by_person([w(qty=10), w(employee="E2", qty=5)], OPS)
		res = earned.compare(e, {"E1": 80, "E2": 70})
		rows = {r["employee"]: r for r in res["rows"]}
		self.assertEqual((rows["E1"]["paid"], rows["E1"]["difference"]), (80, 20))  # the work warrants 20 more
		self.assertEqual(rows["E2"]["difference"], -20)  # paid 20 above the work
		self.assertEqual(res["totals"], {"people": 2, "earned": 150, "paid": 150, "difference": 0, "entries": 2,
			"unpriced_entries": 0})

	def test_unpaid_worker_is_paid_zero(self):
		res = earned.compare(earned.earned_by_person([w(qty=1)], OPS), {})
		self.assertEqual((res["rows"][0]["paid"], res["rows"][0]["difference"]), (0, 10))

	def test_no_rate_has_no_difference(self):
		res = earned.compare(earned.earned_by_person([w(operation="SCOUT")], OPS), {"E1": 50})
		r = res["rows"][0]
		self.assertEqual((r["status"], r["earned"], r["paid"], r["difference"]), ("no_rate", None, 50, None))
		self.assertIsNone(res["totals"]["difference"])
		self.assertEqual(res["totals"]["paid"], 50)

	def test_without_work_management_paid_is_unknown(self):
		res = earned.compare(earned.earned_by_person([w(qty=1)], OPS), None)
		self.assertIsNone(res["rows"][0]["paid"])
		self.assertIsNone(res["rows"][0]["difference"])
		self.assertIsNone(res["totals"]["paid"])
		self.assertEqual(res["totals"]["earned"], 10)

	def test_paid_with_no_work_here_shows_paid_only(self):
		res = earned.compare({}, {"E9": 120}, {"E9": "Wanjiru"})
		r = res["rows"][0]
		self.assertEqual((r["employee_name"], r["status"], r["paid"], r["earned"], r["difference"]),
			("Wanjiru", "no_work", 120, None, None))

	def test_rows_sorted_by_name(self):
		e = earned.earned_by_person([w(employee="E1", name="zed"), w(employee="E2", name="Amy")], OPS)
		self.assertEqual([r["employee_name"] for r in earned.compare(e, {})["rows"]], ["Amy", "zed"])


class TestScope(unittest.TestCase):
	UNITS = [
		{"name": "FARM-A", "farm": "A", "is_group": 1, "lft": 1, "rgt": 6},
		{"name": "B1", "farm": "A", "is_group": 0, "lft": 2, "rgt": 3},
		{"name": "B2", "farm": "A", "is_group": 0, "lft": 4, "rgt": 5},
		{"name": "C1", "farm": "C", "is_group": 0, "lft": 7, "rgt": 8},
	]

	def test_all_leaves_by_default(self):
		self.assertEqual(earned.units_in_scope(self.UNITS), ["B1", "B2", "C1"])

	def test_farm_and_unit(self):
		self.assertEqual(earned.units_in_scope(self.UNITS, farm="C"), ["C1"])
		self.assertEqual(earned.units_in_scope(self.UNITS, unit="B2"), ["B2"])
		self.assertEqual(earned.units_in_scope(self.UNITS, unit="FARM-A"), ["B1", "B2"])
		self.assertEqual(earned.units_in_scope(self.UNITS, unit="NOPE"), [])


class TestApiShape(unittest.TestCase):
	"""pay_vs_work with the site reads stubbed: the shape the page reads."""

	def run_view(self, available=True, paid=None):
		units = [_dict(name="B1", unit_name="Block 1", farm="A", is_group=0, lft=2, rgt=3, status="Active")]
		work = [_dict(**w(qty=10)), _dict(**w(operation="SCOUT", qty=3))]
		ops = [_dict(name="WEED", operation_name="Weeding", default_rate=10, work_uom="Row"),
			_dict(name="SCOUT", operation_name="Scouting", default_rate=0, work_uom="Row")]

		def get_all(doctype, **kw):
			return {"Production Unit": units, "Field Operation": ops, "Employee": [("E5", "Paid Only")]}[doctype]

		fake = mock.MagicMock()
		fake.get_all.side_effect = get_all
		fake.db.sql.return_value = work
		with mock.patch.object(earned, "frappe", fake), mock.patch.object(earned, "_", lambda s: s), \
				mock.patch.object(earned, "_range", return_value=(date(2026, 12, 1), date(2026, 12, 7))), \
				mock.patch.object(earned.unit_groups, "names_in_group", return_value={"B1"}), \
				mock.patch.object(earned.wm_pay, "available", return_value=available), \
				mock.patch.object(earned.wm_pay, "by_employee", return_value=paid or {}) as by_emp:
			out = earned.pay_vs_work("Avocado", farm="A")
		return out, by_emp

	def test_shape_with_work_management(self):
		out, by_emp = self.run_view(paid={"E1": 90, "E5": 40})
		by_emp.assert_called_once_with(["B1"], date(2026, 12, 1), date(2026, 12, 7))
		self.assertEqual(set(out), {"from_date", "to_date", "paid_available", "paid_note", "units", "farms", "rows",
			"totals"})
		self.assertTrue(out["paid_available"])
		self.assertEqual(out["units"], [{"name": "B1", "label": "Block 1", "farm": "A", "is_group": 0, "retired": False}])
		rows = {r["employee"]: r for r in out["rows"]}
		self.assertEqual((rows["E1"]["earned"], rows["E1"]["paid"], rows["E1"]["difference"], rows["E1"]["status"]),
			(100, 90, 10, "partly_priced"))
		self.assertEqual((rows["E5"]["employee_name"], rows["E5"]["status"]), ("Paid Only", "no_work"))
		self.assertEqual(out["totals"]["paid"], 130)

	def test_without_work_management(self):
		out, by_emp = self.run_view(available=False)
		by_emp.assert_not_called()
		self.assertFalse(out["paid_available"])
		self.assertTrue(out["paid_note"])
		self.assertIsNone(out["rows"][0]["paid"])
		self.assertEqual(out["rows"][0]["earned"], 100)


class TestLabourTerm(unittest.TestCase):
	def test_singular_guess(self):
		self.assertEqual(labour.singular_of("Value Adders"), "Value Adder")
		self.assertEqual(labour.singular_of("Casual Labourers"), "Casual Labourer")
		self.assertEqual(labour.singular_of("Daily Casuals"), "Daily Casual")
		self.assertEqual(labour.singular_of("Casual Labour"), "Casual Labour")
		self.assertEqual(labour.singular_of("Field Deputies"), "Field Deputy")
		self.assertEqual(labour.singular_of("Bunch Washes"), "Bunch Wash")

	def test_term_of(self):
		self.assertEqual(labour.term_of(None), {"plural": "Casual Labourers", "singular": "Casual Labourer"})
		self.assertEqual(labour.term_of("  Farm   Hands "), {"plural": "Farm Hands", "singular": "Farm Hand"})
		self.assertEqual(labour.term_of("Staff", "Staff member"), {"plural": "Staff", "singular": "Staff member"})

	def test_clean_values(self):
		self.assertEqual(labour.clean_term_values({"labour_term": " Pickers ", "labour_term_singular": None}),
			{"labour_term": "Pickers", "labour_term_singular": ""})
		self.assertEqual(labour.clean_term_values({"duplicate_rule": "Warn"}), {"duplicate_rule": "Warn"})
		with mock.patch.object(labour, "_", lambda s: s), self.assertRaises(Exception):
			labour.clean_term_values({"labour_term": "  "})


if __name__ == "__main__":
	unittest.main()
