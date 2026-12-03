"""Sampling types and methods: what a farm samples, how each value is obtained, and which crop uses which.

* A **Sampling Type** (user master: "Dry matter", "Fruit sampling", "Bed sampling" ...) says what is sampled
  (bed, plant, fruit or unit), what it measures and which document records it (`records_in`: Dry Matter Test,
  Yield Sample, or the generic Sampling Record).
* A **Sampling Method** belongs to one type and says how a value is obtained (`calculation`):
    - "Wet and dry weights": the wet (fresh) and dry weights are entered, the % is computed
      ((dry - tare) / (wet - tare) x 100), e.g. oven or microwave drying;
    - "Direct value": the value is entered as read (a machine / instrument gives it), optional instrument;
    - "Count": a whole number counted;
    - "Measurement": a measured value in the method's unit.
  It also carries the result unit, the sample size and how often (every N days).
* A crop (Production Field Crop) lists the types it samples and the default method of each in its "Sampling"
  table; a sub-crop's own rows replace the crop's row of the same type.

Nothing here knows a crop, type or method by name: records follow `records_in` and `calculation`. The pure
functions at the top are tested without a site.
"""

import frappe
from frappe.utils import cint, flt

TYPE = "Sampling Type"
METHOD = "Sampling Method"
CROP_ROW = "Production Crop Sampling"
FIELD_CROP = "Production Field Crop"
SUB_CROP = "Production Sub Crop"
TABLE_FIELD = "sampling"

WEIGHTS = "Wet and dry weights"
DIRECT = "Direct value"
COUNT = "Count"
MEASUREMENT = "Measurement"
CALCULATIONS = (DIRECT, WEIGHTS, COUNT, MEASUREMENT)

SAMPLED_ITEMS = ("Bed", "Plant", "Fruit", "Unit")
DRY_MATTER_TEST = "Dry Matter Test"
YIELD_SAMPLE = "Yield Sample"
SAMPLING_RECORD = "Sampling Record"
RECORDS_IN = (DRY_MATTER_TEST, YIELD_SAMPLE, SAMPLING_RECORD)

# today's crop dry_matter_method (how the fruit is followed) -> the calculation its default method uses:
# a sample test is entered as a % (direct), a tagged fruit is weighed wet and dry (its readings keep taking both)
DM_METHOD_CALCULATION = {"Samples": DIRECT, "Tagged fruit": WEIGHTS}


class SamplingError(ValueError):
	"""A value that cannot be computed or accepted; controllers turn it into a frappe.ValidationError."""


# -- pure: values ----------------------------------------------------------------------------------


def _num(v):
	if v in (None, ""):
		return None
	try:
		return float(v)
	except (TypeError, ValueError):
		raise SamplingError(f"{v!r} is not a number.") from None


def weights_pct(wet, dry, tare=None) -> float:
	"""Dry matter % from the wet and dry weights (same unit), less an optional dish / tare weight. 2 dp."""
	wet, dry, tare = _num(wet), _num(dry), _num(tare) or 0.0
	if not wet or not dry:
		raise SamplingError("Enter both the wet and the dry weight.")
	if tare < 0:
		raise SamplingError("The dish (tare) weight cannot be negative.")
	net_wet, net_dry = wet - tare, dry - tare
	if net_wet <= 0:
		raise SamplingError("The wet weight must be more than the dish weight.")
	if net_dry <= 0:
		raise SamplingError("The dry weight must be more than the dish weight.")
	if net_dry > net_wet:
		raise SamplingError("The dry weight cannot be more than the wet weight.")
	return round(net_dry / net_wet * 100, 2)


def sample_value(calculation, row, percent=False):
	"""The value of one sample under a calculation. `row` is a dict-like with value / wet_g / dry_g / tare_g
	(callers map their own field names). `percent` bounds a direct value to (0, 100]. Raises SamplingError."""
	row = row or {}
	if calculation == WEIGHTS:
		return weights_pct(row.get("wet_g"), row.get("dry_g"), row.get("tare_g"))
	v = _num(row.get("value"))
	if v is None:
		raise SamplingError("Enter the value of each sample.")
	if calculation == COUNT:
		if v < 0 or v != int(v):
			raise SamplingError("A count is a whole number, zero or more.")
		return int(v)
	if v < 0:
		raise SamplingError("A value cannot be negative.")
	if percent and not (0 < v <= 100):
		raise SamplingError("A percentage must be between 0 and 100.")
	return round(v, 4)


