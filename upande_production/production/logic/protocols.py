"""Protocol versions and manager approval.

Draft -> Pending Approval -> Active (previous Active of the family becomes Superseded), or the manager
sends it back (Draft, with a note) or rejects it outright (Rejected). A manager can retire the Active
version with a reason (Retired: never offered for new cycles or planned, running cycles keep their history)
and un-retire it while no other version of the family is Active. Active protocols are never edited
in place: `new_version` copies the Active one to a Draft with version + 1. Only Active protocols are
offered for new cycles and plan generation; cycles keep the version they were started with.
"""

import frappe
from frappe import _
from frappe.utils import now_datetime

from upande_production.production.logic import rules
from upande_production.production.logic.settings import crop_allowed, is_manager, is_supervisor

DT = "Production Protocol"
STATUSES = ("Draft", "Pending Approval", "Active", "Superseded", "Rejected", "Retired")
KEY_FIELDS = ("operation", "week", "later_cycle_week", "repeats", "planned_qty", "description")
CULTURAL_FIELDS = ("operation", "schedule", "interval_weeks", "times_per_week", "establishment_period_weeks", "pre_harvest_interval_days",
	"occurrences", "later_cycle_timing", "later_cycle_establishment_weeks", "later_cycle_occurrences", "planned_qty", "description")
TABLES = {"key_activities": KEY_FIELDS, "cultural_activities": CULTURAL_FIELDS}
# How a farm grows the variety (beds, lighting, harvest split): copied into every new version like the activities,
# edited on a Draft, compared between versions. What the variety itself does is on Production Variety. What it is
# fed is crop nutrition's (UpandeCNP's Fertigation Programme): an installed plug-in shows it on the protocol
# through the `production_protocol_feeding` hook, read-only here.
PRACTICE_FIELDS = ("farm", "net_bed_m2", "plants_per_bed", "lighting_hours_wet", "lighting_hours_dry", "lighting_window",
	"crop_height_lights_on_cm", "crop_height_lights_off")
FEEDING_FIELDS = ("cycle", "week_from", "week_to", "stage", "ec", "ph", "irrigation_dry", "irrigation_wet", "irrigation_unit",
	"base_feeding", "foliar", "drench_spray", "pre_harvest_interval_days")
PRACTICE_TABLES = {"harvest_split": ("week", "share_pct")}
TEMPLATE_FIELDS = ("lifespan_years", "harvest_pattern", "harvest_interval_weeks", "is_flowering",
	"weeks_to_first_flowering", "weeks_flowering_to_harvest", "weeks_to_reflower_after_harvest", "plants_per_m2",
	"weeks_to_maturity", "flowering_pattern", "flowering_interval_weeks", "growing_cycle_type", "weeks_in_ground",
	"establishment_weeks", "total_flushes", "stems_per_plant_life", "stems_per_cut", "field_losses_pct", "harvest_weeks_per_year")
TEXT_FIELDS = ("operation", "description", "schedule", "repeats")
HEAD_FIELDS = ("protocol_name", "item", "variety")


def _need_manager():
	if not is_manager():
		frappe.throw(_("Only a Production Manager can approve protocols."), frappe.PermissionError)


def _need_supervisor():
	if not is_supervisor():
		frappe.throw(_("You do not have permission to change protocols."), frappe.PermissionError)


def _doc(name):
	frappe.has_permission(DT, "read", throw=True)
	return frappe.get_doc(DT, name)


def _move(doc, status, **fields):
	doc.flags.protocol_transition = True
	doc.version_status = status
	doc.update(fields)
	doc.save(ignore_permissions=True)


def _rows(doc, table, with_name=True):
	fields = TABLES[table]
	return [{**({"name": r.name} if with_name else {}), **{k: r.get(k) for k in fields}} for r in doc.get(table) or []]


def _tables(doc, with_name=True):
	return {t: _rows(doc, t, with_name) for t in TABLES}


def _practice(doc, with_name=True):
	"""The protocol's farm practice: its fields and the harvest split table."""
	out = {f: doc.get(f) for f in PRACTICE_FIELDS}
	for table, fields in PRACTICE_TABLES.items():
		out[table] = [{**({"name": r.name} if with_name else {}), **{k: r.get(k) for k in fields}} for r in doc.get(table) or []]
	return out


def _feeding(doc):
	"""The feeding programme a plug-in keeps for this protocol's section, variety and farm:
	{"feeding_programme": rows, "feeding_source": {label, url} | None}. The last installed app answering wins;
	with none, no feeding is shown."""
	out = {"feeding_programme": [], "feeding_source": None}
	for path in frappe.get_hooks("production_protocol_feeding"):
		try:
			got = frappe.get_attr(path)(section=doc.crop, variety=doc.variety, farm=doc.get("farm"))
		except Exception:
			frappe.log_error(title=f"production_protocol_feeding: {path}")
			continue
		if got:
			out = {"feeding_programme": [{k: r.get(k) for k in FEEDING_FIELDS} for r in got.get("rows") or []],
				"feeding_source": got.get("source")}
	return out


