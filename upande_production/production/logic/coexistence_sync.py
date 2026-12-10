"""Keep production's files and the old apps' files from importing over each other's records.

The problem: `bench migrate` syncs every installed app's JSON in install order (frappe.model.sync.sync_all), then
every app's fixtures and customisation files. A DocType is re-imported whenever its stored `migration_hash` differs
from the file's (frappe.modules.import_file.import_file_by_path), whatever the `modified` dates say. Two apps shipping
"Crop Cycle" therefore both import it on every migrate, the last one (production) wins, the DocType row's module
flips to production's, the old app's fields that production lacks drop out of the form (live Crop Protocol Way's
field_establishment_pct, losses_break ...), and the next migrate starts over. Customisation files are worse:
production's crop_cycle.json / crop_protocol.json would rewrite the 89 and 141 live custom fields and their
property setters, and the fixtures would overwrite the roles and the navigation blocks.

Frappe has no hook to veto one file. What was considered:

* `modified` older than live: does not work, a DocType with a stored hash is imported on any hash difference.
* moving production's copies out of the module folders and importing them from code: frappe's orphan clean-up
  and developer-mode exports expect the files where they are, and every other site (Mutara) would change too.
* re-importing the old definition after production's sync (record / restore): the old table goes through
  production's definition in between (column type changes are real ALTERs) and every migrate churns.

So the sync is guarded at the one function every path goes through, `import_file_by_path` (the doctype sync, the
fixtures, reload_doc, dashboards, desktop icons), plus `sync_customizations_for_doctype` for the customisation files.
production's before_install and before_migrate install the guard (install()), in the bench process that runs the
install or migrate: it works the same on Frappe Cloud, where the dashboard runs those commands, and it is a no-op
where neither old app is installed. The rule, from the records' `module` (or `app`), never from file dates:

1. a production file never overwrites a record another installed app owns (old apps, upande_propagation ...);
2. an old app's file never overwrites a record production owns (after the take-over, until the old app is gone);
3. while coexisting, production's fixtures only add: a fixture record that exists is left as it is (roles, the
   navigation blocks, workflow states), unless production owns it;
4. while coexisting, production's customisation file for a doctype an old app owns or customises is skipped; after
   the take-over an old app's customisation file for a doctype production customises is skipped (it would move the
   taken-over custom fields back into the old app's module, where its uninstall deletes them);
5. after the take-over an old app's file never brings back a record production retired (RETIRED: Field Activity,
   merged into Field Operation, its DocType row deleted; upande_summer_flowers still ships it, and its sync would
   make it again in module Summer Flowers on every migrate until the app is gone).

A skipped file or record is printed, so the migrate log says what was left alone.
"""

import os

import frappe

from upande_production.production.logic import coexistence

APP = coexistence.APP
_MARK = "_upande_production_coexistence_guard"
# Where frappe holds a reference to import_file_by_path (each imported the name itself).
IMPORT_NAMESPACES = (
	"frappe.modules.import_file",
	"frappe.model.sync",
	"frappe.core.doctype.data_import.data_import",
	"frappe.utils.dashboard",
	"frappe.desk.doctype.desktop_icon.desktop_icon",
	"frappe.core.doctype.package_import.package_import",
)
# Records the take-over retires that an old app still ships: {(doctype, name): what became of it}.
RETIRED = {("DocType", "Field Activity"): "merged into Field Operation"}
_originals: dict = {}
_skip_docs: set = set()  # (doctype, name) the current mixed file must leave alone


# ------------------------------------------------------------------ pure


def decide_doc(file_app, owner, exists, coexisting, legacy, in_fixtures, app=APP, retired=None) -> str | None:
	"""Why a record from `file_app`'s file must not be imported, or None to import it.

	owner: the app the existing record belongs to (by its module, else its `app`), None when it says none;
	exists: the record is in the database; legacy: the old apps installed; retired: RETIRED's word for it, if any."""
	if retired and file_app in legacy and not coexisting:
		return f"retired by {app}: {retired}"
	if not exists or not file_app:
		return None
	if file_app == app and owner and owner != app:
		return f"owned by {owner}"
	if file_app in legacy and owner == app:
		return f"taken over by {app}"
	if file_app == app and coexisting and in_fixtures and owner != app:
		return "fixtures only add while coexisting"
	return None


def decide_customization(file_app, doctype, coexisting, legacy, owner, legacy_customised, production_customised,
		app=APP) -> str | None:
	"""Why `file_app`'s customisation file for `doctype` must not be synced, or None to sync it."""
	if file_app == app and coexisting and (owner in legacy or doctype in legacy_customised):
		return "an old app owns or customises it"
	if file_app in legacy and not coexisting and doctype in production_customised:
		return f"taken over by {app}"
	return None


def app_of_path(path, app_paths: dict) -> str | None:
	"""The app whose folder holds `path` ({app: its python package folder})."""
	real = os.path.realpath(path or "")
	for app, root in app_paths.items():
		if real == root or real.startswith(root + os.sep):
			return app
	return None


# ------------------------------------------------------------------ site


def _app_paths() -> dict:
	out = {}
	for app in (APP, *coexistence.legacy_apps()):
		try:
			out[app] = os.path.realpath(frappe.get_app_path(app))
		except Exception:
			continue
	return out


