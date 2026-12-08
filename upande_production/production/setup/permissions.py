"""The roles this app's pages need on the field doctypes, granted ADDITIVELY.

This app used to ship custom_perms in crop_production/custom/{crop_cycle,crop_protocol,block,bed}.json. Frappe
syncs those by deleting every Custom DocPerm row of the doctype and inserting the file's (frappe/modules/utils.py,
"Custom DocPerm": "they get OVERRIDDEN on sync"), on install and on every migrate: every client ended with Crop
Cycle, Crop Protocol and Block limited to System Manager + Agriculture User, whatever it had set. Those files no
longer carry permissions; the same rows, and the read access the approvers and the Production roles need, are
granted here instead:

* a row is only ever added, a permission only ever switched on: nothing is removed or switched off;
* where the doctype has Custom DocPerm rows (the site, or the old sync, customised it) the grant goes there, else
  onto its standard DocPerm rows (which a migrate keeps: frappe re-imports a DocType without touching its
  permissions), so a site is never moved onto Custom DocPerm by this app;
* a role or doctype the site does not have is skipped (Farm Manager, Scout ... on a fresh site).

`snapshot()` / `restore()` cover install-app, which imports this app's DocTypes with reset_permissions: a site that
already had Crop Cycle (from upande_agriculture) gets its own DocPerm rows granted back after the import.
"""

import frappe

READ = ("read", "report", "select")
PTYPES = ("read", "write", "create", "delete", "submit", "cancel", "amend", "report", "export", "import", "share",
	"print", "email", "select")

AGRI_USER, AGRI_MANAGER, FARM_MANAGER = "Agriculture User", "Agriculture Manager", "Farm Manager"
APPROVERS = (AGRI_MANAGER, FARM_MANAGER)
PRODUCTION = ("Production Manager", "Production Supervisor", "Production Assistant Manager", "Production Viewer")
FIELD = ("Crop Cycle", "Crop Protocol", "Greenhouse", "Bed", "Block", "Cut Stage")
ROSE = FIELD + ("Crop Protocol Version", "Planting Calendar", "Block Change Request", "Bed Work Order",
	"Production Plan Form")

# (doctype, role, ptypes)
GRANTS = [
	# what the old custom_perms gave (so a fresh site keeps the same access, now beside its own rows)
	("Crop Cycle", AGRI_USER, ("select", "read", "write", "create", "export", "import", "print", "report")),
	("Crop Protocol", AGRI_USER, ("read", "write", "create", "report", "export", "share", "print", "email")),
	("Block", AGRI_USER, ("read", "write", "create", "report", "export", "share", "print", "email")),
	("Bed", "Scout", ("read",)),
	("Bed", "Scouting & Crop Protection User", ("select", "read", "write", "create", "report", "export", "import",
		"share", "email")),
	# the agriculture user reads the units and cut stages its plans name
	*[(dt, AGRI_USER, READ) for dt in ("Greenhouse", "Bed", "Cut Stage")],
	# the plan approvers read what they approve (Overview, Greenhouses/Blocks, Crop Cycles, Farm Map)
	*[(dt, role, READ) for dt in FIELD for role in APPROVERS],
	# the Production roles read the rose / flower doctypes the beds sections show
	*[(dt, role, READ) for dt in ROSE for role in PRODUCTION],
	# the agriculture roles read the Production setup the flower pages are scoped by
	*[(dt, role, READ) for dt in ("Production Section", "Production Variety", "Production Protocol")
		for role in (AGRI_USER, *APPROVERS)],
]


def _exists(doctype, role):
	return frappe.db.exists("DocType", doctype) and frappe.db.exists("Role", role)


def grant(doctype: str, role: str, ptypes, permlevel: int = 0) -> bool:
	"""Switch on `ptypes` for role on doctype (permlevel, not if_owner), adding the row if missing. Returns True
	when something changed."""
	if not _exists(doctype, role):
		return False
	table = "Custom DocPerm" if frappe.db.exists("Custom DocPerm", {"parent": doctype}) else "DocPerm"
	key = {"parent": doctype, "role": role, "permlevel": permlevel, "if_owner": 0}
	ptypes = [p for p in ptypes if p in PTYPES]
	name = frappe.db.get_value(table, key)
	if name:
		row = frappe.db.get_value(table, name, ptypes, as_dict=True)
		missing = {p: 1 for p in ptypes if not row.get(p)}
		if missing:
			frappe.db.set_value(table, name, missing, update_modified=False)
	else:
		missing = dict.fromkeys(ptypes, 1)
		idx = (frappe.db.sql(f"select max(idx) from `tab{table}` where parent=%s", doctype)[0][0] or 0) + 1
		frappe.get_doc({"doctype": table, "parent": doctype, "parenttype": "DocType", "parentfield": "permissions",
			"idx": idx, **key, **missing}).db_insert()
	if missing:
		frappe.clear_cache(doctype=doctype)
	return bool(missing)


def ensure_all() -> list[tuple]:
	"""Every GRANTS row, additively. Returns the (doctype, role) pairs that changed."""
	return [(dt, role) for dt, role, ptypes in GRANTS if grant(dt, role, ptypes)]


def snapshot(doctypes) -> dict:
	"""The site's standard DocPerm rows of the doctypes that already exist (before install-app resets them).
	A doctype with Custom DocPerm rows is left out: those rows decide its access and the import keeps them."""
	out = {}
	for dt in doctypes:
		if frappe.db.exists("DocType", dt) and not frappe.db.exists("Custom DocPerm", {"parent": dt}):
			out[dt] = frappe.get_all("DocPerm", filters={"parent": dt, "if_owner": 0},
				fields=["role", "permlevel", *PTYPES])
	return out


def restore(saved: dict) -> int:
	"""Grant back every snapshot row the import dropped or narrowed. Additive. Returns how many changed."""
	changed = 0
	for dt, rows in (saved or {}).items():
		for row in rows:
			changed += grant(dt, row.role, [p for p in PTYPES if row.get(p)], permlevel=row.permlevel or 0)
	return changed