def _template(doc):
	vals = frappe.db.get_value("Production Variety", doc.variety, list(TEMPLATE_FIELDS),
		as_dict=True) if doc.variety else None
	out = {f: (vals.get(f) if vals else None) for f in TEMPLATE_FIELDS}
	out["flowering_seasons"] = frappe.get_all("Production Variety Flowering Season", filters={
		"parent": doc.variety, "parenttype": "Production Variety"}, fields=["season_name", "start_month"],
		order_by="idx asc") if doc.variety and out.get("flowering_pattern") == "Seasonal" else []
	for table, child, fields in (("flushes", "Production Variety Flush", ["flush_number", "weeks_after_first_flush", "stems_per_plant"]),
			("grade_mix", "Production Variety Grade", ["grade", "share_pct"])):
		out[table] = frappe.get_all(child, filters={"parent": doc.variety, "parenttype": "Production Variety", "parentfield": table},
			fields=fields, order_by="idx asc") if doc.variety else []
	return out


def _norm(field, v):
	if field == "times_per_week":
		return float(v or 1)
	if field in TEXT_FIELDS:
		return v or ""
	return float(v or 0)


def _row(doc) -> dict:
	return {
		"name": doc.name, "protocol_name": doc.protocol_name, "crop": doc.crop, "item": doc.item, "variety": doc.variety,
		"version": doc.version, "version_status": doc.version_status, "protocol_family": doc.protocol_family,
		"previous_version": doc.previous_version, "submitted_by": doc.submitted_by,
		"submitted_at": doc.submitted_at, "approved_by": doc.approved_by, "approved_at": doc.approved_at,
		"review_note": doc.review_note, "retired_by": doc.get("retired_by"), "retired_at": doc.get("retired_at"),
		"retire_reason": doc.get("retire_reason"), **_template(doc), **_tables(doc), **_practice(doc), **_feeding(doc),
	}


def list_protocols(crop) -> dict:
	"""Families (one per protocol) with their versions, newest first, for a crop."""
	frappe.has_permission(DT, "read", throw=True)
	names = frappe.get_all(DT, filters={"crop": crop}, pluck="name")
	fams = {}
	for n in names:
		d = frappe.get_doc(DT, n)
		fams.setdefault(d.protocol_family or d.name, []).append(_row(d))
	families = []
	for fam, versions in fams.items():
		versions.sort(key=lambda v: v["version"] or 0, reverse=True)
		cur = next((v for v in versions if v["version_status"] == "Active"), None)
		head = cur or versions[0]
		families.append({
			"family": fam, "label": versions[-1]["protocol_name"] if versions else fam, "crop": crop,
			"item": head["item"], "active": cur["name"] if cur else None,
			"has_pending": any(v["version_status"] == "Pending Approval" for v in versions),
			"versions": versions,
		})
	families.sort(key=lambda f: f["label"].lower())
	return {"families": families}


def new_version(name) -> dict:
	_need_supervisor()
	src = _doc(name)
	if src.version_status != "Active":
		frappe.throw(_("Only the Active version can be copied to a new version."), frappe.ValidationError)
	fam = src.protocol_family or src.name
	if frappe.db.exists(DT, {"protocol_family": fam, "version_status": ("in", ["Draft", "Pending Approval"])}):
		frappe.throw(_("This protocol already has a version in progress."), frappe.ValidationError)
	top = max(frappe.get_all(DT, filters={"protocol_family": fam}, pluck="version") or [1])
	base = frappe.db.get_value(DT, fam, "protocol_name") or src.protocol_name.rsplit(" v", 1)[0]
	doc = frappe.get_doc({
		"doctype": DT, "protocol_name": f"{base} v{top + 1}", "crop": src.crop, "item": src.item, "variety": src.variety,
		"version": top + 1, "version_status": "Draft", "protocol_family": fam, "previous_version": src.name,
		**_tables(src, with_name=False), **_practice(src, with_name=False),
	})
	doc.insert(ignore_permissions=True)
	return {"name": doc.name, "version": doc.version}


