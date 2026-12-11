"""The controller classes hooks.override_doctype_class names, resolved when Frappe asks for them.

hooks.py is static, and an override registered there always wins over the old app's (production is installed last,
frappe.model.base_document.import_controller takes the last one). While coexisting that is wrong twice over: the
old app's lifecycle would stop running, and Frappe refuses an override that is not a subclass of the class of the
DocType's module. Crop Cycle's module is still "Upande Agriculture" then, and production's class extends its own
Crop Cycle, so every Crop Cycle load would fail with "Invalid Override".

So hooks.py names an attribute of this module, and the module answers when Frappe reads it (PEP 562 __getattr__):

* not coexisting: production's class (summer_flowers/bed.py SummerFlowerBed, summer_flowers/crop_cycle.py
  SummerFlowerCropCycle);
* coexisting: the class Frappe would have picked without production: the last override another app registers
  (upande_summer_flowers' SummerFlowerBed / SummerFlowerCropCycle on Margin Par), else the DocType module's own
  controller.

Frappe caches the class per site and process (frappe.controllers); frappe.clear_cache() drops it, which the
take-over does.
"""

import frappe

from upande_production.production.logic import coexistence

# attribute name -> (doctype, production's class)
CLASSES = {
	"Bed": ("Bed", "upande_production.summer_flowers.bed.SummerFlowerBed"),
	"CropCycle": ("Crop Cycle", "upande_production.summer_flowers.crop_cycle.SummerFlowerCropCycle"),
}
HOOK_PATHS = {doctype: f"{__name__}.{attr}" for attr, (doctype, _path) in CLASSES.items()}


def others_override(doctype: str, overrides: dict, app=coexistence.APP) -> str | None:
	"""The last override of `doctype` another app registers (pure)."""
	paths = [p for p in (overrides or {}).get(doctype) or [] if not p.startswith(app + ".")]
	return paths[-1] if paths else None


def module_class(doctype: str):
	"""The controller of the DocType's module, as Frappe loads it without overrides."""
	from frappe.model.document import Document
	from frappe.modules.utils import load_doctype_module
	from frappe.utils.nestedset import NestedSet

	info = frappe.db.get_value("DocType", doctype, ("module", "custom", "is_tree"), as_dict=True)
	if not info:
		raise ImportError(doctype)
	if info.custom:
		return NestedSet if info.is_tree else Document
	module = load_doctype_module(doctype, info.module)
	return getattr(module, doctype.replace(" ", "").replace("-", ""))


def legacy_class(doctype: str):
	path = others_override(doctype, frappe.get_hooks("override_doctype_class"))
	return frappe.get_attr(path) if path else module_class(doctype)


def resolve(attr: str):
	doctype, path = CLASSES[attr]
	if coexistence.coexisting():
		return legacy_class(doctype)
	return frappe.get_attr(path)


def __getattr__(name):
	if name in CLASSES:
		return resolve(name)
	raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
