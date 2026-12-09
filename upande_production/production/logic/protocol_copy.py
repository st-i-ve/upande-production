"""Copy the flower Crop Protocols into Production Protocol (one protocol system; decision 2026-12-09).

Copy only: the Crop Protocols and their versions are not touched, and readers still read them until a later slice
switches them. Each Crop Protocol Version becomes a Production Protocol `<Crop Protocol> v<version>` with its farm,
version and status (Draft, Pending Approval, Active, Superseded), in the family of its Crop Protocol, the earlier
version linked as previous_version. A Crop Protocol with no version becomes one Production Protocol of its own name.
Each copy keeps its source in `legacy_crop_protocol` / `legacy_crop_protocol_version`, which is also what makes a
second run copy nothing.

What is copied is what Production Protocol has a field for (density, bed and lifespan figures, approval). Everything
else (flush curve, grade allocation, material route ...) stays on the source, reachable through the legacy link,
until the readers move. A protocol whose variety item has no Production Variety is reported and not copied.
"""

import frappe
from frappe.utils import cint, flt

CP = "Crop Protocol"
CPV = "Crop Protocol Version"
PP = "Production Protocol"
VARIETY = "Production Variety"
STATUSES = ("Draft", "Pending Approval", "Active", "Superseded")


def status_of_version(status) -> str:
	"""Pure: a Crop Protocol Version status as a Production Protocol status (unknown -> Draft)."""
	return status if status in STATUSES else "Draft"


def status_of_protocol(sf_status) -> str:
	"""Pure: a version-less Crop Protocol's approval (custom_sf_protocol_status) as a Production Protocol status."""
	return {"Approved": "Active", "Pending Approval": "Pending Approval"}.get(sf_status or "", "Draft")


def copy_name(protocol, version=None) -> str:
	"""Pure: the Production Protocol name of a copy."""
	return f"{protocol} v{cint(version)}" if version else protocol


def _first(src, *fields):
	for f in fields:
		v = src.get(f)
		if v not in (None, "", 0):
			return v
	return None


def figures(src) -> dict:
	"""Pure: the Production Protocol figures read off a Crop Protocol (Version) row (dict-like)."""
	return {
		"plants_per_m2": flt(_first(src, "plants_per_sqm_net", "plants_per_sqm")),
		"plants_per_bed": cint(_first(src, "plants_per_bed", "custom_sf_plants_per_bed")),
		"net_bed_m2": flt(_first(src, "sqm_net_per_bed", "custom_sf_sqm_net_per_bed")),
		"lifespan_years": flt(_first(src, "life_expectancy_years", "productive_life_years")),
	}


def _variety(item, fallback=None):
	v = frappe.db.get_value(VARIETY, {"item": item}, "name") if item else None
	return v or fallback


def _insert(values, report) -> str | None:
	if frappe.db.exists(PP, values["protocol_name"]):
		report["name_taken"].append(values["protocol_name"])
		return None
	v = frappe.db.get_value(VARIETY, values["variety"], ["crop", "field_crop", "sub_crop", "item"], as_dict=True)
	values.update({"crop": v.crop, "field_crop": v.field_crop, "sub_crop": v.sub_crop, "item": v.item})
	status = values.pop("version_status")
	# inserted as a Draft and given its status after, so a site's workflow on Production Protocol (Draft first)
	# cannot refuse an Active or Superseded copy
	doc = frappe.get_doc({"doctype": PP, **values, "version_status": "Draft"})
	doc.insert(ignore_permissions=True)
	if status != "Draft":
		frappe.db.set_value(PP, doc.name, "version_status", status, update_modified=False)
	report["copied"] += 1
	return doc.name


def _row(doctype, name):
	return frappe.db.get_value(doctype, name, "*", as_dict=True)


