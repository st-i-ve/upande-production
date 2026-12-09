"""Labour settings (Upande Production Settings, section "Labour") and the Work Management connection. Pay and
rates are not kept here: Work Management holds them.

The connection is an explicit opt-in, two states:

    Built-in          the default, and forced whenever Work Management (WM) is not installed or cannot receive
                      tasks: production records labour itself (tick-off crews, Casual Labour Work, attendance,
                      approvals, person-days), on desk, the React pages and the phone app.
    Work Management   chosen by a manager ("Connect"), only when WM is installed and has its inbound module
                      (work_management.inbound). Production sends its plan tasks to WM, tagged as Production,
                      and reads back what WM did with them; labour is recorded in WM (and its app).

When WM is installed but not connected, the labour pages advise connecting it. When WM is not installed nothing
about WM is shown.

Sites from before the opt-in carry "Automatic" or "Built-in only" in the same field; `effective()` reads them
(Automatic counts as connected only where WM can receive tasks) and `settle_legacy()` (after_migrate) rewrites them.
"""

import frappe
from frappe import _

BUILTIN = "Built-in"
CONNECTED = "Work Management"
LEGACY_AUTO = "Automatic"
LEGACY_BUILTIN = "Built-in only"
INBOUND = "work_management.inbound"

MESSAGE = "Labour is recorded in Work Management (and its app)."
ADVICE = "Work Management is installed — connect it so labour runs there."
OLD_WM = ("Work Management is installed but this version cannot receive production's tasks yet. Update it, then "
	"connect it so labour runs there.")

DEFAULTS = {
	"labour_mode": BUILTIN,
	"duplicate_rule": "Block",
	"multiple_jobs_per_day": "Warn",
	"attendance_required": 0,
	"attendance_source": "Production",
	"max_backdate_days": 0,
	"labour_term": "Casual Labourers",
	"labour_term_singular": "",
}

# labour_mode is changed by connect()/disconnect(), not by saving the settings
OPTIONS = {
	"duplicate_rule": ("Block", "Warn", "Off"),
	"multiple_jobs_per_day": ("Allow", "Warn", "Block"),
	"attendance_source": ("Production", "HRMS Attendance", "Both"),
}


class LabourInWorkManagement(frappe.ValidationError):
	"""Production's own labour entry steps aside: labour is recorded in Work Management."""

	labour_in_work_management = True


# -- pure ---------------------------------------------------------------------------------------------------


def effective(mode, installed, inbound) -> str:
	"""The state in force for a stored mode. Pure.

	Connected only when the mode asks for it (or is the legacy Automatic) and WM is installed with its inbound
	module; everything else is Built-in."""
	if mode in (CONNECTED, LEGACY_AUTO) and installed and inbound:
		return CONNECTED
	return BUILTIN


def settled(mode, installed, inbound) -> str:
	"""What a stored mode becomes once legacy values are rewritten (after_migrate). Pure."""
	if mode == LEGACY_AUTO:
		return CONNECTED if installed and inbound else BUILTIN
	if mode in (CONNECTED, BUILTIN):
		return mode
	return BUILTIN


def describe(mode, installed, inbound) -> dict:
	"""Everything the labour pages need to say about the connection (messages untranslated). Pure."""
	state = effective(mode, installed, inbound)
	connected = state == CONNECTED
	out = {
		"mode": state,
		"wm_installed": bool(installed),
		"wm_inbound": bool(installed and inbound),
		"can_connect": bool(installed and inbound) and not connected,
		"connected": connected,
		"advice": bool(installed) and not connected,
		"labour_in_work_management": connected,
		"message": MESSAGE if connected else None,
		"advice_message": None,
	}
	if out["advice"]:
		out["advice_message"] = ADVICE if inbound else OLD_WM
	return out


DEFAULT_TERM = "Casual Labourers"
# known plurals whose singular is not just the plural less its "s"
KNOWN_SINGULARS = {"Casual Labourers": "Casual Labourer", "Value Adders": "Value Adder"}
MAX_TERM = 60


def singular_of(plural) -> str:
	"""A best guess at the singular of the farm's word: "Value Adders" -> "Value Adder", "Daily Casuals" ->
	"Daily Casual", "Casual Labour" (no plural ending) stays as it is. Pure."""
	plural = (plural or "").strip()
	if plural in KNOWN_SINGULARS:
		return KNOWN_SINGULARS[plural]
	low = plural.lower()
	if low.endswith("ies") and len(plural) > 3:
		return plural[:-3] + ("Y" if plural[-3:].isupper() else "y")
	if low.endswith(("ches", "shes", "sses", "xes")):
		return plural[:-2]
	if low.endswith("s") and not low.endswith("ss") and len(plural) > 1:
		return plural[:-1]
	return plural


def term_of(plural, singular=None) -> dict:
	"""{plural, singular}: the farm's word for its casual workers (free text in the settings), the singular
	as keyed or else guessed from the plural; blank means the default. Pure."""
	plural = " ".join((plural or "").split())[:MAX_TERM] or DEFAULT_TERM
	singular = " ".join((singular or "").split())[:MAX_TERM] or singular_of(plural)
	return {"plural": plural, "singular": singular}


