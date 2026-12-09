"""Beds on a Production Crop Cycle: which beds of its unit a cycle stands on.

Generic: any crop whose unit is laid out in beds. A unit has beds when its Warehouse holds Bed records
(`Bed.greenhouse = Production Unit.warehouse`); a bed is found by its number (`Bed.bed`) inside that warehouse. Bed
names never change (Zone, Triad and Crop Cycle Bed refer to them), so nothing here renames or rewrites a Bed.

A cycle gives its beds as rows (`beds`, the shared Crop Cycle Bed child table) or as a range (`bed_range`, e.g.
"1-12, 15", a decimal end "1-22.5" being a part bed); validate fills the other one in and counts them (`bed_count`).
Two open cycles on one unit may not stand on the same bed (several cycles per block are fine, per bed they are not).

A cycle copied from the old flower Crop Cycle (`flags.in_cycle_import`) keeps its rows as they are: in phase 1 the
beds do not point at the unit's warehouse yet (phase 2 links them), so neither the ownership nor the conflict check
runs for it.
"""

import frappe
from frappe import _

CYCLE = "Production Crop Cycle"
OPEN = ("Planned", "Active", "Harvesting")
MAX_SPAN = 1000


# -- pure ----------------------------------------------------------------------------------------------


def parse_range(spec: str | None) -> tuple[list[int], dict[int, float]]:
	"""'1-20, 31-40, 45' -> ([1..20, 31..40, 45], {}); '1-22.5' -> ([1..22], {22: 0.5}). Raises ValueError on a chunk
	it cannot read or a span over MAX_SPAN beds. En and em dashes and ';' are read as '-' and ','."""
	if not spec:
		return [], {}
	numbers: set[int] = set()
	partial: dict[int, float] = {}
	text = str(spec).replace("–", "-").replace("—", "-").replace(";", ",")
	for chunk in text.split(","):
		chunk = chunk.strip()
		if not chunk:
			continue
		if "-" in chunk:
			lo_s, _sep, hi_s = chunk.partition("-")
			lo, hi_val = int(lo_s.strip()), float(hi_s.strip())
			hi = int(hi_val)
			if lo > hi:
				lo, hi = hi, lo
			if hi - lo > MAX_SPAN:
				raise ValueError(f"bed range {chunk} is too wide")
			numbers.update(range(lo, hi + 1))
			frac = round(hi_val - int(hi_val), 4)
		else:
			val = float(chunk)
			hi = int(val)
			numbers.add(hi)
			frac = round(val - hi, 4)
		if frac:
			partial[hi] = frac
	return sorted(numbers), partial


def compact(numbers) -> str:
	"""[1, 2, 3, 7] -> '1-3, 7'. Empty -> ''."""
	nums = sorted({int(n) for n in numbers or []})
	if not nums:
		return ""
	out, start, prev = [], nums[0], nums[0]
	for n in nums[1:] + [None]:
		if n is not None and n == prev + 1:
			prev = n
			continue
		out.append(str(start) if start == prev else f"{start}-{prev}")
		if n is not None:
			start = prev = n
	return ", ".join(out)


def overlaps(wanted, others: dict) -> dict:
	"""{other cycle: sorted bed numbers it shares with `wanted`} for each of `others` ({cycle: bed numbers}) that
	shares any."""
	want = {int(n) for n in wanted or []}
	out = {}
	for name, beds in (others or {}).items():
		shared = sorted(want & {int(n) for n in beds or []})
		if shared:
			out[name] = shared
	return out


# -- database ------------------------------------------------------------------------------------------


def unit_warehouse(unit) -> str | None:
	return frappe.db.get_value("Production Unit", unit, "warehouse") if unit else None


def unit_beds(unit) -> dict:
	"""{bed number: bed row (name, bed, bed_length, bed_width, bed_area, greenhouse)} of the unit's warehouse."""
	wh = unit_warehouse(unit)
	if not wh or not frappe.db.table_exists("Bed"):
		return {}
	fields = ["name", "bed", "greenhouse"] + [f for f in ("bed_length", "bed_width", "bed_area") if frappe.db.has_column("Bed", f)]
	out = {}
	for b in frappe.get_all("Bed", filters={"greenhouse": wh}, fields=fields, limit_page_length=0):
		try:
			out[int(b.bed)] = b
		except (TypeError, ValueError):
			continue
	return out


