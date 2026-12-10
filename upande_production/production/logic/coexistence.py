"""Coexistence: production installed beside upande_agriculture and upande_summer_flowers, before it takes over.

Margin Par runs the two old apps for a while after production is installed. Both ship doctypes production ships too
(Crop Cycle, Crop Protocol, Planting Calendar, Greenhouse, Production Plan Form ... 50 of them), hook the same
doctypes and override the same controllers. Until the take-over (production/logic/takeover.py) the old apps keep
owning all of that and production stays out of their way. The DocType rows' `module` is the switch: the take-over
moves it to production's module, and from then on production runs.

    legacy_apps()   the old apps installed on this site
    legacy_owned()  the doctypes production ships that an old app's module still owns
    coexisting()    an old app is installed and still owns at least one of them: production yields

coexisting() costs one query a request (cached on frappe.local, clear() drops it) and none on a site without the old
apps (Mutara, Kaitet once moved). What yields while coexisting:

* the JSON sync, fixtures and customisation files (coexistence_sync.py): production never imports over a record an
  old app owns, and the old apps never import over one production owns after the take-over;
* the controller overrides of Bed and Crop Cycle (coexistence_classes.py): Frappe gets the class it would pick without
  production;
* production's doc_events on the shared doctypes and its nightly plan-task rollup (guard(), coexistence_hooks.py);
* the old apps' whitelisted paths production answers (legacy_paths.py): they go to the old app's own function;
* production's desk scripts on Crop Protocol / Crop Cycle / Block and the summer flower desk helpers
  (frappe.boot.upande_production_coexisting, set by boot_session);
* install: the take-over patches, the script removal and the data patches that write to the old records
  (install.py DEFERRED_PATCHES), the shared custom fields, workflows and form tours on the old doctypes.
"""

import functools

import frappe

APP = "upande_production"
LEGACY_APPS = ("upande_agriculture", "upande_summer_flowers")
# Their modules, also when a site has lost the Module Def row (the take-over patches name the same ones).
LEGACY_MODULE_APPS = {"Upande Agriculture": "upande_agriculture", "Summer Flowers": "upande_summer_flowers"}
_KEY = "upande_production_coexistence"


# ------------------------------------------------------------------ pure


def is_coexisting(installed_legacy, legacy_owned) -> bool:
	"""Production yields while an old app is installed AND still owns a doctype production ships."""
	return bool(installed_legacy) and bool(legacy_owned)


def module_app(module, module_defs: dict) -> str | None:
	"""The app a module belongs to: its Module Def, else the old apps' fixed modules."""
	if not module:
		return None
	return module_defs.get(module) or LEGACY_MODULE_APPS.get(module)


# ------------------------------------------------------------------ site


def _cache() -> dict:
	cache = getattr(frappe.local, _KEY, None)
	if cache is None:
		cache = {}
		setattr(frappe.local, _KEY, cache)
	return cache


def clear():
	"""Forget this request's answers (after a take-over, in tests)."""
	if getattr(frappe.local, _KEY, None) is not None:
		setattr(frappe.local, _KEY, None)


def _cached(key, compute):
	cache = _cache()
	if key not in cache:
		cache[key] = compute()
	return cache[key]


def legacy_apps() -> tuple[str, ...]:
	"""The old apps installed on this site, in install order."""
	installed = frappe.get_installed_apps()
	return tuple(app for app in installed if app in LEGACY_APPS)


@functools.lru_cache(maxsize=1)
def shipped_doctypes() -> tuple[str, ...]:
	"""Every DocType production ships (its own files; static for the process)."""
	from upande_production.production.setup import ownership

	return tuple(sorted(ownership.shipped_in(ownership.APP_PATH, kinds=("DocType",))["DocType"]))


def module_defs() -> dict:
	"""{module: app} from Module Def (cached for the request)."""
	return _cached("module_defs", lambda: dict(frappe.get_all("Module Def", fields=["name", "app_name"], as_list=True)))


def legacy_modules(apps=None) -> list[str]:
	apps = set(apps if apps is not None else legacy_apps())
	defs = module_defs()
	mods = {m for m, a in defs.items() if a in apps}
	mods |= {m for m, a in LEGACY_MODULE_APPS.items() if a in apps}
	return sorted(mods)


def legacy_owned() -> list[str]:
	"""The doctypes production ships whose DocType row an installed old app's module still owns."""

	def compute():
		apps = legacy_apps()
		if not apps:
			return []
		return frappe.get_all("DocType", filters={"name": ("in", shipped_doctypes()),
			"module": ("in", legacy_modules(apps))}, pluck="name", order_by="name")

	return _cached("legacy_owned", compute)


def legacy_owns(doctype: str) -> bool:
	"""True while an old app owns this doctype (it ships the definition and runs its controller)."""
	return doctype in set(legacy_owned())


def coexisting() -> bool:
	"""True while production yields to upande_agriculture / upande_summer_flowers (see the module)."""
	return _cached("coexisting", lambda: is_coexisting(legacy_apps(), legacy_owned() if legacy_apps() else []))


def guard(path: str):
	"""A hook handler that runs `path` unless coexisting. For doc_events, scheduler and migrate hooks."""

	def handler(*args, **kwargs):
		if coexisting():
			return None
		return frappe.get_attr(path)(*args, **kwargs)

	handler.__name__ = handler.__qualname__ = path.rsplit(".", 1)[-1]
	handler.__doc__ = f"{path}, skipped while coexisting with the old apps (production/logic/coexistence.py)."
	handler.guarded = path
	return handler


def held_back(patch: str) -> bool:
	"""For a patch that writes to the old apps' records or ownership: True (and say so) while coexisting. The
	take-over runs it (production/logic/takeover.py)."""
	if not coexisting():
		return False
	print(f"{patch}: held back while upande_production coexists with {', '.join(legacy_apps())}; the take-over runs it")
	return True


def summer_flowers_api_root() -> str:
	"""Where production's copies of the summer flower www pages (/crop-cycles, /summer-flowers-overview) send their
	calls. They shadow upande_summer_flowers' own pages (the last installed app's www wins), so while coexisting
	they call that app's functions, as its own pages would."""
	if coexisting() and "upande_summer_flowers" in legacy_apps():
		return "upande_summer_flowers.summer_flowers"
	return "upande_production.summer_flowers"


def boot_session(bootinfo):
	"""frappe.boot.upande_production_coexisting: production's desk scripts on the shared doctypes stay quiet."""
	try:
		bootinfo.upande_production_coexisting = 1 if coexisting() else 0
	except Exception:
		bootinfo.upande_production_coexisting = 0


def refuse_while_coexisting(doctype: str | None = None):
	"""Stop a production write path on a record an old app still owns."""
	if coexisting() and (doctype is None or legacy_owns(doctype)):
		frappe.throw(
			frappe._("{0} still belongs to the old app on this site. Use the old app's screens until production "
				"takes over (Upande Production Settings > Take over from the old apps).").format(doctype or "This"),
			title=frappe._("Not yet taken over"),
		)


@frappe.whitelist()
def status() -> dict:
	"""What the take-over would change: the old apps installed, the doctypes they still own, coexisting or not."""
	frappe.only_for("System Manager")
	owned = legacy_owned()
	return {
		"legacy_apps": list(legacy_apps()),
		"legacy_owned": owned,
		"coexisting": coexisting(),
		"taken_over_on": frappe.db.get_default("upande_production_taken_over_on"),
		# set without taken_over_on: a take-over stopped after moving the ownership (run it again, or migrate)
		"take_over_started_on": frappe.db.get_default("upande_production_take_over_started_on"),
	}
