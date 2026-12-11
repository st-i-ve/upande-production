"""Custom fields and form connections this app puts on doctypes it shares with other apps, made from code.

Why not the crop_production/custom/*.json files: during `bench install-app` frappe validates every Link and
Table field of a customised doctype (frappe.core.doctype.doctype.doctype.validate_fields, check_link_table_options;
skipped only while migrating), so one field pointing at a doctype the site lacks stops the whole install. A
customisation file cannot say "only where that doctype exists", and on Stock Entry the check also trips over
fields other apps left behind (a site with a Stock Entry Link to a missing doctype cannot sync any Stock Entry
customisation at install). So:

* Stock Entry and Stock Entry Detail: the roses harvest / grading fields are declared here and written with
  validation off, the pattern stock_entry_fields.py and silage_fields.py follow.
* Fields and connections that point at another app's doctype (Block from upande_propagation, Crop Material
  Stage, Summer Flower Market Demand, Summer Flower Motherstock Batch, ...) are made only when
  the doctype they point at, and the doctype they sit on, both exist. Installing that app later and migrating
  adds them. Stock Entry's Bucket Id (custom_bucket_id -> Bucket QR Code) is the post-harvest app's field now
  (docs/post-harvest-handover.md): production no longer makes it, and a site that has it keeps it.
* Bed.status / Bed.plant_count, the bed ledger mirror (Bed belongs to upande_core).

Runs after install (after_sync, once fixtures and customisations are in) and on every migrate. Idempotent;
never deletes a field. Not while production coexists with upande_agriculture / upande_summer_flowers: the take-over
runs it.
"""

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

MODULE = "Crop Production"

# The roses harvest and grading fields (ported from upande_agriculture). No module: sites that ran
# upande_agriculture already carry them without one, and they must not go when this app is uninstalled.
STOCK_ENTRY_FIELDS = {
	"Stock Entry": [
		{"fieldname": "custom_roses_production", "fieldtype": "Tab Break", "insert_after": "farm", "label": "Roses Production",
		 "depends_on": 'eval:doc.stock_entry_type == "Harvesting" || doc.stock_entry_type == "Receiving" || '
		               'doc.stock_entry_type == "Grading" || doc.stock_entry_type == "Receiving Quarantined"'},
		{"fieldname": "custom_harvest_details", "fieldtype": "Section Break", "insert_after": "custom_roses_production", "label": "Harvest Details"},
		{"fieldname": "custom_greenhouse", "fieldtype": "Link", "insert_after": "custom_harvest_details", "label": "Greenhouse", "options": "Warehouse"},
		{"fieldname": "custom_harvester", "fieldtype": "Link", "insert_after": "custom_bucket_id", "label": "Harvester", "options": "Employee"},
		{"fieldname": "custom_column_break_cmhbo", "fieldtype": "Column Break", "insert_after": "custom_harvester"},
		{"fieldname": "custom_cut_stage", "fieldtype": "Link", "insert_after": "custom_column_break_cmhbo", "label": "Cut Stage", "options": "Cut Stage"},
		{"fieldname": "custom_head_size", "fieldtype": "Link", "in_standard_filter": 1, "insert_after": "custom_cut_stage", "label": "Head Size", "options": "Head Size"},
		{"fieldname": "custom_grading_entry", "fieldtype": "Link", "options": "Stock Entry", "read_only": 1, "search_index": 1,
		 "label": "Grading Entry", "insert_after": "custom_cut_stage",
		 "description": "Spray Roses only: the Grading entry this Harvesting entry fed. Set automatically at grading time; not user-editable."},
		{"fieldname": "custom_harvest_entry", "fieldtype": "Link", "options": "Stock Entry", "read_only": 1, "search_index": 1,
		 "label": "Harvest Entry", "insert_after": "custom_grading_entry",
		 "description": "Spray Roses only: the Harvesting entry this Grading entry came from. Set automatically at grading time; not user-editable."},
		{"fieldname": "custom_receiving_batch_id", "fieldtype": "Data", "insert_after": "custom_harvest_entry", "label": "Receiving Batch Id", "search_index": 1},
		{"fieldname": "custom_grading_details", "fieldtype": "Section Break", "insert_after": "custom_receiving_batch_id", "label": "Grading Details"},
		{"fieldname": "custom_graded_by", "fieldtype": "Link", "insert_after": "custom_grading_details", "label": "Graded By", "options": "Employee"},
		{"fieldname": "custom_column_break_dhdqx", "fieldtype": "Column Break", "insert_after": "custom_graded_by"},
		{"fieldname": "custom_bunched_by", "fieldtype": "Link", "insert_after": "custom_column_break_dhdqx", "label": "Bunched By", "options": "UOM"},
		{"fieldname": "custom_column_break_r55dl", "fieldtype": "Column Break", "insert_after": "custom_bunched_by"},
		{"fieldname": "custom_bunch_id", "fieldtype": "Data", "insert_after": "custom_column_break_r55dl", "label": "Bunch Id", "search_index": 1},
		{"fieldname": "custom_scanning_details", "fieldtype": "Section Break", "insert_after": "custom_bunch_id", "label": "Scanning Details"},
		{"fieldname": "custom_scanned_grading", "fieldtype": "Check", "insert_after": "custom_scanning_details", "label": "Scanned Grading"},
		{"fieldname": "custom_column_break_vngh1", "fieldtype": "Column Break", "insert_after": "custom_scanned_grading"},
		{"fieldname": "custom_scanned_packing", "fieldtype": "Check", "insert_after": "custom_column_break_vngh1", "label": "Scanned Packing"},
		{"fieldname": "custom_column_break_k20sa", "fieldtype": "Column Break", "insert_after": "total_outgoing_value"},
	],
	"Stock Entry Detail": [
		{"fieldname": "custom_rejection_reason", "fieldtype": "Data", "label": "Rejection Reason", "insert_after": "custom_stem_length",
		 "allow_on_submit": 1, "columns": 2, "in_list_view": 1, "depends_on": "eval:parent.stock_entry_type=='Field Rejects'"},
	],
}