def has_beds(unit) -> bool:
	wh = unit_warehouse(unit)
	return bool(wh) and frappe.db.table_exists("Bed") and bool(frappe.db.exists("Bed", {"greenhouse": wh}))


def _row_numbers(rows) -> dict:
	"""{bed name: bed number} for the bed rows."""
	names = [r.get("bed") for r in rows or [] if r.get("bed")]
	if not names:
		return {}
	out = {}
	for b in frappe.get_all("Bed", filters={"name": ("in", names)}, fields=["name", "bed", "greenhouse"], limit_page_length=0):
		try:
			out[b.name] = int(b.bed)
		except (TypeError, ValueError):
			continue
	return out


def occupied(unit, exclude=None) -> dict:
	"""{open cycle: set of bed numbers it stands on} for the other open cycles of the unit: their bed rows that are not
	Uprooted, else their range."""
	out = {}
	for c in frappe.get_all(CYCLE, filters={"unit": unit, "status": ("in", OPEN), "name": ("!=", exclude or "")},
			fields=["name", "bed_range"], limit_page_length=0):
		rows = frappe.get_all("Crop Cycle Bed", filters={"parent": c.name, "parenttype": CYCLE, "status": ("!=", "Uprooted")},
			fields=["bed"], limit_page_length=0)
		if rows:
			out[c.name] = set(_row_numbers(rows).values())
			continue
		try:
			out[c.name] = set(parse_range(c.bed_range)[0])
		except ValueError:
			out[c.name] = set()
	return out


def _parse_or_throw(spec):
	try:
		return parse_range(spec)
	except ValueError as e:
		frappe.throw(_("Cannot read the bed range {0}: {1}").format(spec, e), frappe.ValidationError)


def validate(doc) -> None:
	"""Production Crop Cycle.validate: fill rows from the range (or the range from the rows), count the beds, check the
	beds are the unit's and free."""
	rows = doc.get("beds") or []
	importing = bool(doc.flags.get("in_cycle_import"))
	if not rows and not doc.get("bed_range"):
		doc.bed_count = 0
		return
	if importing:
		if rows:
			doc.bed_count = len(rows)
		else:
			doc.bed_count = len(_parse_or_throw(doc.bed_range)[0])
		return
	if not rows:
		numbers, partial = _parse_or_throw(doc.bed_range)
		beds = unit_beds(doc.unit)
		if beds:
			missing = [n for n in numbers if n not in beds]
			if missing:
				frappe.throw(_("{0} has no bed {1}.").format(doc.unit, compact(missing)), frappe.ValidationError)
			for n in numbers:
				b = beds[n]
				doc.append("beds", {"bed": b.name, "bed_length": b.get("bed_length"), "bed_width": b.get("bed_width"),
					"bed_area": b.get("bed_area"), "fraction_planted": partial.get(n, 1), "status": "Standing"})
		doc.bed_count = len(numbers)
		wanted = set(numbers)
	else:
		wh = unit_warehouse(doc.unit)
		names = [r.bed for r in rows if r.bed]
		info = {b.name: b for b in frappe.get_all("Bed", filters={"name": ("in", names or [""])},
			fields=["name", "bed", "greenhouse"], limit_page_length=0)}
		foreign = [n for n in names if info.get(n) and info[n].greenhouse != wh]
		if foreign:
			frappe.throw(_("Bed {0} is not in {1}.").format(", ".join(foreign[:5]), doc.unit), frappe.ValidationError)
		nums = [int(info[n].bed) for n in names if info.get(n) and info[n].bed is not None]
		if not doc.get("bed_range"):
			doc.bed_range = compact(nums)
		doc.bed_count = len(rows)
		wanted = {int(info[r.bed].bed) for r in rows if r.bed and info.get(r.bed) and r.status != "Uprooted"
			and info[r.bed].bed is not None}
	if doc.get("status") in OPEN and doc.unit:
		clash = overlaps(wanted, occupied(doc.unit, exclude=None if doc.is_new() else doc.name))
		if clash:
			name, beds = next(iter(clash.items()))
			frappe.throw(_("Beds {0} of {1} are taken by cycle {2}.").format(compact(beds), doc.unit, name),
				frappe.ValidationError)
