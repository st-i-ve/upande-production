from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import labourpay as api
from upande_production.production.logic import attendance, labour, work
from upande_production.production.logic.labour import DEFAULTS
from upande_production.production.tests.labour_mode import use_builtin_labour


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	frappe.db.commit()  # the API envelope rolls back on an error; committed fixtures survive that (cleaned in tearDownClass)
	return doc


def _set(**kw):
	for k, v in kw.items():
		frappe.db.set_single_value("Upande Production Settings", k, v)
	frappe.clear_document_cache("Upande Production Settings", "Upande Production Settings")


class TestLabourRules(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make("Farm", farm_name="LP Farm", company=cls.company, abbreviation="LPF",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="LP Crop", crop_key="lp-crop", unit_label="Block", yield_uom="Kg")
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name="LP Weeding", category="Other",
			work_uom="Kg")
		cls.op2 = _make("Field Operation", crop=cls.crop.name, operation_name="LP Pruning", category="Other",
			work_uom="Kg")
		cls.units = []
		cls.unit = _make("Production Unit", unit_name=frappe.generate_hash(length=6), crop=cls.crop.name,
			farm=cls.farm.name, unit_type="Orchard Block", company=cls.company)
		cls.unit2 = _make("Production Unit", unit_name=frappe.generate_hash(length=6), crop=cls.crop.name,
			farm=cls.farm.name, unit_type="Orchard Block", company=cls.company)
		cls.units = [cls.unit, cls.unit2]
		cls.emps = [_make("Employee", first_name=f"LP{i}", gender="Male", date_of_birth="1990-01-01",
			date_of_joining="2020-01-01", company=cls.company) for i in range(3)]
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		for n in frappe.get_all("Casual Labour Work", filters={"employee": ("in", [e.name for e in cls.emps])},
				pluck="name"):
			doc = frappe.get_doc("Casual Labour Work", n)
			if doc.docstatus == 1:
				doc.flags.ignore_links = True
				doc.cancel()
			frappe.delete_doc("Casual Labour Work", n, force=True)
		for n in frappe.get_all("Casual Labour Attendance", filters={"employee": ("in", [e.name for e in cls.emps])},
				pluck="name"):
			frappe.delete_doc("Casual Labour Attendance", n, force=True)
		_set(**DEFAULTS)
		for doc in (*cls.units, cls.op, cls.op2, cls.crop, *cls.emps, cls.farm):
			frappe.delete_doc(doc.doctype, doc.name, force=True)
		if frappe.db.exists("User", "lp_viewer@example.com"):
			frappe.delete_doc("User", "lp_viewer@example.com", force=True)
		frappe.db.commit()
		super().tearDownClass()

	def setUp(self):
		# built-in labour (a connected site would send this work to Work Management)
		_set(**DEFAULTS)
		self._clean()

	def tearDown(self):
		frappe.set_user("Administrator")

	def _clean(self):
		for n in frappe.get_all("Casual Labour Work", filters={"employee": ("in", [e.name for e in self.emps])}, pluck="name"):
			doc = frappe.get_doc("Casual Labour Work", n)
			if doc.docstatus == 1:
				doc.cancel()
			frappe.delete_doc("Casual Labour Work", n, force=True)
		for n in frappe.get_all("Casual Labour Attendance", filters={"employee": ("in", [e.name for e in self.emps])},
				pluck="name"):
			frappe.delete_doc("Casual Labour Attendance", n, force=True)

	def _work(self, emp=0, day=None, op=None, unit=None, qty=5, **kw):
		return _make("Casual Labour Work", work_date=day or today(), employee=self.emps[emp].name,
			unit=(unit or self.unit).name, operation=(op or self.op).name, qty=qty, uom="Kg",
			**kw)


	# -- guards --------------------------------------------------------------

	def test_duplicate_rules(self):
		self._work()
		with self.assertRaises(frappe.ValidationError):
			self._work()
		_set(duplicate_rule="Warn")
		w = self._work()
		self.assertIn("already recorded", w.rule_notes)
		_set(duplicate_rule="Off")
		self.assertFalse(self._work().rule_notes)
		# a different unit is not a duplicate
		_set(duplicate_rule="Block")
		self._work(1)
		self._work(1, unit=self.unit2)

	def test_multiple_jobs(self):
		self._work()
		_set(multiple_jobs_per_day="Allow")
		self.assertFalse(self._work(op=self.op2).rule_notes)
		_set(multiple_jobs_per_day="Warn")
		w = self._work(op=self.op2, unit=self.unit2)
		self.assertIn("another job", w.rule_notes)
		_set(multiple_jobs_per_day="Block")
		with self.assertRaises(frappe.ValidationError):
			self._work(op=self.op2, unit=self.unit2, qty=3)

	def test_dates(self):
		with self.assertRaises(frappe.ValidationError):
			self._work(day=add_days(today(), 1))
		self._work(day=add_days(today(), -400))  # 0 = no limit
		_set(max_backdate_days=7)
		with self.assertRaises(frappe.ValidationError):
			self._work(1, day=add_days(today(), -8))
		self._work(1, day=add_days(today(), -7))

	def test_attendance_required(self):
		d = today()
		_set(attendance_required=1)
		with self.assertRaises(frappe.ValidationError):
			self._work()
		attendance.mark([self.emps[0].name], d, "Absent")
		with self.assertRaises(frappe.ValidationError):
			self._work()
		attendance.mark([self.emps[0].name], d, "Half Day")
		self._work()
		self.assertEqual(attendance.day_status(self.emps[0].name, d), "Half Day")
		self.assertIsNone(attendance.day_status(self.emps[1].name, d))
		# HRMS source reads Attendance only: Production marks are ignored
		_set(attendance_source="HRMS Attendance")
		self.assertIsNone(attendance.day_status(self.emps[0].name, d))
		_set(attendance_source="Both")
		self.assertEqual(attendance.day_status(self.emps[0].name, d), "Half Day")

	def test_attendance_unique_and_bulk(self):
		d = today()
		names = attendance.mark([e.name for e in self.emps], d, "Present")
		self.assertEqual(len(names), 3)
		again = attendance.mark([self.emps[0].name], d, "Off")
		self.assertEqual(again, [names[0]])
		self.assertEqual(frappe.db.get_value("Casual Labour Attendance", names[0], "status"), "Off")
		with self.assertRaises(frappe.ValidationError):
			_make("Casual Labour Attendance", employee=self.emps[0].name, date=d)
		self.assertEqual(frappe.db.get_value("Casual Labour Attendance", names[0], "marked_by"), frappe.session.user)
		self.assertEqual(len(api.attendance_day(d)["rows"]), 3)

	def test_existing_flows_still_record(self):
		# unplanned work and a planned task's tick-off pass the guards
		names = work.record_unplanned_work(self.unit.name, self.op.name, [{"employee": self.emps[0].name, "qty": 2}], today())
		self.assertEqual(len(names), 1)

	def test_modes(self):
		self.assertFalse(labour.connected() and not labour.inbound_available())
		_set(labour_mode="Built-in")
		self.assertFalse(labour.connected())
		st = api.labour_mode_status()
		self.assertEqual(st["mode"], "Built-in")
		self.assertFalse(st["labour_in_work_management"])
		# asking for Work Management where it cannot receive tasks stays Built-in
		_set(labour_mode="Work Management")
		with patch.object(labour, "inbound_available", return_value=False):
			self.assertFalse(labour.connected())
			self.assertEqual(api.labour_mode_status()["mode"], "Built-in")
		_set(labour_mode="Built-in")

	def test_connect_refused_without_inbound(self):
		with patch.object(labour, "inbound_available", return_value=False):
			self.assertIn("error", api.connect_work_management())
		self.assertEqual(frappe.db.get_single_value("Upande Production Settings", "labour_mode"), "Built-in")

	def test_saving_settings_never_changes_the_mode(self):
		api.save_labour_settings({"labour_mode": "Work Management", "duplicate_rule": "Warn"})
		self.assertEqual(frappe.db.get_single_value("Upande Production Settings", "labour_mode"), "Built-in")
		self.assertEqual(labour.setting("duplicate_rule"), "Warn")

	def test_connected_labour_entry_steps_aside(self):
		"""Connected: unplanned work, work rows and attendance are refused with the pointer (WM faked as present)."""
		# the API envelope below rolls back on its refusal; settle earlier tests' clean-up first so the rollback
		# cannot bring back a row they deleted
		frappe.db.commit()
		before = frappe.db.count("Casual Labour Work", {"employee": self.emps[0].name, "work_date": today()})
		_set(labour_mode="Work Management")
		self.addCleanup(_set, labour_mode="Built-in")
		with patch.object(labour, "wm_installed", return_value=True), \
				patch.object(labour, "inbound_available", return_value=True):
			self.assertTrue(labour.connected())
			with self.assertRaises(labour.LabourInWorkManagement):
				work.record_unplanned_work(self.unit.name, self.op.name, [{"employee": self.emps[0].name, "qty": 2}],
					today())
			with self.assertRaises(labour.LabourInWorkManagement):
				self._work()
			with self.assertRaises(labour.LabourInWorkManagement):
				attendance.mark([self.emps[0].name], today())
			out = api.mark_attendance([self.emps[0].name], today())
			self.assertTrue(out.get("labour_in_work_management"))
		# nothing new was recorded (other tests may have left work for this person today)
		self.assertEqual(frappe.db.count("Casual Labour Work", {"employee": self.emps[0].name, "work_date": today()}), before)

	def test_work_carries_no_pay(self):
		"""Production records the work; pay is Work Management's. An operation's rate per unit is a yardstick for
		the earned-against-paid view only: no work row carries a rate or pay."""
		meta = frappe.get_meta("Casual Labour Work")
		for f in ("rate", "pay_value", "paid", "paid_on", "payroll_reference", "rate_source", "pay_run"):
			self.assertIsNone(meta.get_field(f), f)
		self.assertEqual(frappe.get_meta("Field Operation").get_field("default_rate").permlevel, 1)
		self.assertIsNone(frappe.get_meta("Work Plan Task").get_field("rate"))
		w = self._work(qty=3)
		self.assertEqual((w.qty, w.uom, w.approval_status), (3, "Kg", "Pending"))

	def test_api_settings_and_permissions(self):
		# only labour keys, managers only; no pay settings are kept
		self.assertIn("error", api.save_labour_settings({"company": "x"}))
		self.assertIn("error", api.save_labour_settings({"pay_day": "Thursday"}))
		self.assertEqual(api.save_labour_settings({"duplicate_rule": "Warn"})["duplicate_rule"], "Warn")
		settings = api.get_labour_settings()
		for k in ("pay_period", "pay_week_starts_on", "pay_day", "daily_wage", "pay_reference_prefix"):
			self.assertNotIn(k, settings)
		if not frappe.db.exists("User", "lp_viewer@example.com"):
			_make("User", email="lp_viewer@example.com", first_name="Viewer", send_welcome_email=0,
				roles=[{"role": "Production Viewer"}])
		frappe.set_user("lp_viewer@example.com")
		self.assertIn("error", api.save_labour_settings({"duplicate_rule": "Off"}))