# (doctype the field sits on, doctype it points at, field). Made only where both exist.
LINKED_FIELDS = [
	("Bed", "Block",
	 {"fieldname": "custom_block", "fieldtype": "Link", "insert_after": "custom_summer_flowers_section", "label": "Block",
	  "options": "Block", "module": MODULE,
	  "description": "Beds are grouped by greenhouse out of the box; this is what puts them under a production block."}),
	("Crop Cycle", "Block",
	 {"fieldname": "custom_block", "fieldtype": "Link", "insert_after": "custom_biological_asset", "label": "Block",
	  "options": "Block", "module": MODULE, "depends_on": "eval:doc.custom_cycle_scope=='Block'",
	  "mandatory_depends_on": "eval:doc.custom_cycle_scope=='Block'",
	  "description": "The block this cycle stands on. Its beds carry the area, the capacity and the coverage, the way a "
	                 "greenhouse's bed range does for a rose."}),
	# the greenhouse convergence (docs/superpowers/specs/2026-12-08-greenhouse-convergence-plan.md): the old flower
	# records point at their copies. Filled by the phase 2 link patch; planning and propagation follow them.
	# Planting Calendar lives in crop_material_planning where that app is installed, else here: a shared field
	# either way.
	("Crop Cycle", "Production Crop Cycle",
	 {"fieldname": "production_crop_cycle", "fieldtype": "Link", "insert_after": "replaces", "label": "Production Crop Cycle",
	  "options": "Production Crop Cycle", "module": MODULE, "read_only": 1, "no_copy": 1, "search_index": 1,
	  "description": "The Production Crop Cycle this cycle was copied to."}),
	("Planting Calendar", "Production Crop Cycle",
	 {"fieldname": "cycle", "fieldtype": "Link", "insert_after": "crop_cycle", "label": "Production Crop Cycle",
	  "options": "Production Crop Cycle", "module": MODULE, "no_copy": 1, "search_index": 1,
	  "description": "The (planned) Production Crop Cycle this planting supplies."}),
	("Crop Cycle", "Summer Flower Market Demand",
	 {"fieldname": "custom_market_demand", "fieldtype": "Link", "insert_after": "custom_crop_protocol_version",
	  "label": "Market Demand", "options": "Summer Flower Market Demand", "module": MODULE,
	  "depends_on": "custom_is_summer_flower_cycle"}),
	("Crop Cycle", "Summer Flower Motherstock Batch",
	 {"fieldname": "custom_propagation_batch", "fieldtype": "Link", "insert_after": "custom_supplier",
	  "label": "Propagation Batch", "options": "Summer Flower Motherstock Batch", "module": MODULE,
	  "depends_on": "custom_is_summer_flower_cycle"}),
	("Crop Protocol", "Crop Material Stage",
	 {"fieldname": "custom_sf_material_route", "fieldtype": "Table", "insert_after": "custom_sf_route_section",
	  "label": "Material Route", "options": "Crop Material Stage", "hidden": 1, "module": MODULE}),
	("Crop Protocol", "Crop Material Stage",
	 {"fieldname": "custom_sf_m1_steps", "fieldtype": "Table", "insert_after": "custom_sf_m1_steps_section",
	  "label": "Steps after it arrives", "options": "Crop Material Stage", "module": MODULE,
	  "depends_on": "eval:doc.custom_sf_m1_entry"}),
	("Crop Protocol", "Crop Material Stage",
	 {"fieldname": "custom_sf_m2_steps", "fieldtype": "Table", "insert_after": "custom_sf_m2_steps_section",
	  "label": "Steps after it arrives", "options": "Crop Material Stage", "module": MODULE,
	  "depends_on": "eval:doc.custom_sf_m2_entry"}),
]

