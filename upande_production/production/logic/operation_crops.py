"""Which crops an operation is for. A Field Operation belongs to a crop group; its `field_crops` table narrows it to
some of the group's crops ("Napier trimming" for Napier only). An empty table means every crop in the group, so
operations made before the table existed keep working unchanged."""

import frappe
from frappe import _

OP = "Field Operation"
CHILD = "Production Section Crop"
LIVE = ("Active", "Harvesting")


def crops_by_operation(operations=None) -> dict[str, list[str]]:
	"""{operation: [field crop, ...]} for the operations that are narrowed; the others are absent."""
	filters = {"parenttype": OP, "parentfield": "field_crops"}
	if operations is not None:
		if not operations:
			return {}
		filters["parent"] = ("in", list(operations))
	out: dict[str, list[str]] = {}
	for r in frappe.get_all(CHILD, filters=filters, fields=["parent", "field_crop"], order_by="idx asc"):
		out.setdefault(r.parent, []).append(r.field_crop)
	return out


def unit_crops(unit, cycle=None) -> set[str]:
	"""The crops a task on this unit is for: the named cycle's crop, else every crop running on the unit."""
	if cycle:
		crop = frappe.db.get_value("Production Crop Cycle", cycle, "field_crop")
		return {crop} if crop else set()
	return set(frappe.get_all("Production Crop Cycle", filters={"unit": unit, "status": ("in", LIVE),
		"field_crop": ("is", "set")}, pluck="field_crop", distinct=True))


def refuse_if_wrong_crop(operation, unit, cycle=None) -> None:
	"""Refuse an operation narrowed to other crops than the unit grows. A unit with no known crop is let through."""
	if not (operation and unit):
		return
	allowed = crops_by_operation([operation]).get(operation)
	if not allowed:
		return
	growing = unit_crops(unit, cycle)
	if growing and not growing & set(allowed):
		label = frappe.db.get_value(OP, operation, "operation_name") or operation
		frappe.throw(_("{0} is only for {1}; {2} grows {3}.").format(
			label, ", ".join(allowed), unit, ", ".join(sorted(growing))), frappe.ValidationError)