def _copy_versions(versions, report) -> None:
	done = set(frappe.get_all(PP, filters={"legacy_crop_protocol_version": ("is", "set")},
		pluck="legacy_crop_protocol_version", limit_page_length=0))
	for v in versions:
		if v.name in done:
			report["existing"] += 1
			continue
		row = _row(CPV, v.name)
		cp = _row(CP, row.crop_protocol) if row.crop_protocol else None
		variety = _variety(row.variety, cp and cp.get("production_variety"))
		if not variety:
			report["no_variety"].append(v.name)
			continue
		src = dict(cp or {})
		src.update({k: val for k, val in row.items() if val not in (None, "", 0)})
		_insert({"protocol_name": copy_name(row.crop_protocol or v.name, row.version or 1), "variety": variety,
			"farm": row.farm, "version": cint(row.version) or 1, "version_status": status_of_version(row.version_status),
			"protocol_family": row.crop_protocol or v.name, "approved_by": row.get("approved_by"),
			"approved_at": row.get("approved_on"), "legacy_crop_protocol": row.crop_protocol,
			"legacy_crop_protocol_version": v.name, **figures(src)}, report)


def _copy_unversioned(skip, report) -> None:
	for name in frappe.get_all(CP, pluck="name", limit_page_length=0):
		if name in skip:
			continue
		if frappe.db.exists(PP, {"legacy_crop_protocol": name, "legacy_crop_protocol_version": ("is", "not set")}):
			report["existing"] += 1
			continue
		cp = _row(CP, name)
		variety = _variety(cp.get("variety_item") or cp.get("variety"), cp.get("production_variety"))
		if not variety:
			report["no_variety"].append(name)
			continue
		_insert({"protocol_name": copy_name(name), "variety": variety, "farm": cp.get("farm"), "version": 1,
			"version_status": status_of_protocol(cp.get("custom_sf_protocol_status")), "protocol_family": name,
			"approved_by": cp.get("custom_sf_approved_by"), "approved_at": cp.get("custom_sf_approved_on"),
			"legacy_crop_protocol": name, **figures(cp)}, report)


def run() -> dict:
	"""Copy every Crop Protocol Version, then every version-less Crop Protocol. Returns the report."""
	report = {"copied": 0, "existing": 0, "no_variety": [], "name_taken": [], "linked_previous": 0}
	if not (frappe.db.table_exists(CP) and frappe.db.table_exists(PP) and frappe.db.has_column(PP, "legacy_crop_protocol")):
		return report
	if not frappe.db.count(CP):
		return report
	has_versions = frappe.db.table_exists(CPV) and frappe.db.has_column(CPV, "crop_protocol")
	versions = frappe.get_all(CPV, fields=["name", "crop_protocol"], order_by="crop_protocol, version",
		limit_page_length=0) if has_versions else []
	_copy_versions(versions, report)
	_copy_unversioned({v.crop_protocol for v in versions}, report)
	report["linked_previous"] = link_previous_versions()
	return report


def link_previous_versions() -> int:
	"""Each copied version points at the copy of the version it superseded (`supersedes`)."""
	if not frappe.db.has_column(CPV, "supersedes"):
		return 0
	n = 0
	copies = {r.legacy_crop_protocol_version: r for r in frappe.get_all(PP, filters={"legacy_crop_protocol_version": ("is", "set")},
		fields=["name", "legacy_crop_protocol_version", "previous_version"], limit_page_length=0)}
	for cpv, pp in copies.items():
		if pp.previous_version:
			continue
		older = frappe.db.get_value(CPV, cpv, "supersedes")
		if older and older in copies:
			frappe.db.set_value(PP, pp.name, "previous_version", copies[older].name, update_modified=False)
			n += 1
	return n


def copy_of(crop_protocol_version=None, crop_protocol=None, farm=None) -> str | None:
	"""The Production Protocol copied from a Crop Protocol Version, else the Active copy of a Crop Protocol (for the
	farm when given)."""
	if crop_protocol_version:
		name = frappe.db.get_value(PP, {"legacy_crop_protocol_version": crop_protocol_version}, "name")
		if name:
			return name
	if crop_protocol:
		filters = {"legacy_crop_protocol": crop_protocol, "version_status": "Active"}
		if farm:
			name = frappe.db.get_value(PP, {**filters, "farm": farm}, "name")
			if name:
				return name
		return frappe.db.get_value(PP, filters, "name")
	return None