def average(values) -> float | None:
	vals = [float(v) for v in values if v is not None]
	return round(sum(vals) / len(vals), 2) if vals else None


# -- pure: resolution ------------------------------------------------------------------------------


def _method_ok(methods, name, type_name) -> bool:
	m = methods.get(name) if name else None
	return bool(m and cint(m.get("enabled", 1)) and m.get("sampling_type") == type_name)


def default_method_of(type_name, types, methods) -> str | None:
	"""The type's default method when it is enabled and belongs to it, else its first enabled method (in the order
	`methods` lists them), else None."""
	t = types.get(type_name) or {}
	if _method_ok(methods, t.get("default_method"), type_name):
		return t["default_method"]
	return next((n for n, m in methods.items() if m.get("sampling_type") == type_name and cint(m.get("enabled", 1))), None)


def resolve(crop_rows, sub_rows, types, methods) -> list[dict]:
	"""What a crop (or sub-crop) samples: one entry per enabled type, in the crop's row order (the sub-crop's rows for
	types the crop does not list follow). A sub-crop row replaces the crop's row of the same type. The method is the
	row's when it is enabled and belongs to the type, else the type's default. Sample size and frequency come from the
	row when set, else from the method.

	types: {name: {enabled, default_method, records_in, sampled_item, measures}}
	methods: {name: {method_name, sampling_type, enabled, calculation, result_uom, instrument, sample_size, frequency_days}}
	"""
	by_type = {}
	for source, rows in (("crop", crop_rows or []), ("sub_crop", sub_rows or [])):
		for r in rows:
			t = r.get("sampling_type")
			if not t:
				continue
			if source == "crop" and t in by_type:
				continue  # the first row of a type wins on the crop
			by_type[t] = (source, r)
	out = []
	for t, (source, r) in by_type.items():
		tinfo = types.get(t)
		if not tinfo or not cint(tinfo.get("enabled", 1)):
			continue
		method = r.get("default_method") if _method_ok(methods, r.get("default_method"), t) else default_method_of(t, types, methods)
		m = methods.get(method) or {}
		out.append({
			"sampling_type": t,
			"sampled_item": tinfo.get("sampled_item"),
			"measures": tinfo.get("measures"),
			"records_in": tinfo.get("records_in") or SAMPLING_RECORD,
			"method": method,
			"method_name": m.get("method_name"),
			"calculation": m.get("calculation"),
			"result_uom": m.get("result_uom"),
			"instrument": m.get("instrument"),
			"sample_size": cint(r.get("sample_size")) or cint(m.get("sample_size")) or None,
			"frequency_days": cint(r.get("frequency_days")) or cint(m.get("frequency_days")) or None,
			"source": source,
		})
	return out


def method_for(resolved, records_in) -> str | None:
	"""The default method of the first resolved type recorded in `records_in`."""
	return next((e["method"] for e in resolved or [] if e.get("records_in") == records_in and e.get("method")), None)


def choose_method(chosen, default, default_calculation, has_weights, direct_alternative) -> str | None:
	"""The method a record is saved with. The caller's choice wins. Otherwise the crop's default, except when that default
	computes from weights and the samples carry no weights (an older screen or phone sending percentages): then the
	type's direct method, so the values are kept as entered."""
	if chosen:
		return chosen
	if default_calculation == WEIGHTS and not has_weights and direct_alternative:
		return direct_alternative
	return default


def direct_method_of(type_name, methods) -> str | None:
	"""The first enabled method of the type that takes the value as entered."""
	return next((n for n, m in methods.items() if m.get("sampling_type") == type_name and cint(m.get("enabled", 1))
		and m.get("calculation") == DIRECT), None)


def types_recorded_in(types, records_in) -> list[str]:
	"""Enabled type names recorded in `records_in`, in the order `types` lists them."""
	return [n for n, t in types.items() if (t.get("records_in") or SAMPLING_RECORD) == records_in and cint(t.get("enabled", 1))]


