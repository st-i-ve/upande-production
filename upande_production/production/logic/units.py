import frappe


def _as_doc(unit):
	return frappe.get_doc("Production Unit", unit) if isinstance(unit, str) else unit


def unit_cost_center(unit) -> str | None:
	"""The cost centre linked to the unit, when it is set and still exists; else None.

	Production never creates a cost centre: it is an accounting dimension that accounts assign to a unit later. A
	unit without one stays without one (pages show "No cost centre")."""
	unit = _as_doc(unit) if unit else None
	if unit and unit.get("cost_center") and frappe.db.exists("Cost Center", unit.cost_center):
		return unit.cost_center
	return None


def subtree(unit_name: str) -> list[str]:
	lft, rgt = frappe.db.get_value("Production Unit", unit_name, ["lft", "rgt"]) or (None, None)
	if lft is None:
		return [unit_name]
	return frappe.get_all(
		"Production Unit", filters={"lft": (">=", lft), "rgt": ("<=", rgt)}, pluck="name", order_by="lft"
	)


# -- retired units -------------------------------------------------------------
# A retired unit (a demo block, a decommissioned greenhouse) stays in the database with its history
# but never shows on a page, map, API or KPI. Every reader goes through these.

def retired_units() -> set[str]:
	"""Names of the units whose status is Retired."""
	return set(frappe.get_all("Production Unit", filters={"status": "Retired"}, pluck="name", limit_page_length=0))


def not_retired(names):
	"""`names` (units) without the retired ones, order kept."""
	gone = retired_units()
	return [n for n in names if n not in gone]


def retired_sql() -> tuple:
	"""A tuple for `unit not in %(retired)s` (never empty, which SQL would reject)."""
	return tuple(retired_units()) or ("",)


def unit_filter(filters: dict | None = None, field: str = "unit") -> dict:
	"""`filters` plus `field not in <retired units>` for a frappe.get_all on a unit-bearing doctype."""
	out = dict(filters or {})
	gone = retired_units()
	if gone:
		out[field] = ("not in", list(gone))
	return out


def close_open_work(unit: str) -> dict:
	"""A unit has been retired: its open cycles close (no next-cycle proposal) and its open plan tasks are
	skipped with a note. Straight DB writes, so no cycle hook proposes a successor. Idempotent."""
	cycles = frappe.get_all("Production Crop Cycle", filters={"unit": unit, "status": ("in", ("Planned", "Active", "Harvesting"))},
		pluck="name")
	for c in cycles:
		frappe.db.set_value("Production Crop Cycle", c, {"status": "Closed", "current_stage": None, "protocol_flags": "",
			"flag_count": 0}, update_modified=False)
	tasks = frappe.get_all("Work Plan Task", filters={"unit": unit, "status": ("in", ("Open", "In Progress")),
		"past_planned": 0},  # a past week's read-only records stay as they are
		fields=["name", "note"])
	for t in tasks:
		note = f"{t.note}\n" if t.note else ""
		frappe.db.set_value("Work Plan Task", t.name, {"status": "Skipped", "note": f"{note}unit retired"},
			update_modified=False)
	return {"cycles": len(cycles), "tasks": len(tasks)}


def retire(unit: str) -> None:
	"""Mark a unit Retired and close its open work."""
	frappe.db.set_value("Production Unit", unit, "status", "Retired", update_modified=False)
	close_open_work(unit)
