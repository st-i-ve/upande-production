"""The protocol's feeding table becomes crop nutrition's Fertigation Programme (UpandeCNP).

Production keeps no feeding of its own any more: an installed plug-in shows its programme on the protocol
through the `production_protocol_feeding` hook. Rows already on protocols are moved first, into one
Fertigation Programme per section / variety / farm (the newest protocol's rows where several protocols share
one), and only then does the table go. With rows to move and no Fertigation Programme to move them to, the
migrate stops rather than lose them. A no-op where the table is gone or empty.
"""

import frappe

TABLE = "Production Protocol Feeding"
FIELDS = ("cycle", "week_from", "week_to", "stage", "ec", "ph", "irrigation_dry", "irrigation_wet", "irrigation_unit",
	"base_feeding", "foliar", "drench_spray", "pre_harvest_interval_days")


def execute():
	if not frappe.db.table_exists(TABLE):
		return
	rows = frappe.db.sql(f"""select f.parent, {", ".join("f." + c for c in FIELDS)}
		from `tab{TABLE}` f where f.parenttype = 'Production Protocol' order by f.parent, f.idx""", as_dict=True)
	if rows:
		if not frappe.db.table_exists("Fertigation Programme"):
			frappe.throw("Production Protocols hold feeding rows but UpandeCNP (Fertigation Programme) is not installed: "
				"install it before this migrate, or the feeding programme would be lost.")
		move(rows)
	if frappe.db.exists("DocType", TABLE):
		frappe.delete_doc("DocType", TABLE, force=True, ignore_permissions=True, ignore_missing=True)
	frappe.db.sql_ddl(f"drop table if exists `tab{TABLE}`")


def move(rows):
	by_protocol = {}
	for r in rows:
		by_protocol.setdefault(r.parent, []).append({k: r.get(k) for k in FIELDS})
	heads = frappe.get_all("Production Protocol", filters={"name": ("in", list(by_protocol))},
		fields=["name", "crop", "variety", "farm", "modified"], order_by="modified desc")
	done = set()
	for h in heads:  # newest first: it wins where several protocols share a section / variety / farm
		key = (h.crop, h.variety or None, h.farm or None)
		if not h.crop or key in done:
			continue
		done.add(key)
		existing = frappe.db.get_value("Fertigation Programme", {"section": h.crop, "variety": h.variety or ("is", "not set"),
			"farm": h.farm or ("is", "not set")})
		if existing:
			continue
		doc = frappe.get_doc({"doctype": "Fertigation Programme", "section": h.crop, "variety": h.variety, "farm": h.farm,
			"is_active": 1, "rows": by_protocol[h.name], "notes": f"Moved from protocol {h.name}."})
		doc.flags.ignore_validate = True
		doc.insert(ignore_permissions=True)