def create_protocol(crop, protocol_name, variety=None, item=None, copy_from=None) -> dict:
	"""A new protocol family: version 1 as a Draft, optionally with the activities of an existing version
	(`copy_from`, of the same crop) copied in. The harvest pattern and the other template fields come from
	the variety, as for every protocol."""
	_need_supervisor()
	frappe.has_permission(DT, "create", throw=True)
	name = " ".join((protocol_name or "").split())
	if not name:
		frappe.throw(_("Give the protocol a name."), frappe.ValidationError)
	if not crop or not frappe.db.exists("Production Section", crop):
		frappe.throw(_("Choose a crop."), frappe.ValidationError)
	if not crop_allowed(crop):
		frappe.throw(_("You are not permitted to create protocols for this crop."), frappe.PermissionError)
	if frappe.db.exists(DT, name) or frappe.db.exists(DT, {"protocol_family": name}):
		frappe.throw(_("A protocol named {0} already exists.").format(name), frappe.ValidationError)
	if variety:
		vcrop = frappe.db.get_value("Production Variety", variety, "crop")
		if vcrop is None:
			frappe.throw(_("Variety {0} does not exist.").format(variety), frappe.ValidationError)
		if vcrop != crop:
			frappe.throw(_("Variety {0} belongs to {1}, not {2}.").format(variety, vcrop, crop), frappe.ValidationError)
	tables = {}
	if copy_from:
		src = _doc(copy_from)
		if src.crop != crop:
			frappe.throw(_("{0} belongs to another crop and cannot be copied.").format(copy_from), frappe.ValidationError)
		tables = {**_tables(src, with_name=False), **_practice(src, with_name=False)}
		item = item or src.item
		variety = variety or src.variety
	doc = frappe.get_doc({
		"doctype": DT, "protocol_name": name, "crop": crop, "item": item or None, "variety": variety or None,
		"version": 1, "version_status": "Draft", "protocol_family": name, **tables,
	})
	doc.insert(ignore_permissions=True)
	return {"name": doc.name, "version": doc.version, "version_status": doc.version_status}


def submit_for_approval(name) -> dict:
	_need_supervisor()
	doc = _doc(name)
	if doc.version_status != "Draft":
		frappe.throw(_("Only a Draft can be submitted for approval."), frappe.ValidationError)
	if not (doc.key_activities or doc.cultural_activities):
		frappe.throw(_("Add at least one key or cultural activity before submitting."), frappe.ValidationError)
	_move(doc, "Pending Approval", submitted_by=frappe.session.user, submitted_at=now_datetime())
	return {"name": doc.name, "version_status": doc.version_status}


def _pending(name):
	doc = _doc(name)
	if doc.version_status != "Pending Approval":
		frappe.throw(_("{0} is {1}, not Pending Approval.").format(name, doc.version_status),
			frappe.ValidationError)
	return doc


def approve(name) -> dict:
	_need_manager()
	doc = _pending(name)
	fam = doc.protocol_family or doc.name
	for old in frappe.get_all(DT, filters={"protocol_family": fam, "version_status": "Active", "name": ("!=", doc.name)},
			pluck="name"):
		_move(frappe.get_doc(DT, old), "Superseded")
	_move(doc, "Active", approved_by=frappe.session.user, approved_at=now_datetime(), review_note=None)
	return {"name": doc.name, "version_status": "Active"}


def _note(note):
	note = (note or "").strip()
	if not note:
		frappe.throw(_("A note is required."), frappe.ValidationError)
	return note


def send_back(name, note) -> dict:
	_need_manager()
	note = _note(note)
	doc = _pending(name)
	_move(doc, "Draft", review_note=note)
	return {"name": doc.name, "version_status": "Draft"}


def reject(name, note) -> dict:
	_need_manager()
	note = _note(note)
	doc = _pending(name)
	_move(doc, "Rejected", review_note=note)
	return {"name": doc.name, "version_status": "Rejected"}


def retire(name, reason) -> dict:
	"""Take the Active version out of use. New cycles and plans no longer pick it; cycles already on it keep
	their history."""
	_need_manager()
	reason = _note(reason)
	doc = _doc(name)
	if doc.version_status != "Active":
		frappe.throw(_("Only the Active version can be retired; {0} is {1}.").format(name, doc.version_status),
			frappe.ValidationError)
	fam = doc.protocol_family or doc.name
	if frappe.db.exists(DT, {"protocol_family": fam, "version_status": ("in", ["Draft", "Pending Approval"])}):
		frappe.throw(_("This protocol has a version in progress. Reject or finish it before retiring."),
			frappe.ValidationError)
	_move(doc, "Retired", retired_by=frappe.session.user, retired_at=now_datetime(), retire_reason=reason)
	return {"name": doc.name, "version_status": "Retired"}


def unretire(name) -> dict:
	"""Put a Retired version back in use, if no other version of its family is Active."""
	_need_manager()
	doc = _doc(name)
	if doc.version_status != "Retired":
		frappe.throw(_("{0} is {1}, not Retired.").format(name, doc.version_status), frappe.ValidationError)
	fam = doc.protocol_family or doc.name
	if frappe.db.exists(DT, {"protocol_family": fam, "version_status": "Active", "name": ("!=", doc.name)}):
		frappe.throw(_("Another version of this protocol is Active."), frappe.ValidationError)
	_move(doc, "Active", retired_by=None, retired_at=None, retire_reason=None)
	return {"name": doc.name, "version_status": "Active"}


