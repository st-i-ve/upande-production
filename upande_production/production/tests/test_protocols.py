from unittest.mock import patch
import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, today

from upande_production.api import protocols as api
from upande_production.production.doctype.production_protocol.production_protocol import validate_tables
from upande_production.production.logic import approvals, plans, protocols as P
from upande_production.production.logic.weeks import iso_of
from upande_production.production.tests.labour_mode import use_builtin_labour


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def _user(email, role):
	if not frappe.db.exists("User", email):
		_make("User", email=email, first_name=role.split()[-1], send_welcome_email=0, roles=[{"role": role}])
	return email


class TestProtocols(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		use_builtin_labour(cls)
		for uom in ("Kg",):
			if not frappe.db.exists("UOM", uom):
				_make("UOM", uom_name=uom)
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make("Farm", farm_name="TP Farm", company=cls.company, abbreviation="TPF",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="TP Crop", crop_key="tp-crop", unit_label="Block", yield_uom="Kg")
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name="TP Weeding",
			category="Other", work_uom="Kg")
		cls.sup = _user("tp_supervisor@example.com", "Production Supervisor")
		cls.mgr = _user("tp_manager@example.com", "Production Manager")
		cls.viewer = _user("tp_viewer@example.com", "Production Viewer")
		# An api.* endpoint that refuses rolls the transaction back (api/envelope.py), which would wipe fixtures made
		# above and break every later test: commit them, and remove them in tearDownClass.
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.db.rollback()  # whatever the last test left open
		frappe.set_user("Administrator")
		for name in frappe.get_all("Production Protocol", filters={"crop": cls.crop.name}, pluck="name"):
			frappe.delete_doc("Production Protocol", name, force=True, ignore_missing=True)
		for doctype, name in (("Field Operation", cls.op.name), ("Farm", cls.farm.name), ("Production Section", cls.crop.name)):
			frappe.delete_doc(doctype, name, force=True, ignore_missing=True)
		frappe.db.commit()
		super().tearDownClass()

	def tearDown(self):
		frappe.set_user("Administrator")

	def _active(self, name):
		return _make("Production Protocol", protocol_name=name, crop=self.crop.name, version_status="Active",
			key_activities=[{"operation": self.op.name, "week": 2, "planned_qty": 10}])

	def _pending(self, name):
		a = self._active(name)
		v2 = P.new_version(a.name)["name"]
		P.submit_for_approval(v2)
		return a, v2

	def test_template_carries_pattern_and_seasons(self):
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		item = _make("Item", item_code="TP Hass", item_name="TP Hass", item_group="All Item Groups", stock_uom="Kg",
			is_stock_item=1).name
		v = _make("Production Variety", variety_name="TP Hass", crop=self.crop.name, item=item, is_flowering=1,
			harvest_pattern="Interval", harvest_interval_weeks=52, weeks_to_maturity=130, flowering_pattern="Seasonal",
			flowering_seasons=[{"season_name": "Main", "start_month": "August", "weeks_flowering_to_harvest": 36,
				"crop_share_pct": 100}])
		t = P._template(frappe._dict(variety=v.name))
		self.assertEqual((t["weeks_to_maturity"], t["flowering_pattern"]), (130, "Seasonal"))
		self.assertEqual([(s.season_name, s.start_month) for s in t["flowering_seasons"]], [("Main", "August")])
		self.assertEqual(P._template(frappe._dict(variety=None))["flowering_seasons"], [])

	def test_new_version_copies_steps(self):
		a = self._active("TPV Copy")
		self.assertEqual(a.protocol_family, a.name)
		res = P.new_version(a.name)
		v2 = frappe.get_doc("Production Protocol", res["name"])
		self.assertEqual((v2.version, v2.version_status, v2.previous_version), (2, "Draft", a.name))
		self.assertEqual(v2.protocol_family, a.protocol_family)
		self.assertEqual(len(v2.key_activities), 1)
		self.assertEqual(v2.key_activities[0].planned_qty, 10)
		with self.assertRaises(frappe.ValidationError):  # one in progress at a time
			P.new_version(a.name)

	def test_new_version_only_from_active(self):
		a = self._active("TPV OnlyActive")
		d = frappe.get_doc("Production Protocol", P.new_version(a.name)["name"])
		with self.assertRaises(frappe.ValidationError):
			P.new_version(d.name)

	def test_active_is_read_only(self):
		a = self._active("TPV ReadOnly")
		a.reload()
		a.item = None
		a.key_activities[0].planned_qty = 99
		with self.assertRaises(frappe.ValidationError):
			a.save()

	def test_approve_supersedes_previous(self):
		a, v2 = self._pending("TPV Approve")
		with self.assertRaises(frappe.ValidationError):  # Pending cannot be edited
			d = frappe.get_doc("Production Protocol", v2)
			d.key_activities[0].planned_qty = 1
			d.save()
		P.approve(v2)
		self.assertEqual(frappe.db.get_value("Production Protocol", a.name, "version_status"), "Superseded")
		new = frappe.get_doc("Production Protocol", v2)
		self.assertEqual(new.version_status, "Active")
		self.assertEqual(new.approved_by, "Administrator")
		self.assertTrue(new.approved_at)
		fam = P.list_protocols(self.crop.name)["families"]
		f = next(f for f in fam if f["family"] == a.name)
		self.assertEqual(f["active"], v2)
		self.assertEqual([v["version"] for v in f["versions"]], [2, 1])

	def test_retire_and_unretire(self):
		a = self._active("TPV Retire")
		with self.assertRaises(frappe.ValidationError):  # a reason is required
			P.retire(a.name, "  ")
		frappe.set_user(self.sup)
		with self.assertRaises(frappe.PermissionError):  # managers only
			P.retire(a.name, "No longer used")
		frappe.set_user("Administrator")
		P.retire(a.name, "No longer used")
		d = frappe.get_doc("Production Protocol", a.name)
		self.assertEqual((d.version_status, d.retire_reason, d.retired_by), ("Retired", "No longer used", "Administrator"))
		self.assertTrue(d.retired_at)
		d.key_activities[0].planned_qty = 5
		with self.assertRaises(frappe.ValidationError):  # Retired is read-only
			d.save()
		with self.assertRaises(frappe.ValidationError):  # no new version of a retired protocol
			P.new_version(a.name)
		fam = next(f for f in P.list_protocols(self.crop.name)["families"] if f["family"] == a.name)
		self.assertIsNone(fam["active"])
		self.assertEqual(fam["versions"][0]["retire_reason"], "No longer used")
		with self.assertRaises(frappe.ValidationError):  # only a Retired version can be un-retired
			P.unretire(_make("Production Protocol", protocol_name="TPV Retire Other", crop=self.crop.name).name)
		P.unretire(a.name)
		d.reload()
		self.assertEqual((d.version_status, d.retire_reason, d.retired_by), ("Active", None, None))

	def test_retire_refused_while_version_in_progress(self):
		a, v2 = self._pending("TPV Retire Busy")
		with self.assertRaises(frappe.ValidationError):
			P.retire(a.name, "Changing it")
		with self.assertRaises(frappe.ValidationError):  # a Pending version is not the Active one
			P.retire(v2, "Changing it")

	def test_send_back_needs_note(self):
		a, v2 = self._pending("TPV SendBack")
		with self.assertRaises(frappe.ValidationError):
			P.send_back(v2, "  ")
		P.send_back(v2, "Rate too high")
		d = frappe.get_doc("Production Protocol", v2)
		self.assertEqual((d.version_status, d.review_note), ("Draft", "Rate too high"))
		d.key_activities[0].planned_qty = 5  # editable again
		d.save()
		P.submit_for_approval(v2)
		with self.assertRaises(frappe.ValidationError):
			P.reject(v2, "")
		P.reject(v2, "No")
		self.assertEqual(frappe.db.get_value("Production Protocol", v2, "version_status"), "Rejected")

	def test_permissions(self):
		frappe.db.rollback()  # drop earlier tests' open data: the commit below must not keep it
		a, v2 = self._pending("TPV Perms")
		frappe.db.commit()  # a refused api call rolls back to here; tearDownClass removes the protocols
		frappe.set_user(self.sup)
		with self.assertRaises(frappe.PermissionError):
			P.approve(v2)
		self.assertIn("error", api.approve(v2))
		self.assertIn("error", api.send_back(v2, "x"))
		d = frappe.get_doc("Production Protocol", P.new_version(self._active("TPV Perms2").name)["name"])
		self.assertNotIn("error", api.submit_for_approval(d.name))  # supervisors draft and submit
		frappe.set_user(self.viewer)
		self.assertIn("error", api.new_version(a.name))
		frappe.set_user(self.mgr)
		self.assertNotIn("error", api.approve(v2))

	def test_diff(self):
		a = self._active("TPV Diff")
		v2 = frappe.get_doc("Production Protocol", P.new_version(a.name)["name"])
		v2.key_activities[0].planned_qty = 12
		v2.append("cultural_activities", {"operation": self.op.name, "schedule": "Interval", "interval_weeks": 2})
		v2.save()
		d = P.diff(v2.name)
		kinds = sorted(s["change"] for s in d["steps"])
		self.assertEqual(kinds, ["added", "changed"])
		ch = next(s for s in d["steps"] if s["change"] == "changed")
		self.assertEqual(ch["changes"], [{"field": "planned_qty", "before": 10, "after": 12}])

	def test_protocol_diff_per_table(self):
		a = self._active("TPV DiffTable")
		v2 = frappe.get_doc("Production Protocol", P.new_version(a.name)["name"])
		v2.append("cultural_activities", {"operation": self.op.name, "schedule": "Interval", "interval_weeks": 2})
		v2.save()
		d = P.diff(v2.name)
		self.assertEqual([(s["table"], s["change"]) for s in d["steps"]], [("cultural_activities", "added")])
		row = P._row(v2)
		self.assertIn("key_activities", row)
		self.assertIn("lifespan_years", row)
		P.save_draft({"name": v2.name, "key_activities": [{"name": "x", "operation": self.op.name, "week": 3}],
			"cultural_activities": []})
		v2.reload()
		self.assertEqual((v2.key_activities[0].week, len(v2.cultural_activities)), (3, 0))

	def test_only_active_plans(self):
		unit = _make("Production Unit", unit_name="TP Unit", unit_type="Orchard Block", crop=self.crop.name,
			farm=self.farm.name, company=self.company)
		a = self._active("TPV Plans")
		v2 = P.new_version(a.name)["name"]  # Draft
		with self.assertRaises(frappe.ValidationError):  # drafts cannot be offered for new cycles
			_make("Production Crop Cycle", unit=unit.name, crop=self.crop.name,
				start_date=add_days(today(), -7), protocol=v2, status="Active")
		cy = _make("Production Crop Cycle", unit=unit.name, crop=self.crop.name,
			start_date=add_days(today(), -7), protocol=a.name, status="Active")
		monday = add_days(today(), -frappe.utils.getdate(today()).weekday())
		y, w = iso_of(monday)
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, y, w)
		self.assertGreater(plans.generate_week(plan.name), 0)
		# once a draft is pinned (forced) it still does not plan
		frappe.db.set_value("Production Protocol", a.name, "version_status", "Draft")
		plan2 = plans.get_or_create_plan(self.crop.name, self.farm.name, *iso_of(add_days(monday, 7)))
		self.assertEqual(plans.generate_week(plan2.name), 0)
		# superseded versions keep driving the cycles pinned to them
		frappe.db.set_value("Production Protocol", a.name, "version_status", "Superseded")
		self.assertGreaterEqual(plans.generate_week(plan2.name), 0)
		self.assertEqual(cy.protocol, a.name)

	def test_counts(self):
		self._pending("TPV Count")
		res = approvals.approval_counts()
		row = next(c for c in res["crops"] if c["crop"] == self.crop.name)
		self.assertEqual(row["protocols_pending"], 1)
		self.assertGreaterEqual(res["protocols_pending"], 1)
		for k in ("pending", "stale", "crop_key"):
			self.assertIn(k, row)
		self.assertIn("total", res)

	# -- times per week -----------------------------------------------------------

	def test_plan_task_carries_times_per_week(self):
		unit = _make("Production Unit", unit_name="TPW Unit", unit_type="Orchard Block", crop=self.crop.name,
			farm=self.farm.name, company=self.company)
		p = _make("Production Protocol", protocol_name="TPW Plan", crop=self.crop.name, version_status="Active",
			cultural_activities=[{"operation": self.op.name, "schedule": "Interval", "interval_weeks": 1,
				"times_per_week": 3, "planned_qty": 5, "description": "Irrigate"}])
		cy = _make("Production Crop Cycle", unit=unit.name, crop=self.crop.name, start_date=add_days(today(), -7),
			protocol=p.name, status="Active")
		monday = add_days(today(), -frappe.utils.getdate(today()).weekday())
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, *iso_of(monday))
		self.assertGreater(plans.generate_week(plan.name), 0)
		plan.reload()
		t = next(x for x in plan.tasks if x.cycle == cy.name)
		self.assertEqual((t.times_per_week, t.planned_qty), (3, 15))
		self.assertTrue(t.note.startswith("\u00d73 this week"))

	def test_diff_shows_times_per_week(self):
		a = _make("Production Protocol", protocol_name="TPW Diff", crop=self.crop.name, version_status="Active",
			cultural_activities=[{"operation": self.op.name, "schedule": "Interval", "interval_weeks": 1}])
		v2 = P.new_version(a.name)["name"]
		P.save_draft({"name": v2, "cultural_activities": [{"operation": self.op.name, "schedule": "Interval",
			"interval_weeks": 1, "times_per_week": 3}]})
		ch = P.diff(v2)["steps"][0]["changes"]
		self.assertEqual([(c["field"], c["before"], c["after"]) for c in ch], [("times_per_week", 1, 3)])

	# -- new protocol -------------------------------------------------------------

	def test_create_protocol_draft_v1(self):
		out = api.create_protocol(self.crop.name, "  NP  Fresh ")
		self.assertEqual((out["name"], out["version"], out["version_status"]), ("NP Fresh", 1, "Draft"))
		doc = frappe.get_doc("Production Protocol", "NP Fresh")
		self.assertEqual((doc.protocol_family, doc.crop, len(doc.key_activities)), ("NP Fresh", self.crop.name, 0))
		fam = next(f for f in P.list_protocols(self.crop.name)["families"] if f["family"] == "NP Fresh")
		self.assertEqual((fam["active"], len(fam["versions"])), (None, 1))

	def _refused(self, *args, exc=frappe.ValidationError, **kw):
		with self.assertRaises(exc) as cm:
			P.create_protocol(*args, **kw)
		return str(cm.exception)

	def test_create_protocol_refuses_blank_duplicate_and_wrong_variety(self):
		# (through the logic: the API envelope rolls the test's fixtures back on an error)
		self.assertIn("name", self._refused(self.crop.name, "  "))
		api.create_protocol(self.crop.name, "NP Dup")
		self.assertIn("already exists", self._refused(self.crop.name, "NP Dup"))
		other = _make("Production Section", crop_name="NP Other", crop_key="np-other", unit_label="Block", yield_uom="Kg")
		if not frappe.db.exists("Item Group", "All Item Groups"):
			_make("Item Group", item_group_name="All Item Groups", is_group=1)
		item = _make("Item", item_code="NP Hass", item_name="NP Hass", item_group="All Item Groups", stock_uom="Kg",
			is_stock_item=1).name
		v = _make("Production Variety", variety_name="NP Var", crop=other.name, item=item)
		self.assertIn("belongs to", self._refused(self.crop.name, "NP Var Proto", variety=v.name))
		self.assertIn("Choose a crop", self._refused("", "NP NoCrop"))

	def test_create_protocol_copies_activities(self):
		src = self._active("NP Source")
		src.append("cultural_activities", {"operation": self.op.name, "schedule": "Interval", "interval_weeks": 2,
			"times_per_week": 3})
		src.flags.protocol_transition = True
		src.save()
		out = api.create_protocol(self.crop.name, "NP Copy", copy_from=src.name)
		doc = frappe.get_doc("Production Protocol", out["name"])
		self.assertEqual(doc.version_status, "Draft")
		self.assertEqual((doc.key_activities[0].week, doc.cultural_activities[0].times_per_week), (2, 3))
		self.assertNotEqual(doc.key_activities[0].name, src.key_activities[0].name)
		self.assertEqual(frappe.db.get_value("Production Protocol", src.name, "version_status"), "Active")
		other = _make("Production Section", crop_name="NP Other2", crop_key="np-other2", unit_label="Block", yield_uom="Kg")
		self.assertIn("another crop", self._refused(other.name, "NP Cross", copy_from=src.name))

	def test_create_protocol_permissions(self):
		frappe.set_user(self.viewer)
		self._refused(self.crop.name, "NP Viewer", exc=frappe.PermissionError)
		frappe.set_user(self.sup)
		self.assertEqual(api.create_protocol(self.crop.name, "NP Sup")["version_status"], "Draft")

	def test_create_protocol_avocado_only_user(self):
		from upande_production.production.logic.avocado_role import ROLE, setup

		setup()
		avocado = frappe.db.get_value("Production Section", {"crop_key": "avocado"})
		if not avocado:
			avocado = _make("Production Section", crop_name="NP Avocado", crop_key="avocado", unit_label="Block",
				yield_uom="Kg").name
		email = "np_avocado@example.com"
		if not frappe.db.exists("User", email):
			_make("User", email=email, first_name="Avo", send_welcome_email=0, roles=[{"role": ROLE}])
		from upande_production.production.tests.role_limits import limit_role, unlimit

		rows = limit_role(ROLE, avocado)  # the role sees only the avocado section
		try:
			frappe.set_user(email)
			self._refused(self.crop.name, "NP Not Avocado", exc=frappe.PermissionError)
			self.assertFalse(frappe.db.exists("Production Protocol", "NP Not Avocado"))
			self.assertEqual(P.create_protocol(avocado, "NP Avocado Proto")["version_status"], "Draft")
		finally:
			frappe.set_user("Administrator")
			unlimit(rows)

