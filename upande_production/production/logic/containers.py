"""Harvest containers: what a crop is harvested into (Crate, Bucket, Bunch, Bag ...) and how much one holds.

A crop with the "Harvested in containers" property (Production Field Crop, a sub-crop may override the tick) names
its container, an ERPNext UOM, and the content of one container in the crop's harvest unit (kg, stems, bunches,
heads). No container means the harvest is weighed: a batch then carries the weighed quantity instead of a count.
An Item may override the content (Item production_avg_kg_per_crate, "Content per Harvest Container").

A section still flagged with the legacy "Harvests in Crates" (Production Section) counts as Crate with its Avg Kg
per Crate, so a section without crops keeps harvesting as before.

Nothing here knows a crop by name: the container follows from the crop's property and settings.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

PROPERTY = "harvested_in_containers"
CONTAINER_UOMS = ("Crate", "Bucket", "Bunch", "Bag")
FIELD_CROP = "Production Field Crop"
SECTION = "Production Section"
ITEM_CONTENT = "production_avg_kg_per_crate"


# ---------------------------------------------------------------- pure

def resolve(crop_has: bool, crop_container, crop_content, section_flag: bool, section_content) -> dict:
	"""{harvested, container, content} from a crop's property and settings, else the section's legacy crate flag.
	`container` None with `harvested` is a weighed harvest. Pure."""
	if crop_has:
		return {"harvested": True, "container": (crop_container or None), "content": flt(crop_content) or None}
	if section_flag:
		return {"harvested": True, "container": "Crate", "content": flt(section_content) or None}
	return {"harvested": False, "container": None, "content": None}


def total_qty(containers, content, weighed_qty=None) -> float:
	"""What a harvest posts in the crop's harvest unit: containers x content, or the weighed quantity. Pure."""
	if weighed_qty is not None and not cint(containers):
		return round(flt(weighed_qty), 3)
	return round(cint(containers) * flt(content), 3)


def label(container, n=2) -> str:
	""""crate" / "crates", "bunch" / "bunches"; a weighed harvest is "weighed". Pure."""
	if not container:
		return "weighed"
	word = str(container).strip().lower()
	if n == 1:
		return word
	return word + ("es" if word.endswith(("ch", "sh", "s", "x")) else "s")


# ---------------------------------------------------------------- masters

def ensure_uom(name: str | None) -> str | None:
	"""The UOM `name`, created (whole number) when the site has none."""
	if not name:
		return None
	if not frappe.db.exists("UOM", name):
		frappe.get_doc({"doctype": "UOM", "uom_name": name, "must_be_whole_number": 1}).insert(ignore_permissions=True)
	return name


def choices(current: str | None = None) -> list[str]:
	"""The containers offered in a picker: the standard ones and the crop's own (when it is another UOM)."""
	out = list(CONTAINER_UOMS)
	if current and current not in out:
		out.append(current)
	return out


def _section_legacy(section) -> tuple[bool, float]:
	if not section or not frappe.db.exists(SECTION, section):
		return False, 0.0
	row = frappe.db.get_value(SECTION, section, ["harvests_in_crates", "avg_kg_per_crate"], as_dict=True) or {}
	return bool(cint(row.get("harvests_in_crates"))), flt(row.get("avg_kg_per_crate"))


def _crop_settings(field_crop) -> dict:
	meta = frappe.get_meta(FIELD_CROP)
	fields = [f for f in ("harvest_container", "content_per_container") if meta.has_field(f)]
	if not field_crop or not fields:
		return {}
	return frappe.db.get_value(FIELD_CROP, field_crop, fields, as_dict=True) or {}


def of(section: str | None, field_crop: str | None = None, sub_crop: str | None = None) -> dict:
	"""{harvested, container, content, uom} of a crop (its sub-crop's tick applied), else of the section: its legacy
	crate flag, else its first crop that is harvested in containers. `uom` is the crop's harvest unit."""
	from upande_production.production.logic import crop_properties as cp, field_crops

	flag, section_content = _section_legacy(section)
	crop = field_crop if field_crop and frappe.db.exists(FIELD_CROP, field_crop) else None
	if not crop and not flag and section:
		crop = next((c for c in cp.crops_in_section(section) if cp.properties_of(c).get(PROPERTY)), None)
		sub_crop = None
	has = bool(crop and cp.properties_of(crop, sub_crop).get(PROPERTY))
	s = _crop_settings(crop) if has else {}
	out = resolve(has, s.get("harvest_container"), s.get("content_per_container"), flag, section_content)
	out["uom"] = field_crops.harvest_uom(crop, None, sub_crop) if crop else None
	return out


def harvests_in_containers(section: str | None) -> bool:
	"""The section's legacy crate flag, or a crop of the section has the "Harvested in containers" property."""
	if not section:
		return False
	if _section_legacy(section)[0]:
		return True
	from upande_production.production.logic import crop_properties as cp

	return bool(cp.section_properties(section).get(PROPERTY))


def container_sections() -> list[str]:
	"""Enabled Production Sections harvested in containers (the legacy flag or a crop's property)."""
	sections = frappe.get_all(SECTION, filters={"enabled": 1}, pluck="name", order_by="sort_order, crop_name")
	return [s for s in sections if harvests_in_containers(s)]


def content_per_container(item: str | None, section: str | None, field_crop: str | None = None,
		sub_crop: str | None = None) -> float:
	"""The item's own content, else the crop's (when it is harvested in containers and has one), else the section's
	legacy Avg Kg per Crate. No figure is an error: a container with no content would book an invented quantity."""
	if item:
		v = flt(frappe.db.get_value("Item", item, ITEM_CONTENT))
		if v > 0:
			return v
	c = of(section, field_crop, sub_crop)
	if flt(c.get("content")) > 0:
		return flt(c["content"])
	_flag, legacy = _section_legacy(section)
	if c.get("container") == "Crate" and legacy > 0:
		return legacy
	frappe.throw(_("Set the Content per Container on the item or on crop {0}").format(field_crop or section or ""),
		frappe.ValidationError)