def clean_term_values(values: dict) -> dict:
	"""The labour term keys of a settings save, trimmed; a blank plural is refused (blank singular = guess)."""
	out = dict(values)
	if "labour_term" in out:
		plural = " ".join(str(out["labour_term"] or "").split())
		if not plural:
			frappe.throw(_("Say what this farm calls its casual workers."), frappe.ValidationError)
		if len(plural) > MAX_TERM:
			frappe.throw(_("Keep the word under {0} characters.").format(MAX_TERM), frappe.ValidationError)
		out["labour_term"] = plural
	if "labour_term_singular" in out:
		out["labour_term_singular"] = " ".join(str(out["labour_term_singular"] or "").split())[:MAX_TERM]
	return out


# -- site ---------------------------------------------------------------------------------------------------


def term() -> dict:
	"""{plural, singular} as the settings hold them now."""
	get = frappe.db.get_single_value
	return term_of(get("Upande Production Settings", "labour_term"),
		get("Upande Production Settings", "labour_term_singular"))


def labour_settings() -> dict:
	"""Every Labour value, with the documented default where the settings were never keyed in."""
	doc = frappe.get_cached_doc("Upande Production Settings")
	out = {}
	for key, default in DEFAULTS.items():
		val = doc.get(key)
		out[key] = default if val is None or val == "" else val
	out["max_backdate_days"] = int(out["max_backdate_days"] or 0)
	out["attendance_required"] = 1 if int(out["attendance_required"] or 0) else 0
	return out


def setting(key):
	return labour_settings()[key]


def wm_installed() -> bool:
	return "work_management" in frappe.get_installed_apps()


def inbound_available() -> bool:
	"""WM can receive production's tasks: its inbound module imports and has both entry points."""
	if not wm_installed():
		return False
	try:
		mod = frappe.get_module(INBOUND)
	except Exception:
		return False
	return callable(getattr(mod, "receive_tasks", None)) and callable(getattr(mod, "task_status", None))


def stored_mode() -> str:
	return frappe.db.get_single_value("Upande Production Settings", "labour_mode") or BUILTIN


def state() -> dict:
	installed = wm_installed()
	out = describe(stored_mode(), installed, installed and inbound_available())
	for k in ("message", "advice_message"):
		out[k] = _(out[k]) if out[k] else None
	if out["connected"]:
		doc = frappe.get_cached_doc("Upande Production Settings")
		out["connected_on"] = str(doc.get("wm_connected_on") or "") or None
		out["connected_by"] = doc.get("wm_connected_by")
	return out


def connected() -> bool:
	"""Labour runs in Work Management: connected, with WM installed and able to receive tasks."""
	installed = wm_installed()
	return effective(stored_mode(), installed, installed and inbound_available()) == CONNECTED


# kept for callers that still ask the old question
wm_active = connected


def refuse_if_connected(what=None):
	"""Raise LabourInWorkManagement when connected (production's own labour entry steps aside)."""
	if connected():
		msg = _(MESSAGE)
		if what:
			msg = _("{0} is not recorded in production. {1}").format(what, msg)
		raise LabourInWorkManagement(msg)


def _write(values):
	for k, v in values.items():
		frappe.db.set_single_value("Upande Production Settings", k, v)
	frappe.clear_document_cache("Upande Production Settings", "Upande Production Settings")


def connect() -> dict:
	"""Switch labour to Work Management. Refused unless WM is installed with its inbound module."""
	if not wm_installed():
		frappe.throw(_("Work Management is not installed on this site."), frappe.ValidationError)
	if not inbound_available():
		frappe.throw(_("This Work Management version cannot receive production's tasks ({0} is missing). "
			"Update Work Management first.").format(INBOUND), frappe.ValidationError)
	_write({"labour_mode": CONNECTED, "wm_connected_on": frappe.utils.now_datetime(),
		"wm_connected_by": frappe.session.user})
	return state()


def disconnect() -> dict:
	"""Back to built-in labour. What was sent to WM stays there."""
	_write({"labour_mode": BUILTIN, "wm_connected_on": None, "wm_connected_by": None})
	return state()


def settle_legacy():
	"""after_migrate: rewrite a pre-opt-in mode. Automatic stays connected only where WM can receive tasks;
	Built-in only becomes Built-in. Idempotent; logged, never raised."""
	try:
		mode = frappe.db.get_single_value("Upande Production Settings", "labour_mode")
		installed = wm_installed()
		new = settled(mode, installed, installed and inbound_available())
		if new == mode:
			return
		values = {"labour_mode": new}
		if new == CONNECTED:
			values.update(wm_connected_on=frappe.utils.now_datetime(), wm_connected_by="Administrator")
		_write(values)
	except Exception:
		frappe.log_error(title="upande_production: labour connection setup")
