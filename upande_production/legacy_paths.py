"""The old upande_agriculture / upande_summer_flowers whitelisted paths production answers (hooks.LEGACY_PATHS).

The roses phone app, the old desk pages and the old www pages call those paths. hooks.override_whitelisted_methods
sends each one here, to a dispatcher named after it (dots become "__"), which runs:

* while production coexists with the old app (production/logic/coexistence.py): the old app's own function, so the
  old screens keep their own behaviour on the records the old app still owns;
* otherwise (taken over, or the old app is gone): production's function (hooks.LEGACY_PATHS).

The function chosen is checked the way Frappe checks a called method (whitelisted, allowed HTTP method) and called
with the request's arguments (frappe.call drops what it does not take). An old function the old app's code no longer
has falls through to production's.
"""

import frappe

from upande_production import hooks
from upande_production.production.logic import coexistence


def dispatcher_name(old: str) -> str:
	return old.replace(".", "__")


def choose(old: str, target: str, coexisting: bool, old_loadable: bool) -> str:
	"""The path that answers `old` (pure)."""
	return old if coexisting and old_loadable else target


def _loadable(path: str):
	try:
		fn = frappe.get_attr(path)
	except Exception:
		return None
	return fn if callable(fn) else None


def resolve(old: str):
	"""The function that answers the old path now."""
	target = hooks.LEGACY_PATHS[old]
	coexisting = coexistence.coexisting()
	legacy_fn = _loadable(old) if coexisting else None
	if choose(old, target, coexisting, legacy_fn is not None) == old:
		return legacy_fn
	return frappe.get_attr(target)


def _check(fn):
	frappe.is_whitelisted(fn)
	if getattr(frappe.local, "request", None) is not None:
		from frappe.handler import is_valid_http_method

		is_valid_http_method(fn)


def _dispatcher(old: str):
	def dispatch(*args, **kwargs):
		fn = resolve(old)
		_check(fn)
		return frappe.call(fn, *args, **kwargs)

	dispatch.__name__ = dispatch.__qualname__ = dispatcher_name(old)
	dispatch.__module__ = __name__
	dispatch.__doc__ = f"{old}: the old app's function while coexisting, else {hooks.LEGACY_PATHS[old]}."
	return frappe.whitelist()(dispatch)


for _old in hooks.LEGACY_PATHS:
	globals()[dispatcher_name(_old)] = _dispatcher(_old)
del _old