def diff(name) -> dict:
	"""Differences of a version against its previous version: head fields and activity by activity. The
	changes of both tables are in `steps`, each with a `table` field."""
	doc = _doc(name)
	prev = frappe.get_doc(DT, doc.previous_version) if doc.previous_version else None
	op_names = dict(frappe.get_all("Field Operation", fields=["name", "operation_name"], as_list=True))
	out = {"name": doc.name, "previous": prev.name if prev else None, "fields": [], "steps": [],
		"rule_check": rules.rule_check(doc)}

	def label(op):
		return op_names.get(op, op)

	if not prev:
		for table in TABLES:
			out["steps"] += [{"table": table, "change": "added", "operation": r["operation"],
				"operation_name": label(r["operation"]), "after": r} for r in _rows(doc, table, False)]
		return out
	for f in HEAD_FIELDS + PRACTICE_FIELDS:
		a, b = prev.get(f), doc.get(f)
		if f == "protocol_name":
			continue  # versions are named v1, v2, ... on purpose
		if (a or None) != (b or None):
			out["fields"].append({"field": f, "before": a, "after": b})
	for table, fields in PRACTICE_TABLES.items():  # whole-table changes: these rows have no operation to key on
		a, b = _practice(prev, False)[table], _practice(doc, False)[table]
		if a != b:
			out["fields"].append({"field": table, "before": len(a), "after": len(b)})

	def keyed(p, table):
		seen, m = {}, {}
		for r in _rows(p, table, False):
			n = seen[r["operation"]] = seen.get(r["operation"], 0) + 1
			m[(r["operation"], n)] = r
		return m

	for table, fields in TABLES.items():
		old, new = keyed(prev, table), keyed(doc, table)
		for key in list(new) + [k for k in old if k not in new]:
			a, b = old.get(key), new.get(key)
			base = {"table": table, "operation": key[0], "operation_name": label(key[0])}
			if a and not b:
				out["steps"].append({**base, "change": "removed", "before": a})
			elif b and not a:
				out["steps"].append({**base, "change": "added", "after": b})
			else:
				ch = [{"field": f, "before": a[f], "after": b[f]} for f in fields if _norm(f, a[f]) != _norm(f, b[f])]
				if ch:
					out["steps"].append({**base, "change": "changed", "changes": ch, "before": a, "after": b})
	return out


def rule_check(name) -> list:
	"""Steps of this version that would land in a forbidden stage or window for its variety."""
	return rules.rule_check(_doc(name))


def pending_list(crop=None) -> dict:
	"""Pending Approval versions (with their diffs) for the Approvals page."""
	frappe.has_permission(DT, "read", throw=True)
	filters = {"version_status": "Pending Approval"}
	if crop:
		filters["crop"] = crop
	rows = []
	for n in frappe.get_all(DT, filters=filters, pluck="name", order_by="submitted_at asc"):
		d = frappe.get_doc(DT, n)
		users = frappe.db.get_value("User", d.submitted_by, "full_name") if d.submitted_by else None
		rows.append({**_row(d), "submitted_by_name": users or d.submitted_by, "diff": diff(n)})
	return {"rows": rows}


def pending_counts() -> dict:
	"""{crop: n} of Pending Approval versions."""
	rows = frappe.db.sql(
		"select crop, count(*) from `tabProduction Protocol` where version_status = 'Pending Approval' group by crop"
	)
	return {c: n for c, n in rows}


def save_draft(data) -> dict:
	"""Edit a Draft's item, its key and cultural tables, and its farm practice (PRACTICE_FIELDS and the harvest
	split table). Only what `data` carries is changed; row names are ignored. Anything not a Draft
	is refused."""
	import json

	_need_supervisor()
	if isinstance(data, str):
		data = json.loads(data or "{}")
	doc = _doc(data.get("name"))
	if doc.version_status != "Draft":
		frappe.throw(_("Only a Draft can be edited."), frappe.ValidationError)
	if data.get("capital_activities"):
		frappe.throw(_("A protocol holds no capital activities; budget capital costs on the block."), frappe.ValidationError)
	if "item" in data:
		doc.item = data["item"] or None
	for table, fields in {**TABLES, **PRACTICE_TABLES}.items():
		if table in data:
			doc.set(table, [{k: r.get(k) for k in fields} for r in data[table] or []])
	for f in PRACTICE_FIELDS:
		if f in data:
			doc.set(f, data[f] if data[f] not in ("",) else None)
	doc.save(ignore_permissions=True)
	return {"name": doc.name}
