"""Test helper: a fake post-harvest app (logic/post_harvest.py), without installing one.

`use_post_harvest(cls)` (from setUpClass) or `with post_harvest_app():` makes production see a post-harvest app whose
bridge is this module: it offers no handlers, so production's built-in scan flow runs, as it does for the current
phone app once a real post-harvest app is installed. `OWNER` is a bridge that takes scan_crate over and records the
packhouse-linking calls in EVENTS.
"""

from contextlib import contextmanager
from types import SimpleNamespace
from unittest import mock

from upande_production.production.logic import post_harvest

PATH = __name__
OWNER_PATH = f"{__name__}.OWNER"
EVENTS: list = []


def _own_scan(**kw):
	return {"crate_id": kw.get("crate_id"), "status": "Filling", "from_post_harvest": True}


def _on(event):
	def fn(batch):
		EVENTS.append((event, batch.name))

	return fn


OWNER = SimpleNamespace(scan_crate=_own_scan, on_harvest_batch_submit=_on("submit"),
	on_harvest_batch_cancel=_on("cancel"), getBucketStatus=lambda: {"bucket": "from post-harvest"})


def _patcher(path=PATH):
	return mock.patch.object(post_harvest, "_paths", return_value=[path])


@contextmanager
def post_harvest_app(path=PATH):
	with _patcher(path):
		yield


@contextmanager
def no_post_harvest_app():
	with mock.patch.object(post_harvest, "_paths", return_value=[]):
		yield


def use_post_harvest(cls, path=PATH):
	"""Call from setUpClass: the whole class runs with a post-harvest app."""
	p = _patcher(path)
	p.start()
	cls.addClassCleanup(p.stop)
