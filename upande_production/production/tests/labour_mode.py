"""Test helper: run a test class with labour Built-in.

Labour is Built-in unless a manager connected Work Management (production/logic/labour.py). A site under test may
be connected; classes that test production's own labour flow - plans, tick-offs, approvals, attendance - switch to
Built-in for their run and put the mode back after. Both writes are committed: the API envelope rolls back on an
error, which would otherwise undo the switch mid-class.
"""

import frappe

BUILTIN = "Built-in"


def set_labour_mode(mode):
	frappe.db.set_single_value("Upande Production Settings", "labour_mode", mode)
	frappe.clear_document_cache("Upande Production Settings", "Upande Production Settings")
	frappe.db.commit()


def restore_labour_mode(mode):
	"""Class cleanup. unittest runs it before IntegrationTestCase's own rollback cleanup, so roll back first:
	committing the restore must not commit the fixtures a class leaves to that rollback."""
	frappe.db.rollback()
	set_labour_mode(mode)


_ORIGINAL = []


def current_labour_mode():
	"""The site's own mode, read once per test process: the runner does not always restore one class before
	the next one starts, so "the mode right now" can be another class's switch."""
	if not _ORIGINAL:
		_ORIGINAL.append(frappe.db.get_single_value("Upande Production Settings", "labour_mode", cache=False) or BUILTIN)
	return _ORIGINAL[0]


def use_builtin_labour(cls):
	"""Call from setUpClass (after super().setUpClass(), which has just committed)."""
	original = current_labour_mode()
	set_labour_mode(BUILTIN)
	cls.addClassCleanup(restore_labour_mode, original)
