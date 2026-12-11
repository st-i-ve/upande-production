"""Production Teams: named groups of workers picked together when recording who did a task.

A team may be narrowed to a farm and a crop group (blank = every one). Membership lives only on the team, so a
person's teams are read from there; one person may be in several teams.
"""

import frappe
from frappe import _
from frappe.utils import cint

TEAM = "Production Team"
MEMBER = "Production Team Member"
FIELDS = ["name", "team_name", "enabled", "farm", "crop", "team_leader", "team_leader_name"]


def _clean(v):
	return (v or "").strip() or None


def teams_of(employees=None) -> dict[str, list[str]]:
	"""{employee: [team names, sorted]} over enabled teams; `employees` narrows the lookup."""
	filters = {"parenttype": TEAM}
	if employees is not None:
		filters["employee"] = ("in", list(employees) or [""])
	enabled = set(frappe.get_all(TEAM, filters={"enabled": 1}, pluck="name"))
	out: dict[str, list[str]] = {}
	for r in frappe.get_all(MEMBER, filters=filters, fields=["parent", "employee"]):
		if r.parent in enabled:
			out.setdefault(r.employee, []).append(r.parent)
	return {e: sorted(set(t)) for e, t in out.items()}


def matches(team, crop=None, farm=None) -> bool:
	"""A team serves `crop` / `farm` when it is not narrowed to another one. Pure."""
	if crop and team.get("crop") and team.get("crop") != crop:
		return False
	if farm and team.get("farm") and team.get("farm") != farm:
		return False
	return True


def list_teams(crop=None, farm=None, include_disabled=False, search="") -> list[dict]:
	"""Teams (enabled ones unless `include_disabled`) serving `crop` and `farm`, each with its `members`
	[{employee, employee_name, image, active}] where `active` says the person is an active Employee."""
	filters = {} if cint(include_disabled) else {"enabled": 1}
	teams = [t for t in frappe.get_all(TEAM, filters=filters, fields=FIELDS, order_by="team_name asc")
		if matches(t, crop, farm)]
	if search:
		s = search.lower()
		teams = [t for t in teams if s in (t.team_name or "").lower() or s in (t.team_leader_name or "").lower()]
	rows = frappe.get_all(MEMBER, filters={"parenttype": TEAM, "parent": ("in", [t.name for t in teams] or [""])},
		fields=["parent", "employee", "employee_name", "idx"], order_by="idx asc")
	emps = list({r.employee for r in rows})
	info = {e.name: e for e in frappe.get_all("Employee", filters={"name": ("in", emps or [""])},
		fields=["name", "employee_name", "image", "status"])}
	by_team: dict[str, list] = {}
	for r in rows:
		e = info.get(r.employee) or {}
		by_team.setdefault(r.parent, []).append({
			"employee": r.employee, "employee_name": e.get("employee_name") or r.employee_name,
			"image": e.get("image"), "active": e.get("status") == "Active",
		})
	for t in teams:
		t["enabled"] = bool(t.enabled)
		t["members"] = by_team.get(t.name, [])
		t["member_count"] = len(t["members"])
	return teams


def save_team(name=None, team_name=None, enabled=1, farm=None, crop=None, team_leader=None, members=None) -> dict:
	"""Create (no `name`) or update a team; `members` is a list of employee ids and replaces the list.
	Renaming a team renames the record."""
	team_name = _clean(team_name)
	if not team_name:
		frappe.throw(_("Give the team a name."), frappe.ValidationError)
	if name:
		doc = frappe.get_doc(TEAM, name)
		if team_name != doc.name:
			if frappe.db.exists(TEAM, team_name):
				frappe.throw(_("There is already a team called {0}.").format(team_name), frappe.ValidationError)
			frappe.rename_doc(TEAM, doc.name, team_name, force=True)
			doc = frappe.get_doc(TEAM, team_name)
	else:
		if frappe.db.exists(TEAM, team_name):
			frappe.throw(_("There is already a team called {0}.").format(team_name), frappe.ValidationError)
		doc = frappe.new_doc(TEAM)
	doc.team_name = team_name
	doc.enabled = cint(enabled)
	doc.farm = _clean(farm)
	doc.crop = _clean(crop)
	doc.team_leader = _clean(team_leader)
	if members is not None:
		doc.set("members", [])
		for emp in dict.fromkeys(m for m in members if m):
			doc.append("members", {"employee": emp})
	doc.save()
	return {"name": doc.name}


def delete_team(name) -> dict:
	frappe.delete_doc(TEAM, name)
	return {"deleted": name}


def add_members(team, employees) -> int:
	"""Append `employees` not already in `team`; returns how many were added."""
	doc = frappe.get_doc(TEAM, team)
	have = {m.employee for m in doc.members}
	new = [e for e in dict.fromkeys(employees or []) if e and e not in have]
	for e in new:
		doc.append("members", {"employee": e})
	if new:
		doc.save()
	return len(new)


def set_teams_of(employee, teams) -> None:
	"""Make `employee` a member of exactly `teams` (disabled teams are left alone)."""
	want = set(t for t in teams or [] if t)
	for t in want:
		if not frappe.db.exists(TEAM, t):
			frappe.throw(_("No production team {0}.").format(t), frappe.ValidationError)
	current = set(teams_of([employee]).get(employee, []))
	for t in want - current:
		add_members(t, [employee])
	for t in current - want:
		doc = frappe.get_doc(TEAM, t)
		doc.set("members", [m for m in doc.members if m.employee != employee])
		doc.save()


def label_of(employees) -> dict[str, str]:
	"""{employee: "Team A, Team B"} for display where a single text is shown."""
	return {e: ", ".join(t) for e, t in teams_of(employees).items()}


def attach(rows, key="employee") -> list:
	"""Set `teams` (list) and `crew` (joined text, the old display key) on each row from team membership."""
	by = teams_of([r[key] for r in rows if r.get(key)])
	for r in rows:
		t = by.get(r.get(key), [])
		r["teams"] = t
		r["crew"] = ", ".join(t) or None
	return rows
