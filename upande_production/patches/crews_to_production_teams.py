"""Casual Labourer.crew was free text ("Weeding"); crews are Production Teams now and membership lives on the team.

Each distinct crew text becomes a Production Team of that name (made when missing) and every labourer with that
text joins it. The old column is left in the table (Frappe does not drop it) but nothing reads it any more.
Idempotent: a labourer already in the team is not added twice. A no-op on a fresh site.
"""

import frappe

TEAM = "Production Team"


def execute():
	if not frappe.db.has_column("Casual Labourer", "crew") or not frappe.db.table_exists(TEAM):
		return
	rows = frappe.db.sql("""select name, trim(crew) from `tabCasual Labourer` where ifnull(trim(crew), '') != ''""")
	by_crew: dict[str, list[str]] = {}
	for emp, crew in rows:
		by_crew.setdefault(crew[:140], []).append(emp)
	for crew, emps in by_crew.items():
		doc = frappe.get_doc(TEAM, crew) if frappe.db.exists(TEAM, crew) else frappe.new_doc(TEAM)
		if doc.is_new():
			doc.team_name = crew
			doc.enabled = 1
		have = {m.employee for m in doc.get("members") or []}
		for e in emps:
			if e not in have and frappe.db.exists("Employee", e):
				doc.append("members", {"employee": e})
		doc.flags.ignore_permissions = True
		doc.save() if not doc.is_new() else doc.insert()
		print(f"Production Team {crew}: {len(doc.members)} members")