# Form connections (DocType Link rows): (doctype, group, link doctype, link field, parent doctype, table field).
# A connection is made only where its doctypes exist and the link field is really on the linked doctype, so a
# form never asks the database for a column it has not got.
CONNECTIONS = [
	("Crop Cycle", "Buy", "Material Request", "custom_sf_crop_cycle", None, None),
	("Crop Cycle", "Ground", "Greenhouse Bed Range", "crop_cycle", "Greenhouse", "bed_range"),
	("Crop Cycle", "Grow", "Bed Work Order", "crop_cycle", None, None),
	("Crop Cycle", "Grow", "Block Production Budget", "crop_cycle", None, None),
	("Crop Cycle", "Grow", "Crop Cycle", "replaces", None, None),
	("Crop Cycle", "Grow", "Planting Calendar", "crop_cycle", None, None),
	("Crop Cycle", "Raise", "Seedling Dispatch", "target_crop_cycle", None, None),
	("Crop Protocol", "Ground", "Greenhouse Bed Range", "crop_protocol", "Greenhouse", "bed_range"),
	("Crop Protocol", "Grow", "Crop Cycle", "crop_protocol", None, None),
	("Crop Protocol", "Protocol", "Crop Protocol Version", "crop_protocol", None, None),
	("Block", "Buy", "Material Request", "custom_sf_block", None, None),
	("Block", "Buy", "Purchase Invoice Item", "custom_block", "Purchase Invoice", "items"),
	("Block", "Buy", "Purchase Order Item", "custom_block", "Purchase Order", "items"),
	("Block", "Buy", "Purchase Receipt Item", "custom_block", "Purchase Receipt", "items"),
	("Block", "Ground", "Bed", "custom_block", None, None),
	("Block", "Ground", "Block Change Result", "created_block", "Block Change Request", "results"),
	("Block", "Grow", "Bed Work Order", "block", None, None),
	("Block", "Grow", "Block Production Budget", "block", None, None),
	("Block", "Grow", "Crop Cycle", "custom_block", None, None),
	("Block", "Grow", "Planting Calendar", "block", None, None),
	("Block", "Plan", "Summer Flower Plan Block", "block", "Summer Flower Production Plan", "plan_blocks"),
	("Block", "Plan", "Summer Flower Season Planting", "block", "Summer Flower Season Plan", "rows"),
	("Block", "Raise", "Propagation Trough Lift", "destination", "Trough Setting", "lifts"),
]

BED_STATUS_OPTIONS = "Empty\nPlanted\nProducing\nHarvesting\nTransplanted\nPartially Uprooted\nUprooted"


def _doctype_exists(name: str) -> bool:
	return bool(name) and bool(frappe.db.exists("DocType", name)) and frappe.db.table_exists(name)