def mapped_method(dm_method, type_name, types, methods) -> str | None:
	"""The method a crop's dry_matter_method maps to inside the dry matter type: the first enabled method of the type
	with the calculation DM_METHOD_CALCULATION gives it (blank counts as "Samples"), else the type's default."""
	want = DM_METHOD_CALCULATION.get(dm_method or "Samples", DIRECT)
	hit = next((n for n, m in methods.items() if m.get("sampling_type") == type_name and cint(m.get("enabled", 1))
		and m.get("calculation") == want), None)
	return hit or default_method_of(type_name, types, methods)


# -- reading ---------------------------------------------------------------------------------------


def installed() -> bool:
	return bool(frappe.db.table_exists(TYPE) and frappe.db.table_exists(METHOD))


def catalog() -> tuple[dict, dict]:
	"""({type: info}, {method: info}) for every type and method, types by name, methods by type then name."""
	if not installed():
		return {}, {}
	types = {t.name: t for t in frappe.get_all(TYPE, fields=["name", "sampling_type_name", "enabled", "sampled_item", "measures",
		"records_in", "default_method", "description"], order_by="sampling_type_name asc", limit_page_length=0)}
	methods = {m.name: m for m in frappe.get_all(METHOD, fields=["name", "method_name", "sampling_type", "enabled", "calculation",
		"result_uom", "instrument", "sample_size", "frequency_days", "description"], order_by="sampling_type asc, method_name asc",
		limit_page_length=0)}
	return types, methods


def rows_of(parenttype, parent) -> list[dict]:
	if not parent or not frappe.db.table_exists(CROP_ROW):
		return []
	return frappe.get_all(CROP_ROW, filters={"parenttype": parenttype, "parent": parent, "parentfield": TABLE_FIELD},
		fields=["sampling_type", "default_method", "sample_size", "frequency_days"], order_by="idx asc")


def sampling_of(field_crop, sub_crop=None, cat=None) -> list[dict]:
	"""The resolved sampling of a crop (with its sub-crop's rows when given)."""
	types, methods = cat or catalog()
	if not types:
		return []
	return resolve(rows_of(FIELD_CROP, field_crop), rows_of(SUB_CROP, sub_crop) if sub_crop else [], types, methods)


def default_method(records_in, field_crop=None, sub_crop=None, variety=None) -> str | None:
	"""The method a new record in `records_in` uses when nobody chose one: the crop's (from the variety when only it is
	known), else the default of the first enabled type recorded there."""
	types, methods = catalog()
	if not types:
		return None
	if variety and not field_crop:
		v = frappe.db.get_value("Production Variety", variety, ["field_crop", "sub_crop"], as_dict=True) or {}
		field_crop, sub_crop = v.get("field_crop"), sub_crop or v.get("sub_crop")
	if field_crop:
		hit = method_for(resolve(rows_of(FIELD_CROP, field_crop), rows_of(SUB_CROP, sub_crop) if sub_crop else [], types, methods),
			records_in)
		if hit:
			return hit
	for t in types_recorded_in(types, records_in):
		m = default_method_of(t, types, methods)
		if m:
			return m
	return None


def method_info(name) -> dict | None:
	if not name or not installed():
		return None
	return frappe.db.get_value(METHOD, name, ["name", "method_name", "sampling_type", "calculation", "result_uom", "instrument",
		"sample_size", "enabled"], as_dict=True)


def methods_recorded_in(records_in) -> list[dict]:
	"""Enabled methods of the enabled types recorded in `records_in`: [{name, method_name, sampling_type, calculation,
	result_uom, instrument}]."""
	types, methods = catalog()
	wanted = set(types_recorded_in(types, records_in))
	return [{k: m.get(k) for k in ("name", "method_name", "sampling_type", "calculation", "result_uom", "instrument")}
		for m in methods.values() if m.sampling_type in wanted and cint(m.enabled)]


def throw(e: Exception):
	frappe.throw(str(e), frappe.ValidationError)


def flt_or_none(v):
	return flt(v) if v not in (None, "") and flt(v) else None
