"""What this app ships, read from its own files: the records a take-over may adopt and nothing else.

`shipped()` walks the app the way frappe's sync does and returns, per record type, {name: module} for the
DocTypes, Reports, Pages and Workspaces under each module folder, the Workspace Sidebars, and the names of the
Custom Fields and Property Setters (crop_production/custom/*.json, the Custom Field fixture and the linked
fields production/setup/shared_fields.py makes) and Custom HTML Blocks (fixture).

Used by the take-over patches (take_over_from_upande_summer_flowers), the ownership tests and
scripts/live_sf_doctype_coverage.py. Pure file reads: no database.
"""

import json
import os

APP = "upande_production"
APP_PATH = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# record type -> the folder name it lives under inside a module (frappe's sync layout)
MODULE_FOLDERS = {"DocType": "doctype", "Report": "report", "Page": "page", "Workspace": "workspace"}


def _load(path):
	try:
		with open(path) as f:
			return json.load(f)
	except (OSError, ValueError):
		return None


def shipped_in(app_path: str, kinds=tuple(MODULE_FOLDERS)) -> dict[str, dict[str, str]]:
	"""{record type: {name: module}} for every <module>/<folder>/<x>/<x>.json under app_path."""
	out = {kind: {} for kind in kinds}
	folders = {MODULE_FOLDERS[k]: k for k in kinds}
	for root, dirs, files in os.walk(app_path):
		dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__", ".git", "public", "frontend")]
		parent = os.path.basename(os.path.dirname(root))
		if parent not in folders:
			continue
		base = os.path.basename(root)
		if base + ".json" not in files:
			continue
		data = _load(os.path.join(root, base + ".json"))
		kind = folders[parent]
		if isinstance(data, dict) and data.get("doctype") == kind and data.get("name"):
			out[kind][data["name"]] = data.get("module")
	return out


def shipped() -> dict[str, dict[str, str]]:
	"""Everything upande_production ships that carries (or can carry) a module, keyed by record type."""
	out = shipped_in(APP_PATH)
	sidebars = os.path.join(APP_PATH, "workspace_sidebar")
	out["Workspace Sidebar"] = {}
	for f in sorted(os.listdir(sidebars)) if os.path.isdir(sidebars) else ():
		data = _load(os.path.join(sidebars, f))
		if isinstance(data, dict) and data.get("name"):
			out["Workspace Sidebar"][data["name"]] = data.get("module")

	fields, setters = {}, {}
	for root, _dirs, files in os.walk(APP_PATH):
		if os.path.basename(root) != "custom":
			continue
		for f in files:
			data = _load(os.path.join(root, f)) if f.endswith(".json") else None
			if not isinstance(data, dict):
				continue
			for cf in data.get("custom_fields") or []:
				fields[cf.get("name") or f"{cf['dt']}-{cf['fieldname']}"] = cf.get("module")
			for ps in data.get("property_setters") or []:
				if ps.get("name"):
					setters[ps["name"]] = ps.get("module")
	fixtures = os.path.join(APP_PATH, "fixtures")
	for cf in _load(os.path.join(fixtures, "custom_field.json")) or []:
		fields.setdefault(cf["name"], cf.get("module"))
	from upande_production.production.setup.shared_fields import LINKED_FIELDS

	for dt, _target, field in LINKED_FIELDS:
		if field.get("module"):
			fields.setdefault(f"{dt}-{field['fieldname']}", field["module"])
	out["Custom Field"], out["Property Setter"] = fields, setters
	out["Custom HTML Block"] = {b["name"]: b.get("module") for b in _load(os.path.join(fixtures, "custom_html_block.json")) or []}
	return out


def modules() -> list[str]:
	with open(os.path.join(APP_PATH, "modules.txt")) as f:
		return [line.strip() for line in f if line.strip()]