def owner_of(doctype, name) -> tuple[bool, str | None]:
	"""(exists, owning app) of one record: its module's app, else its `app` field."""
	try:
		if not doctype or not name or not frappe.db.table_exists(doctype):
			return False, None
		cols = [c for c in ("module", "app") if frappe.db.has_column(doctype, c)]
		if not cols:
			return bool(frappe.db.exists(doctype, name)), None
		row = frappe.db.get_value(doctype, name, cols, as_dict=True)
	except Exception:
		return False, None
	if not row:
		return False, None
	if row.get("module"):
		return True, coexistence.module_app(row.module, coexistence.module_defs())
	return True, row.get("app") or None


def _decide(path, docs) -> dict:
	"""{(doctype, name): reason} for the records of `path` that must be left alone."""
	legacy = coexistence.legacy_apps()
	if not legacy:
		return {}
	file_app = app_of_path(path, _app_paths())
	if file_app != APP and file_app not in legacy:
		return {}
	coexisting = coexistence.coexisting()
	in_fixtures = bool(frappe.flags.in_fixtures)
	out = {}
	for doc in docs:
		if not isinstance(doc, dict) or not doc.get("doctype") or not doc.get("name"):
			continue
		exists, owner = owner_of(doc["doctype"], doc["name"])
		reason = decide_doc(file_app, owner, exists, coexisting, legacy, in_fixtures,
			retired=RETIRED.get((doc["doctype"], doc["name"])))
		if reason:
			out[(doc["doctype"], doc["name"])] = reason
	return out


def _say(what, reasons):
	for (dt, name), reason in reasons.items():
		print(f"upande_production coexistence: {what} {dt} {name!r} left alone ({reason})")


def guarded_import_file_by_path(path, *args, **kwargs):
	original = _originals["import_file_by_path"]
	try:
		from frappe.modules.import_file import read_doc_from_file

		docs = read_doc_from_file(path)
	except Exception:
		return original(path, *args, **kwargs)
	docs = docs if isinstance(docs, list) else [docs]
	skip = _decide(path, docs)
	if not skip:
		return original(path, *args, **kwargs)
	_say("import of", skip)
	if len(skip) >= len([d for d in docs if isinstance(d, dict)]):
		return False
	# a file of several records (a fixture): import the others
	_skip_docs.update(skip)
	try:
		return original(path, *args, **kwargs)
	finally:
		_skip_docs.difference_update(skip)


def guarded_import_doc(docdict, *args, **kwargs):
	if (docdict.get("doctype"), docdict.get("name")) in _skip_docs:
		# import_file_by_path stamps the file's `modified` on the record after import_doc: not on one left alone
		docdict.pop("modified", None)
		return None
	return _originals["import_doc"](docdict, *args, **kwargs)


def _customised_by(apps, doctype) -> bool:
	"""Does any of `apps` ship a customisation file for `doctype`?"""
	fname = frappe.scrub(doctype) + ".json"
	for app in apps:
		try:
			for module in frappe.local.app_modules.get(app) or []:
				if os.path.exists(frappe.get_app_path(app, module, "custom", fname)):
					return True
		except Exception:
			continue
	return False


def guarded_sync_customizations_for_doctype(data, folder, filename=""):
	original = _originals["sync_customizations_for_doctype"]
	legacy = coexistence.legacy_apps()
	doctype = (data or {}).get("doctype")
	file_app = app_of_path(folder, _app_paths()) if legacy and doctype else None
	if file_app == APP or file_app in legacy:
		_exists, owner = owner_of("DocType", doctype)
		reason = decide_customization(file_app, doctype, coexistence.coexisting(), legacy, owner,
			{doctype} if _customised_by(legacy, doctype) else set(),
			{doctype} if _customised_by([APP], doctype) else set())
		if reason:
			_say("customisation", {("Customize Form", doctype): f"{file_app}'s file: {reason}"})
			return None
	return original(data, folder, filename)


def installed() -> bool:
	"""Is the guard in place in this process?"""
	import frappe.modules.import_file as import_file

	return bool(getattr(import_file, _MARK, False))


def install():
	"""Put the guard in place for this process (before_install, before_migrate). Idempotent; a no-op where neither
	old app is installed."""
	if not coexistence.legacy_apps():
		return False
	import importlib

	import frappe.modules.import_file as import_file
	import frappe.modules.utils as module_utils

	coexistence.clear()
	if getattr(import_file, _MARK, False):
		return True
	_originals["import_file_by_path"] = import_file.import_file_by_path
	_originals["import_doc"] = import_file.import_doc
	_originals["sync_customizations_for_doctype"] = module_utils.sync_customizations_for_doctype
	for name in IMPORT_NAMESPACES:
		try:
			module = importlib.import_module(name)
		except Exception:
			continue
		if getattr(module, "import_file_by_path", None) is _originals["import_file_by_path"]:
			module.import_file_by_path = guarded_import_file_by_path
	import_file.import_doc = guarded_import_doc
	module_utils.sync_customizations_for_doctype = guarded_sync_customizations_for_doctype
	setattr(import_file, _MARK, True)
	return True


def uninstall():
	"""Take the guard out again (tests)."""
	import importlib

	import frappe.modules.import_file as import_file
	import frappe.modules.utils as module_utils

	if not getattr(import_file, _MARK, False):
		return
	for name in IMPORT_NAMESPACES:
		try:
			module = importlib.import_module(name)
		except Exception:
			continue
		if getattr(module, "import_file_by_path", None) is guarded_import_file_by_path:
			module.import_file_by_path = _originals["import_file_by_path"]
	import_file.import_doc = _originals["import_doc"]
	module_utils.sync_customizations_for_doctype = _originals["sync_customizations_for_doctype"]
	setattr(import_file, _MARK, False)