def ensure_stock_entry_fields():
	if not _doctype_exists("Stock Entry"):
		return
	fields = {dt: [dict(f) for f in rows] for dt, rows in STOCK_ENTRY_FIELDS.items()}
	if not _has_column("Stock Entry", "custom_bucket_id"):
		# no bucket field on this site (the post-harvest app's): the harvester follows the greenhouse instead
		for f in fields["Stock Entry"]:
			if f["insert_after"] == "custom_bucket_id":
				f["insert_after"] = "custom_greenhouse"
	create_custom_fields(fields, ignore_validate=True, update=True)


def ensure_linked_fields() -> list[str]:
	"""Make each LINKED_FIELDS field whose two doctypes exist. Returns "Doctype.field" for every one in place."""
	wanted = {}
	for dt, target, field in LINKED_FIELDS:
		if _doctype_exists(dt) and _doctype_exists(target):
			wanted.setdefault(dt, []).append(field)
	if wanted:
		create_custom_fields(wanted, ignore_validate=True, update=True)
	return [f"{dt}.{f['fieldname']}" for dt, fields in wanted.items() for f in fields]


def _has_column(doctype: str, fieldname: str) -> bool:
	return _doctype_exists(doctype) and frappe.db.has_column(doctype, fieldname)


def ensure_connections() -> int:
	"""Add each CONNECTIONS row whose doctypes and link field exist and that the form does not have yet."""
	made = 0
	for parent, group, link_dt, link_field, parent_dt, table_field in CONNECTIONS:
		if not _doctype_exists(parent) or not _has_column(link_dt, link_field):
			continue
		if parent_dt and not _doctype_exists(parent_dt):
			continue
		if frappe.db.exists("DocType Link", {"parent": parent, "link_doctype": link_dt, "link_fieldname": link_field}):
			continue
		idx = (frappe.db.sql("select max(idx) from `tabDocType Link` where parent=%s", parent)[0][0] or 0) + 1
		frappe.get_doc({
			"doctype": "DocType Link", "parent": parent, "parenttype": "DocType", "parentfield": "links", "idx": idx,
			"group": group, "link_doctype": link_dt, "link_fieldname": link_field,
			"parent_doctype": parent_dt, "table_fieldname": table_field, "is_child_table": 1 if parent_dt else 0,
			"custom": 1,
		}).db_insert()
		frappe.clear_cache(doctype=parent)
		made += 1
	return made


def ensure_bed_fields():
	"""Bed.status / Bed.plant_count: mirrored from the Greenhouse bed ledger on every save there."""
	if not _doctype_exists("Bed"):
		return
	meta = frappe.get_meta("Bed")
	fields = []
	if not meta.has_field("status"):
		fields.append({
			"fieldname": "status", "fieldtype": "Select", "label": "Status", "options": BED_STATUS_OPTIONS,
			"insert_after": "variety", "in_list_view": 1, "in_standard_filter": 1, "read_only": 1,
			"description": "Mirrored from the Greenhouse bed ledger on every save there.",
		})
	elif frappe.db.exists("Custom Field", "Bed-status") and "Partially Uprooted" not in (
		frappe.db.get_value("Custom Field", "Bed-status", "options") or ""
	):
		frappe.db.set_value("Custom Field", "Bed-status", "options", BED_STATUS_OPTIONS)
	if not meta.has_field("plant_count"):
		fields.append({
			"fieldname": "plant_count", "fieldtype": "Int", "label": "Plant Count",
			"insert_after": "status", "in_list_view": 1, "read_only": 1, "non_negative": 1,
			"description": "Mirrored from the Greenhouse bed ledger on every save there.",
		})
	if fields:
		create_custom_fields({"Bed": fields}, ignore_validate=True)
	frappe.clear_cache(doctype="Bed")


def ensure_all():
	from upande_production.production.logic import coexistence

	if coexistence.coexisting():
		# upande_agriculture / upande_summer_flowers ship these fields (their customisation files) and own the
		# doctypes: production adds nothing to them until it takes over (production/logic/takeover.py)
		return
	ensure_stock_entry_fields()
	ensure_linked_fields()
	ensure_connections()
	ensure_bed_fields()