class TestProtocolTables(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		cls.crop = _make("Production Section", crop_name="TPT Crop", crop_key="tpt-crop", unit_label="Block", yield_uom="Kg")
		mk = lambda n, t: _make("Field Operation", crop=cls.crop.name, operation_name=n, category="Other",
			work_uom="Kg", activity_type=t).name
		cls.cap, cls.key, cls.cul = mk("TPT Excavate", "Capital"), mk("TPT Prune", "Key activity"), mk("TPT Weed", "Cultural")

	def _doc(self, **kw):
		return frappe._dict({"key_activities": [], "cultural_activities": [], **kw})

	def test_key_activities_out_of_week_order_refused(self):
		d = self._doc(key_activities=[{"operation": self.key, "week": 7}, {"operation": self.key, "week": 3}])
		with self.assertRaises(frappe.ValidationError) as cm:
			validate_tables(d)
		self.assertIn("Row 2 (week 3) comes after row 1 (week 7)", str(cm.exception))
		validate_tables(self._doc(key_activities=[{"operation": self.key, "week": 3}, {"operation": self.key, "week": 3}]))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(key_activities=[{"operation": self.key, "week": None}]))

	def test_pre_planting_weeks_and_later_cycle_week(self):
		# weeks of 0 or less are before planting, listed first; down to MIN_KEY_WEEK
		validate_tables(self._doc(key_activities=[{"operation": self.key, "week": -2}, {"operation": self.key, "week": 0},
			{"operation": self.key, "week": 22, "later_cycle_week": 20}]))
		with self.assertRaises(frappe.ValidationError) as cm:
			validate_tables(self._doc(key_activities=[{"operation": self.key, "week": 0}, {"operation": self.key, "week": -1}]))
		self.assertIn("Row 2 (week -1) comes after row 1 (week 0)", str(cm.exception))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(key_activities=[{"operation": self.key, "week": -13}]))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(key_activities=[{"operation": self.key, "week": 3, "later_cycle_week": -1}]))

	def test_cultural_later_cycle_fields(self):
		validate_tables(self._doc(cultural_activities=[{"operation": self.cul, "schedule": "Interval", "interval_weeks": 1,
			"later_cycle_timing": 1, "later_cycle_establishment_weeks": 0, "later_cycle_occurrences": 4}]))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(cultural_activities=[{"operation": self.cul, "schedule": "Interval",
				"interval_weeks": 1, "later_cycle_occurrences": -1}]))

	def test_cultural_interval_rules(self):
		row = lambda **k: self._doc(cultural_activities=[{"operation": self.cul, **k}])
		with self.assertRaises(frappe.ValidationError):
			validate_tables(row(schedule="Interval"))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(row(schedule="As needed", interval_weeks=2))
		validate_tables(row(schedule="As needed"))
		validate_tables(row(schedule="Interval", interval_weeks=2))

	def test_cycle_protocol_operations_types(self):
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(key_activities=[{"operation": self.cap, "week": 1}]))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(cultural_activities=[{"operation": self.cap, "schedule": "As needed"}]))
		with self.assertRaises(frappe.ValidationError):
			validate_tables(self._doc(capital_activities=[{"operation": self.cul}]))
		with self.assertRaises(frappe.ValidationError):  # a protocol holds no capital rows
			validate_tables(self._doc(capital_activities=[{"operation": self.cap}]))

	def test_old_steps_only_protocol_still_saves(self):
		p = _make("Production Protocol", protocol_name="TPT Old", crop=self.crop.name, version_status="Active",
			steps=[{"operation": self.cul, "day_offset": 3, "repeat_count": 1}])
		self.assertEqual(len(p.steps), 1)


