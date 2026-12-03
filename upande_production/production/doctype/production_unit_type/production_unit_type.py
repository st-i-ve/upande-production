import frappe
from frappe.model.document import Document


class ProductionUnitType(Document):
	"""A kind of unit (Pivot, Greenhouse, Bed ...): the pick-list for a unit's type and a section's labels.

	`is_primary` marks the unit the dashboards count and name (production/logic/unit_words.py). A Production
	Unit shows it read-only (is_primary_unit, fetched from its type); a change here is copied onto the units.
	"""

	def on_update(self):
		if self.has_value_changed("is_primary") and frappe.db.has_column("Production Unit", "is_primary_unit"):
			frappe.db.set_value("Production Unit", {"unit_type": self.name}, "is_primary_unit",
				1 if self.is_primary else 0, update_modified=False)


# The starting list. Made by production/setup/unit_types.py on install and migrate (missing ones only), so a
# site's own descriptions and primary flags are never overwritten.
STANDARD = [
	("Farm", "A whole farm; holds pivots or blocks."),
	("Pivot", "A centre-pivot irrigation circle; holds pivot blocks."),
	("Pivot Block", "A block cut out of a pivot circle."),
	("Block", "A planted block of one crop."),
	("Orchard Block", "A block of trees in an orchard."),
	("Bed", "A planted bed inside a block."),
	("Row", "A single row inside a block."),
	("Greenhouse", "A greenhouse that holds beds."),
	("Other", "Anything that does not fit the other types."),
	("Field", "An open field planted to one crop."),
]
