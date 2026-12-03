"""Labour settings (Upande Production Settings, section "Labour") and the Work Management switch. Pay and rates
are not kept here: Work Management holds them."""

import frappe

DEFAULTS = {
	"labour_mode": "Automatic",
	"duplicate_rule": "Block",
	"multiple_jobs_per_day": "Warn",
	"attendance_required": 0,
	"attendance_source": "Production",
	"max_backdate_days": 0,
}

OPTIONS = {
	"labour_mode": ("Automatic", "Built-in only"),
	"duplicate_rule": ("Block", "Warn", "Off"),
	"multiple_jobs_per_day": ("Allow", "Warn", "Block"),
	"attendance_source": ("Production", "HRMS Attendance", "Both"),
}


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


def wm_active() -> bool:
	"""True only when the Work Management app is installed and the mode is Automatic."""
	return wm_installed() and setting("labour_mode") == "Automatic"