class TestConvertSteps(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.crop = frappe.db.get_value("Production Section", "TP Crop") and "TP Crop"
		if not cls.crop:
			cls.crop = _make("Production Section", crop_name="TP Crop", crop_key="tp-crop", unit_label="Block",
				yield_uom="Kg").name
		cls.op = frappe.db.get_value("Field Operation", {"crop": cls.crop, "operation_name": "TC Spray"}) or _make(
			"Field Operation", crop=cls.crop, operation_name="TC Spray", category="Spraying",
			work_uom="Kg").name
		cls.plant = frappe.db.get_value("Field Operation", {"crop": cls.crop, "operation_name": "Planting"}) or _make(
			"Field Operation", crop=cls.crop, operation_name="Planting", category="Other",
			work_uom="Kg", activity_type="Planting").name

	def _old(self, name):
		return _make("Production Protocol", protocol_name=name, crop=self.crop, steps=[
			{"operation": self.op, "day_offset": 16, "repeat_every_days": 14, "repeat_count": 4, "planned_qty": 5,
				"note": "spray"},
			{"operation": self.plant, "day_offset": 0, "repeat_count": 1, "planned_qty": 2}])

	def test_patch_converts_steps(self):
		from upande_production.production.logic.protocol_steps import convert

		doc = self._old("TC Convert")
		self.assertEqual(convert(doc), {"key": 1, "cultural": 1, "capital": 0})
		doc.reload()
		c, k = doc.cultural_activities[0], doc.key_activities[0]
		self.assertEqual((c.schedule, c.interval_weeks, c.establishment_period_weeks, c.description), ("Interval", 2, 2, "spray"))
		self.assertEqual((k.week, k.repeats, k.operation), (1, "First cycle only", self.plant))

	def test_patch_idempotent(self):
		from upande_production.production.logic.protocol_steps import convert

		doc = self._old("TC Idem")
		convert(doc)
		doc.reload()
		self.assertEqual(convert(doc), {"key": 0, "cultural": 0, "capital": 0})
		doc.reload()
		self.assertEqual((len(doc.key_activities), len(doc.cultural_activities)), (1, 1))

	def test_patch_keeps_due_weeks(self):
		from frappe.utils import getdate
		from upande_production.production.logic import schedule, stages

		def weeks(dates, slack=0):
			out = set()
			for d in dates:
				for s in range(-slack, slack + 1):
					out.add(tuple(getdate(add_days(d, 7 * s)).isocalendar()[:2]))
			return out

		frm, to = getdate(today()), getdate(add_days(today(), 182))
		checked = 0
		for cy in frappe.get_all("Production Crop Cycle", filters={"protocol": ("is", "set")},
				fields=["name", "protocol", "start_date", "cycle_no"]):
			proto = frappe.get_doc("Production Protocol", cy.protocol)
			if not proto.steps or not (proto.key_activities or proto.cultural_activities):
				continue
			old = [stages.step_due_date(cy.name, s, k) for s in proto.steps for k in range(int(s.repeat_count or 1))]
			old = [d for d in old if frm <= getdate(d) <= to]
			new = [i["due_date"] for i in schedule.due_items(frappe.get_doc("Production Crop Cycle", cy.name), proto,
				frm, to, stages.harvest_start(cy.name))]
			self.assertLessEqual(weeks(old), weeks(new, 1), f"{cy.name} {cy.protocol}")
			checked += 1
		if not checked:
			self.skipTest("no cycle with a protocol on this site (the demo seed has not run)")

	def _cap(self):
		return frappe.db.get_value("Field Operation", {"crop": self.crop, "operation_name": "TC Capex"}) or _make(
			"Field Operation", crop=self.crop, operation_name="TC Capex", category="Other",
			work_uom="Kg", activity_type="Capital").name

	def test_patch_keeps_repeat_count_as_occurrences(self):
		from upande_production.production.logic.protocol_steps import convert

		doc = self._old("TC Occ")
		convert(doc)
		doc.reload()
		self.assertEqual(doc.cultural_activities[0].occurrences, 4)

	def test_patch_counts_capital_step_but_writes_none(self):
		from upande_production.production.logic.protocol_steps import convert

		doc = _make("Production Protocol", protocol_name="TC Cap", crop=self.crop, steps=[
			{"operation": self._cap(), "day_offset": 0, "repeat_count": 1, "note": "tractor"}])
		self.assertEqual(convert(doc), {"key": 0, "cultural": 0, "capital": 1})
		doc.reload()
		self.assertFalse(doc.get("key_activities") or doc.get("cultural_activities"))  # budgeted on the block now

	def test_backfill_occurrences_on_converted_rows(self):
		from upande_production.production.logic.protocol_steps import backfill_occurrences, convert

		doc = self._old("TC Backfill")
		convert(doc)
		doc.reload()
		frappe.db.set_value("Production Protocol Cultural Activity", doc.cultural_activities[0].name, "occurrences", 0, update_modified=False)
		self.assertGreaterEqual(backfill_occurrences(), 1)
		doc.reload()
		self.assertEqual(doc.cultural_activities[0].occurrences, 4)


class TestProtocolPractice(IntegrationTestCase):
	"""Farm practice on a protocol (beds, lighting, harvest split): step 4 of the standardisation. Feeding is a
	plug-in's (crop nutrition's Fertigation Programme), shown through the production_protocol_feeding hook."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.farm = frappe._dict(name=frappe.db.get_value("Farm", {}, "name"))
		if not cls.farm.name:
			raise cls.skipTest(cls, "needs a Farm")
		cls.sup = _user("tp_supervisor@example.com", "Production Supervisor")

	def setUp(self):
		self.crop = _make("Production Section", crop_name="TPP Crop", crop_key="tpp-crop", unit_label="Block")
		self.op = _make("Field Operation", crop=self.crop.name, operation_name="TPP Weeding", category="Other")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _with_practice(self, name):
		return _make("Production Protocol", protocol_name=name, crop=self.crop.name, version_status="Active",
			key_activities=[{"operation": self.op.name, "week": 2, "planned_qty": 10}],
			farm=self.farm.name, net_bed_m2=30, plants_per_bed=480, lighting_hours_wet=4, lighting_window="22:00-02:00",
			harvest_split=[{"week": 15, "share_pct": 40}, {"week": 16, "share_pct": 60}])

	def test_practice_is_copied_into_a_new_version_and_listed(self):
		a = self._with_practice("TP Practice Copy")
		v2 = frappe.get_doc("Production Protocol", P.new_version(a.name)["name"])
		self.assertEqual((v2.farm, v2.net_bed_m2, v2.plants_per_bed, v2.lighting_hours_wet, v2.lighting_window),
			(self.farm.name, 30, 480, 4, "22:00-02:00"))
		self.assertEqual([(r.week, r.share_pct) for r in v2.harvest_split], [(15, 40), (16, 60)])
		row = next(v for f in P.list_protocols(self.crop.name)["families"] for v in f["versions"] if v["name"] == v2.name)
		self.assertEqual(row["lighting_hours_wet"], 4)

	def test_save_draft_changes_only_the_practice_it_is_sent(self):
		a = self._with_practice("TP Practice Edit")
		v2 = P.new_version(a.name)["name"]
		frappe.set_user(self.sup)
		P.save_draft({"name": v2, "lighting_hours_dry": 3, "harvest_split": [{"week": 15, "share_pct": 100}]})
		frappe.set_user("Administrator")
		d = frappe.get_doc("Production Protocol", v2)
		self.assertEqual((d.lighting_hours_dry, d.lighting_hours_wet), (3, 4))
		self.assertEqual([(r.week, r.share_pct) for r in d.harvest_split], [(15, 100)])
		changed = {f["field"] for f in P.diff(v2)["fields"]}
		self.assertTrue({"lighting_hours_dry", "harvest_split"} <= changed)
		self.assertNotIn("lighting_hours_wet", changed)

	def test_feeding_comes_from_the_plug_in(self):
		a = self._with_practice("TP Practice Feeding")
		row = lambda: next(v for f in P.list_protocols(self.crop.name)["families"] for v in f["versions"] if v["name"] == a.name)
		self.assertEqual((row()["feeding_programme"], row()["feeding_source"]), ([], None))  # no programme for this section
		seen = {}

		def feeding(section, variety, farm):
			seen.update(section=section, variety=variety, farm=farm)
			return {"rows": [{"cycle": "First cycle", "week_from": 1, "week_to": 6, "ec": 1.6, "extra": "dropped"}],
				"source": {"label": "FG-1", "url": "/nutrition_app#/fertigation"}}

		real = frappe.get_hooks
		fake = lambda hook=None, *a, **k: ["fake.feeding"] if hook == "production_protocol_feeding" else real(hook, *a, **k)
		real_attr = frappe.get_attr
		with patch("frappe.get_hooks", fake), patch("frappe.get_attr", lambda path: feeding if path == "fake.feeding" else real_attr(path)):
			r = row()
		self.assertEqual(seen, {"section": self.crop.name, "variety": None, "farm": self.farm.name})
		self.assertEqual(r["feeding_programme"][0]["ec"], 1.6)
		self.assertNotIn("extra", r["feeding_programme"][0])
		self.assertEqual(r["feeding_source"]["label"], "FG-1")

	def test_practice_checks(self):
		bad_split = frappe.get_doc({"doctype": "Production Protocol", "protocol_name": "TP Bad Split", "crop": self.crop.name,
			"key_activities": [{"operation": self.op.name, "week": 2}], "harvest_split": [{"week": 15, "share_pct": 70}, {"week": 16, "share_pct": 60}]})
		self.assertRaises(frappe.ValidationError, bad_split.insert)
