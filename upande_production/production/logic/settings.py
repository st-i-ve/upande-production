import frappe


def get_company() -> str | None:
	company = frappe.db.get_single_value("Upande Production Settings", "company")
	if company:
		return company
	company = frappe.defaults.get_global_default("company")
	if company:
		return company
	companies = frappe.get_all("Company", pluck="name", limit=2)
	return companies[0] if len(companies) == 1 else (companies[0] if companies else None)


def get_tolerance_days() -> int:
	val = frappe.db.get_single_value("Upande Production Settings", "late_tolerance_days")
	return 1 if val is None or val == "" else int(val)


ASSISTANT_ROLE = "Production Assistant Manager"
PAY_ROLES = {"Production Manager", "Production Supervisor", "System Manager", "Avocado Production Manager", ASSISTANT_ROLE}


def can_see_pay() -> bool:
	"""True for Administrator and the pay roles; Production Viewer and others never see money figures (costs).
	Production keeps no labour rates or pay at all: Work Management does."""
	return frappe.session.user == "Administrator" or bool(PAY_ROLES & set(frappe.get_roles()))


def get_stale_days() -> int:
	val = frappe.db.get_single_value("Upande Production Settings", "approval_stale_days")
	return int(val or 0) or 2  # unset (or 0) means the default of 2 days


MANAGE_ROLES = {"Production Manager", "System Manager", "Avocado Production Manager"}
SUPERVISE_ROLES = {"Production Supervisor"} | MANAGE_ROLES
RESCHEDULE_ROLES = {"Production Plan Editor", ASSISTANT_ROLE} | MANAGE_ROLES


def is_manager() -> bool:
	return frappe.session.user == "Administrator" or bool(MANAGE_ROLES & set(frappe.get_roles()))


def is_manager_user(user) -> bool:
	"""True for Administrator and any user holding a manage role (not only the session user)."""
	return user == "Administrator" or bool(MANAGE_ROLES & set(frappe.get_roles(user)))


def assistant_step_on() -> bool:
	"""Always on (the setting was dropped 2026-11-26); kept so callers stay valid."""
	return True


def is_assistant_manager(user=None) -> bool:
	"""Holds the assistant manager role, is enabled, and is not a manager."""
	user = user or frappe.session.user
	if not user or user in ("Administrator", "Guest") or is_manager_user(user):
		return False
	if not frappe.db.get_value("User", user, "enabled"):
		return False
	return ASSISTANT_ROLE in frappe.get_roles(user)


def can_reschedule() -> bool:
	"""May change a planned task's date, postpone it or delete it: managers and the Production Plan Editor role."""
	return frappe.session.user == "Administrator" or bool(RESCHEDULE_ROLES & set(frappe.get_roles()))


def is_supervisor() -> bool:
	return frappe.session.user == "Administrator" or bool(SUPERVISE_ROLES & set(frappe.get_roles()))


SETTINGS = "Upande Production Settings"
ROLE_SECTION = "Production Role Section"
# Roles that always see every section, whatever the role table says.
UNLIMITED_ROLES = {"System Manager", "Production Manager", "Production Supervisor", "Production Viewer"}


def role_sections() -> dict[str, set]:
	"""{role: {section, ...}} from Upande Production Settings, "Sections a role may see"."""
	if not frappe.db.table_exists(ROLE_SECTION):
		return {}
	out = {}
	for r in frappe.get_all(ROLE_SECTION, filters={"parenttype": SETTINGS, "parent": SETTINGS, "parentfield": "role_sections"},
			fields=["role", "section"], limit_page_length=0):
		if r.role and r.section:
			out.setdefault(r.role, set()).add(r.section)
	return out


def limited_sections(user=None):
	"""None when the user sees every section; else the set of sections (Production Section names) they may see.

	A user is limited when they hold a role listed in "Sections a role may see" and no role that always sees every
	section; they then see the sections listed for each of their listed roles. Administrator is never limited.
	"""
	user = user or frappe.session.user
	if user == "Administrator":
		return None
	roles = set(frappe.get_roles(user))
	if roles & UNLIMITED_ROLES:
		return None
	mapping = role_sections()
	held = [r for r in roles if r in mapping]
	if not held:
		return None
	return set().union(*(mapping[r] for r in held))


def crop_allowed(crop) -> bool:
	"""False when the user is limited to some sections and `crop` (a Production Section name) is not one of them."""
	only = limited_sections()
	if only is None or not crop:
		return True
	return crop in only
