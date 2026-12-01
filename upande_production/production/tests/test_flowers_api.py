import frappe
from frappe.tests import IntegrationTestCase

from upande_production.api import flowers


class TestFlowerData(IntegrationTestCase):
	"""flower_data reads greenhouse- and block-based cycles, and works with or without the custom fields."""

	def test_shape_without_data_or_custom_fields(self):
		out = flowers.flower_data("No Such Crop")
		self.assertIn(out["mode"], ("block", "greenhouse"))
		for k in ("units", "cycles", "farms", "totals"):
			self.assertIn(k, out)
		self.assertEqual(out["totals"]["cycles"], len(out["cycles"]))

	def test_unknown_fields_are_never_selected(self):
		got = flowers._fields("Item", ["name", "custom_definitely_not_a_field", "item_name"])
		self.assertEqual(got, ["name", "item_name"])
		self.assertEqual(flowers._fields("No Such DocType", ["name"]), [])

	def test_farm_and_label_helpers(self):
		self.assertEqual(flowers._farm_from_name("CC-Bondet - Block 10A1-2025W39"), "Bondet")
		self.assertEqual(flowers._label("Kariki Thika - Block 9B", "Kariki Thika"), "Block 9B")

	def test_item_names(self):
		item = frappe.db.get_value("Item", {}, ["name", "item_name"], as_dict=True)
		if item:
			self.assertEqual(flowers.item_names([item.name])[item.name], item.item_name)
		self.assertEqual(flowers.item_names([]), {})


def _unit(name, farm, beds=2, plants=100, cycles=1):
	return {"name": name, "label": name.split(" - ")[-1], "farm": farm, "beds": beds, "plants": plants,
		"area_planted": 10.0, "gross_area": 20.0, "varieties": 1, "cycles": cycles}


def _cycle(name, unit, farm, status="Active", plants=100):
	return {"name": name, "unit": unit, "unit_kind": "block", "farm": farm, "variety": "V1", "variety_name": "V1",
		"product": "P", "status": status, "planting_date": None, "plants": plants, "area": 10.0, "beds": 2}


class TestFlowerFilters(IntegrationTestCase):
	"""The optional farm / block arguments of flower_data and the farms_and_blocks endpoint, on a fixed payload."""

	def setUp(self):
		units = [_unit("A - Block 1", "A"), _unit("A - Block 2", "A", plants=50), _unit("B - Block 9", "B", plants=30),
			_unit("B - Block 0", "B", beds=0, plants=0, cycles=0)]
		cycles = [_cycle("CC1", "A - Block 1", "A"), _cycle("CC2", "A - Block 2", "A", status="Ended", plants=50),
			_cycle("CC3", "B - Block 9", "B", plants=30)]
		self.payload = flowers._summary("block", units, cycles)
		self._orig = flowers._flower_data
		flowers._flower_data = lambda crop: self.payload

	def tearDown(self):
		flowers._flower_data = self._orig

	def test_no_filter_is_everything(self):
		out = flowers.flower_data("Any")
		self.assertEqual(out["totals"]["units"], 4)
		self.assertEqual(out["totals"]["cycles"], 3)

	def test_farm_narrows_units_cycles_and_totals(self):
		out = flowers.flower_data("Any", farm="A")
		self.assertEqual({u["name"] for u in out["units"]}, {"A - Block 1", "A - Block 2"})
		self.assertEqual(len(out["cycles"]), 2)
		self.assertEqual(out["totals"]["plants"], 150)
		self.assertEqual(out["totals"]["active"], 1)
		self.assertEqual([f["farm"] for f in out["farms"]], ["A"])

	def test_block_narrows_to_one(self):
		out = flowers.flower_data("Any", block="B - Block 9")
		self.assertEqual([u["name"] for u in out["units"]], ["B - Block 9"])
		self.assertEqual([c["name"] for c in out["cycles"]], ["CC3"])
		self.assertEqual(out["totals"]["plants"], 30)

	def test_farm_and_block_together_can_be_empty(self):
		out = flowers.flower_data("Any", farm="A", block="B - Block 9")
		self.assertEqual(out["totals"]["units"], 0)
		self.assertEqual(out["totals"]["cycles"], 0)

	def test_farms_and_blocks_lists_only_blocks_with_beds_or_cycles(self):
		out = flowers.farms_and_blocks("Any")
		self.assertEqual(out["mode"], "block")
		self.assertEqual([f["farm"] for f in out["farms"]], ["A", "B"])
		b = next(f for f in out["farms"] if f["farm"] == "B")
		self.assertEqual([x["name"] for x in b["blocks"]], ["B - Block 9"])

	def test_real_endpoint_accepts_the_args(self):
		flowers._flower_data = self._orig
		out = flowers.flower_data("No Such Crop", farm="Nowhere", block="Nothing")
		self.assertEqual(out["totals"]["cycles"], 0)
		self.assertIn("farms", flowers.farms_and_blocks("No Such Crop"))
