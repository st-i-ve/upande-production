"""Splitting and merging production units (logic/unit_changes.py) through the cycle change request flow."""

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate, today

from upande_production.api import cycle_setup as api
from upande_production.production.logic import plans, unit_changes as uc
from upande_production.production.logic.weeks import iso_of
from upande_production.production.tests.cost_centres import assign_cost_centre

UNIT = "Production Unit"
CYCLE = "Production Crop Cycle"
CCR = "Production Cycle Change Request"
TASK = "Work Plan Task"


def _make(doctype, **kw):
	doc = frappe.get_doc({"doctype": doctype, **kw})
	doc.insert()
	return doc


def _user(email, *roles):
	if not frappe.db.exists("User", email):
		_make("User", email=email, first_name=email.split("@")[0], send_welcome_email=0, roles=[{"role": r} for r in roles])
	return email


def _hash():
	return frappe.generate_hash(length=5)


class TestUnitChanges(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		cls.company = frappe.defaults.get_global_default("company") or frappe.db.get_value("Company", {}, "name")
		if not frappe.db.exists("UOM", "Kg"):
			_make("UOM", uom_name="Kg")
		if not frappe.db.exists("Farm Type", "Has Blocks"):
			_make("Farm Type", name="Has Blocks")
		cls.farm = _make("Farm", farm_name="USM Farm", company=cls.company, abbreviation="USM",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.farm2 = _make("Farm", farm_name="USM Farm Two", company=cls.company, abbreviation="USM2",
			farm_type=[{"farm_type": "Has Blocks"}])
		cls.crop = _make("Production Section", crop_name="USM Crop", crop_key="usm-crop", unit_label="Block",
			yield_uom="Kg", uses_crop_cycles=1)
		cls.op = _make("Field Operation", crop=cls.crop.name, operation_name="USM Weeding", category="Other", work_uom="Kg")
		cls.item = _make("Item", item_code="USM Tomato", item_name="USM Tomato", item_group="All Item Groups",
			stock_uom="Kg", is_stock_item=1).name
		cls.protocol = _make("Production Protocol", protocol_name="USM Proto", crop=cls.crop.name, version_status="Active",
			key_activities=[{"operation": cls.op.name, "week": w, "planned_qty": 1} for w in (1, 2, 3)]).name
		cls.zone_type = "USM Zone"
		if not frappe.db.exists("Production Unit Type", cls.zone_type):
			_make("Production Unit Type", unit_type_name=cls.zone_type)
		cls.mgr = _user("usm.mgr@x.test", "Production Manager")
		cls.sup = _user("usm.sup@x.test", "Production Supervisor")
		cls.sup2 = _user("usm.sup2@x.test", "Production Supervisor")
		cls.viewer = _user("usm.viewer@x.test", "Production Viewer")
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		cls._wipe()
		for dt, name in (("Production Protocol", cls.protocol), ("Field Operation", cls.op.name), ("Item", cls.item),
				("Production Section", cls.crop.name), ("Farm", cls.farm.name), ("Farm", cls.farm2.name),
				("Production Unit Type", cls.zone_type)):
			frappe.delete_doc(dt, name, force=True)
		for u in (cls.mgr, cls.sup, cls.sup2, cls.viewer):
			frappe.delete_doc("User", u, force=True)
		frappe.db.commit()
		super().tearDownClass()

	@classmethod
	def _wipe(cls):
		units = frappe.get_all(UNIT, filters={"crop": cls.crop.name}, fields=["name", "cost_center"], order_by="lft desc")
		names = [u.name for u in units] or [""]
		cycles = frappe.get_all(CYCLE, filters={"unit": ("in", names)}, pluck="name")
		requests = set(frappe.get_all(CCR, filters={"unit": ("in", names)}, pluck="name"))
		requests |= set(frappe.get_all(CCR, filters={"cycle": ("in", cycles or [""])}, pluck="name"))
		for p in frappe.get_all("Production Work Plan", filters={"crop": cls.crop.name}, pluck="name"):
			frappe.delete_doc("Production Work Plan", p, force=True)
		for c in cycles:
			frappe.db.set_value(CYCLE, c, {"proposed_next_cycle": None, "previous_cycle": None, "carried_from": None},
				update_modified=False)
		for c in cycles:
			frappe.delete_doc(CYCLE, c, force=True)
		for u in units:
			frappe.db.set_value(UNIT, u.name, {"origin_change": None, "retired_by_change": None}, update_modified=False)
		for u in units:
			frappe.delete_doc(UNIT, u.name, force=True)
		for r in requests:
			frappe.delete_doc(CCR, r, force=True)
		for u in units:
			if u.cost_center and frappe.db.exists("Cost Center", u.cost_center):
				try:
					frappe.delete_doc("Cost Center", u.cost_center, force=True)
				except Exception:
					pass

	def setUp(self):
		frappe.set_user("Administrator")
		self.addCleanup(self._clean)
		self.start = add_days(today(), -40)
		self.unit = self._unit(area=6, plants=600)
		self.cycle = self._cycle(self.unit, area=6, plants=600)
		frappe.db.commit()

	def _clean(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		self._wipe()
		frappe.db.commit()

	# -- helpers ----------------------------------------------------------------------------------------

	def _unit(self, area=5, plants=0, farm=None, unit_type="Orchard Block", parent=None, is_group=0):
		return _make(UNIT, unit_name=f"USM {_hash()}", crop=self.crop.name, farm=farm or self.farm.name,
			unit_type=unit_type, company=self.company, area_ha=area, plant_count=plants,
			parent_production_unit=parent, is_group=is_group).name

	def _cycle(self, unit, area=None, plants=None, status="Active", start=None):
		doc = _make(CYCLE, unit=unit, crop=self.crop.name, item=self.item, protocol=self.protocol,
			start_date=start or self.start, status=status, plant_count=plants)
		if area is not None:
			frappe.db.set_value(CYCLE, doc.name, "area_ha", area, update_modified=False)
		return doc.name

	def as_user(self, user, fn, *a, **kw):
		frappe.set_user(user)
		try:
			return fn(*a, **kw)
		finally:
			frappe.set_user("Administrator")

	def split(self, results=None, user=None, unit=None, **data):
		names = [f"USM S{_hash()}", f"USM S{_hash()}"]
		results = results or [{"unit_name": names[0], "area_ha": 4, "plant_count": 400},
			{"unit_name": names[1], "area_ha": 2, "plant_count": 200}]
		data = {"results": results, "effective_date": today(), "reason": "New irrigation line", **data}
		return self.as_user(user or self.mgr, api.split_unit, unit or self.unit, data)

	def merge(self, units, user=None, **data):
		data = {"unit_name": f"USM M{_hash()}", "effective_date": today(), "reason": "One pivot", **data}
		return self.as_user(user or self.mgr, api.merge_units, units, data)

	def unit_val(self, unit, field):
		return frappe.db.get_value(UNIT, unit, field)

	def copies(self, cycle):
		return frappe.get_all(CYCLE, filters={"carried_from": cycle}, fields=["name", "unit", "area_ha", "plant_count",
			"status", "start_date", "protocol", "item", "previous_cycle", "current_stage"], order_by="unit asc")

	# -- split ------------------------------------------------------------------------------------------

	def test_manager_split_applies(self):
		res = self.split()
		self.assertNotIn("error", res, res)
		a, b = res["units"]
		self.assertEqual(res["retired"], [self.unit])
		self.assertEqual(self.unit_val(self.unit, "status"), "Retired")
		self.assertEqual(self.unit_val(self.unit, "retired_by_change"), res["request"])
		for name, area, plants in ((a, 4, 400), (b, 2, 200)):
			u = frappe.get_doc(UNIT, name)
			self.assertEqual((u.area_ha, u.plant_count, u.status), (area, plants, "Active"))
			self.assertEqual(u.origin_change, res["request"])
			self.assertIn(self.unit, u.derived_from)
			self.assertEqual((u.crop, u.farm, u.unit_type), (self.crop.name, self.farm.name, "Orchard Block"))
		r = frappe.get_doc(CCR, res["request"])
		self.assertEqual((r.action, r.status, r.unit, r.reviewed_by), ("Split unit", "Approved", self.unit, self.mgr))
		self.assertEqual(sorted(x.unit for x in r.units if x.role == "Result"), sorted([a, b]))

	def test_split_makes_no_cost_centres(self):
		old_cc = assign_cost_centre(self.unit)  # accounts assigned the old unit's
		before = frappe.db.count("Cost Center")
		res = self.split()
		self.assertNotIn("error", res, res)
		# the new units wait for accounts: production never makes a cost centre
		self.assertEqual([self.unit_val(u, "cost_center") for u in res["units"]], [None, None])
		self.assertEqual(frappe.db.count("Cost Center"), before)
		# the old unit keeps its cost centre, so its costs stay where they were booked
		self.assertEqual(self.unit_val(self.unit, "cost_center"), old_cc)
		self.assertTrue(frappe.db.exists("Cost Center", old_cc))

	def test_split_reopens_cycles_by_default(self):
		stage = frappe.db.get_value(CYCLE, self.cycle, "current_stage")
		res = self.split()
		old = frappe.get_doc(CYCLE, self.cycle)
		self.assertEqual((old.status, old.unit, old.close_reason), ("Closed", self.unit, "Unit changed"))
		self.assertEqual(getdate(old.closed_on), getdate(today()))
		self.assertFalse(old.proposed_next_cycle)
		copies = self.copies(self.cycle)
		self.assertEqual(sorted(c.unit for c in copies), sorted(res["units"]))
		by_unit = {c.unit: c for c in copies}
		a, b = res["units"]
		self.assertEqual((by_unit[a].area_ha, by_unit[a].plant_count), (4, 400))
		self.assertEqual((by_unit[b].area_ha, by_unit[b].plant_count), (2, 200))
		for c in copies:
			self.assertEqual((c.status, getdate(c.start_date), c.protocol, c.item), ("Active", getdate(self.start), self.protocol, self.item))
			self.assertEqual(c.current_stage, stage)
		self.assertEqual(sorted(res["cycles_opened"]), sorted(c.name for c in copies))

	def test_split_proportional_sizes_copies_by_share(self):
		frappe.db.set_value(CYCLE, self.cycle, {"area_ha": 3, "plant_count": 300})
		frappe.db.commit()
		res = self.split(cycles="proportional")
		by_unit = {c.unit: c for c in self.copies(self.cycle)}
		a, b = res["units"]
		self.assertAlmostEqual(by_unit[a].area_ha, 2)
		self.assertAlmostEqual(by_unit[b].area_ha, 1)
		self.assertEqual((by_unit[a].plant_count, by_unit[b].plant_count), (200, 100))

	def test_split_move_takes_cycle_and_open_tasks(self):
		plan = plans.get_or_create_plan(self.crop.name, self.farm.name, *iso_of(today())).name
		doc = frappe.get_doc("Production Work Plan", plan)
		row = doc.append("tasks", {"unit": self.unit, "cycle": self.cycle, "operation": self.op.name, "due_date": today(),
			"status": "Open", "planned_qty": 1})
		doc.save()
		frappe.db.commit()
		target = f"USM T{_hash()}"
		res = self.split(results=[{"unit_name": target, "area_ha": 4, "plant_count": 400},
			{"unit_name": f"USM T{_hash()}", "area_ha": 2, "plant_count": 200}], cycles="move", move_to=target)
		self.assertNotIn("error", res, res)
		c = frappe.get_doc(CYCLE, self.cycle)
		self.assertEqual((c.unit, c.status), (target, "Active"))
		self.assertEqual((c.area_ha, c.plant_count), (4, 400))
		self.assertFalse(self.copies(self.cycle))
		self.assertEqual(res["cycles_moved"], [self.cycle])
		self.assertEqual(frappe.db.get_value(TASK, row.name, ["unit", "status"]), (target, "Open"))

	def test_split_move_needs_a_target(self):
		res = self.split(cycles="move")
		self.assertIn("move to", res["error"])
		self.assertEqual(self.unit_val(self.unit, "status"), "Active")

	def test_split_refuses_areas_that_do_not_add_up(self):
		names = [f"USM X{_hash()}", f"USM X{_hash()}"]
		res = self.split(results=[{"unit_name": names[0], "area_ha": 4, "plant_count": 400},
			{"unit_name": names[1], "area_ha": 1.5, "plant_count": 200}])
		self.assertIn("add up", res["error"])
		self.assertFalse(frappe.db.exists(UNIT, names[0]))
		self.assertFalse(frappe.db.exists(CCR, {"unit": self.unit}))
		self.assertEqual(self.unit_val(self.unit, "status"), "Active")
		self.assertEqual(frappe.db.get_value(CYCLE, self.cycle, "status"), "Active")

	def test_split_refuses_plants_that_do_not_add_up(self):
		res = self.split(results=[{"unit_name": f"USM X{_hash()}", "area_ha": 4, "plant_count": 400},
			{"unit_name": f"USM X{_hash()}", "area_ha": 2, "plant_count": 150}])
		self.assertIn("plants add up", res["error"])

	def test_split_allows_rounding_within_tolerance(self):
		# 0.5% of 6 ha is 0.03 ha; of 600 plants, 3
		res = self.split(results=[{"unit_name": f"USM R{_hash()}", "area_ha": 4.01, "plant_count": 401},
			{"unit_name": f"USM R{_hash()}", "area_ha": 2.01, "plant_count": 201}])
		self.assertNotIn("error", res, res)

	def test_split_needs_two_new_units_with_free_names(self):
		res = self.split(results=[{"unit_name": f"USM O{_hash()}", "area_ha": 6, "plant_count": 600}])
		self.assertIn("at least two", res["error"])
		other = self._unit()
		frappe.db.commit()
		res = self.split(results=[{"unit_name": other, "area_ha": 4, "plant_count": 400},
			{"unit_name": f"USM O{_hash()}", "area_ha": 2, "plant_count": 200}])
		self.assertIn("already exists", res["error"])
		same = f"USM D{_hash()}"
		res = self.split(results=[{"unit_name": same, "area_ha": 4, "plant_count": 400},
			{"unit_name": same, "area_ha": 2, "plant_count": 200}])
		self.assertIn("used twice", res["error"])

	def test_split_moves_child_units(self):
		group = self._unit(area=4, plants=0, is_group=1)
		beds = [self._unit(area=2, unit_type="Orchard Block", parent=group) for _ in range(2)]
		frappe.db.commit()
		a, b = f"USM GA{_hash()}", f"USM GB{_hash()}"
		res = self.split(unit=group, results=[{"unit_name": a, "area_ha": 2}, {"unit_name": b, "area_ha": 2}],
			children={beds[0]: a, beds[1]: b})
		self.assertNotIn("error", res, res)
		self.assertEqual(self.unit_val(beds[0], "parent_production_unit"), a)
		self.assertEqual(self.unit_val(beds[1], "parent_production_unit"), b)
		self.assertEqual(self.unit_val(a, "is_group"), 1)
		self.assertFalse(self.unit_val(a, "cost_center"))  # no cost centre made for the new parent

	def test_split_of_a_parent_needs_every_child_placed(self):
		group = self._unit(area=4, is_group=1)
		bed = self._unit(area=2, parent=group)
		frappe.db.commit()
		res = self.split(unit=group, results=[{"unit_name": f"USM P{_hash()}", "area_ha": 2},
			{"unit_name": f"USM P{_hash()}", "area_ha": 2}])
		self.assertIn(bed, res["error"])

	def test_history_stays_on_the_old_unit(self):
		self.split()
		self.assertEqual(frappe.db.get_value(CYCLE, self.cycle, "unit"), self.unit)
		self.assertTrue(frappe.db.exists(UNIT, self.unit))
		# a retired unit is hidden from lists but still opens
		self.assertIn(self.unit, frappe.get_all(UNIT, filters={"status": "Retired"}, pluck="name"))

	def test_retired_unit_cannot_be_split_again(self):
		self.split()
		res = self.split()
		self.assertIn("retired", res["error"])

	# -- merge ------------------------------------------------------------------------------------------

	def test_manager_merge_applies(self):
		other = self._unit(area=3, plants=300)
		c2 = self._cycle(other, area=3, plants=300)
		frappe.db.commit()
		res = self.merge([self.unit, other])
		self.assertNotIn("error", res, res)
		[m] = res["units"]
		u = frappe.get_doc(UNIT, m)
		self.assertEqual((u.area_ha, u.plant_count, u.status), (9, 900, "Active"))
		self.assertFalse(u.cost_center)  # accounts assign it later
		self.assertIn(self.unit, u.derived_from)
		self.assertIn(other, u.derived_from)
		for src in (self.unit, other):
			self.assertEqual(self.unit_val(src, "status"), "Retired")
			self.assertEqual(self.unit_val(src, "retired_by_change"), res["request"])
		# each cycle goes across with its own area and plants
		for old, area, plants in ((self.cycle, 6, 600), (c2, 3, 300)):
			self.assertEqual(frappe.db.get_value(CYCLE, old, "status"), "Closed")
			[copy] = self.copies(old)
			self.assertEqual((copy.unit, copy.area_ha, copy.plant_count, copy.status), (m, area, plants, "Active"))
		self.assertEqual(frappe.get_doc(CCR, res["request"]).action, "Merge units")

	def test_merge_move_moves_cycles(self):
		other = self._unit(area=3, plants=300)
		c2 = self._cycle(other, area=3, plants=300)
		frappe.db.commit()
		res = self.merge([self.unit, other], cycles="move")
		[m] = res["units"]
		self.assertEqual(frappe.db.get_value(CYCLE, self.cycle, "unit"), m)
		self.assertEqual(frappe.db.get_value(CYCLE, c2, "unit"), m)
		self.assertFalse(self.copies(self.cycle))

	def test_merge_refuses_units_of_other_farms_or_types(self):
		elsewhere = self._unit(farm=self.farm2.name)
		frappe.db.commit()
		self.assertIn("farm", self.merge([self.unit, elsewhere])["error"])
		zone = self._unit(unit_type=self.zone_type)
		frappe.db.commit()
		self.assertIn("unit type", self.merge([self.unit, zone])["error"])

	def test_merge_needs_two_units(self):
		self.assertIn("at least two", self.merge([self.unit])["error"])

	# -- who --------------------------------------------------------------------------------------------

	def test_supervisor_requests_and_manager_approves(self):
		res = self.split(user=self.sup)
		self.assertEqual(res.get("pending"), True, res)
		frappe.db.commit()  # a refused API call rolls back (api.envelope.run): keep the request
		r = frappe.get_doc(CCR, res["request"])
		self.assertEqual((r.status, r.requested_by, r.action), ("Pending", self.sup, "Split unit"))
		# nothing has changed yet
		self.assertEqual(self.unit_val(self.unit, "status"), "Active")
		self.assertEqual(frappe.db.get_value(CYCLE, self.cycle, "status"), "Active")
		self.assertFalse(any(frappe.db.exists(UNIT, x.unit_name) for x in r.units if x.role == "Result"))
		# a supervisor cannot approve
		self.assertIn("manager", self.as_user(self.sup, api.approve_cycle_change, r.name)["error"].lower())
		out = self.as_user(self.mgr, api.approve_cycle_change, r.name)
		self.assertNotIn("error", out, out)
		self.assertEqual(frappe.db.get_value(CCR, r.name, "status"), "Approved")
		self.assertEqual(self.unit_val(self.unit, "status"), "Retired")
		self.assertEqual(len(out["units"]), 2)

	def test_viewer_cannot_ask(self):
		res = self.split(user=self.viewer)
		self.assertIn("error", res)
		self.assertFalse(frappe.db.exists(CCR, {"unit": self.unit}))

	def test_one_open_change_per_unit(self):
		self.split(user=self.sup)
		self.assertIn("already waiting", self.split(user=self.sup2)["error"])

	def test_send_back_resubmit_then_approve(self):
		res = self.split(user=self.sup)
		name = res["request"]
		self.assertNotIn("error", self.as_user(self.mgr, api.send_back_cycle_change, name, "Use the new survey"))
		self.assertEqual(frappe.db.get_value(CCR, name, "status"), "Sent Back")
		frappe.db.commit()  # the refused resubmits below roll back (api.envelope.run)
		new = [{"unit_name": f"USM N{_hash()}", "area_ha": 3, "plant_count": 300},
			{"unit_name": f"USM N{_hash()}", "area_ha": 3, "plant_count": 300}]
		# only the requester resubmits, and the areas are checked again
		self.assertIn("error", self.as_user(self.sup2, api.resubmit_cycle_change, name, {"results": new}))
		bad = [dict(new[0]), dict(new[1], area_ha=1)]
		self.assertIn("add up", self.as_user(self.sup, api.resubmit_cycle_change, name, {"results": bad})["error"])
		out = self.as_user(self.sup, api.resubmit_cycle_change, name, {"results": new}, "Surveyed again")
		self.assertEqual(out.get("pending"), True, out)
		r = frappe.get_doc(CCR, name)
		self.assertEqual((r.status, r.reason), ("Pending", "Surveyed again"))
		out = self.as_user(self.mgr, api.approve_cycle_change, name)
		self.assertEqual(sorted(out["units"]), sorted(x["unit_name"] for x in new))

	def test_reject_leaves_units_alone(self):
		res = self.split(user=self.sup)
		self.as_user(self.mgr, api.reject_cycle_change, res["request"], "Not this season")
		self.assertEqual(frappe.db.get_value(CCR, res["request"], "status"), "Rejected")
		self.assertEqual(self.unit_val(self.unit, "status"), "Active")

	def test_approval_checks_again(self):
		res = self.split(user=self.sup)
		frappe.db.set_value(UNIT, self.unit, "area_ha", 8)
		frappe.db.commit()
		out = self.as_user(self.mgr, api.approve_cycle_change, res["request"])
		self.assertIn("add up", out["error"])
		self.assertEqual(frappe.db.get_value(CCR, res["request"], "status"), "Pending")

	def test_listed_under_the_section(self):
		res = self.split(user=self.sup)
		rows = self.as_user(self.mgr, api.list_cycle_changes, None, self.crop.name)["rows"]
		row = next(r for r in rows if r["name"] == res["request"])
		self.assertEqual((row["action"], row["unit"], row["crop"]), ("Split unit", self.unit, self.crop.name))
		self.assertEqual([u["role"] for u in row["units"]], ["Source", "Result", "Result"])
		mine = self.as_user(self.sup, api.list_cycle_changes)["rows"]
		self.assertIn(res["request"], [r["name"] for r in mine])

	def test_info_for_the_dialogs(self):
		other = self._unit(area=3)
		self._unit(farm=self.farm2.name)
		frappe.db.commit()
		out = self.as_user(self.sup, api.unit_change_info, self.unit)
		self.assertEqual((out["area_ha"], out["plant_count"]), (6, 600))
		self.assertEqual([c["name"] for c in out["cycles"]], [self.cycle])
		self.assertEqual([c["name"] for c in out["candidates"]], [other])
		self.assertEqual(out["tolerance_pct"], uc.TOLERANCE_PCT)

	def test_requests_on_old_cycles_are_rejected(self):
		edit = self.as_user(self.sup, api.update_cycle, self.cycle, {"area_ha": 5, "reason": "Re-measured"})
		self.assertTrue(edit.get("pending"), edit)
		self.split()
		self.assertEqual(frappe.db.get_value(CCR, edit["request"], "status"), "Rejected")

	def test_supervisor_cannot_write_requests_directly(self):
		frappe.set_user(self.sup)
		try:
			doc = frappe.get_doc({"doctype": CCR, "action": "Split unit", "unit": self.unit, "reason": "x", "status": "Approved"})
			with self.assertRaises(frappe.PermissionError):
				doc.insert()
		finally:
			frappe.set_user("Administrator")
