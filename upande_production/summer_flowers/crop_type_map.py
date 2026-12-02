"""Crop types a site keeps on its Crop Protocols, and the Production Section each one means.

Crop Protocol.crop_type is the flower form's switch: Roses or Summer Flowers. A site that comes from
upande_agriculture with its own Crop Type list (Kaitet: Rose, Spray Rose, Summer Flower, Other) keeps
those values: its forms, budgets and the app it still runs read them. Each such value is a row of
Upande Production Settings > Crop Type Sections:

    crop_type   the value as the site stores it, kept as it is
    section     the Production Section it belongs to (blank: the variety's own section decides)

The rows are data. On migrate they are filled from the site's Crop Type list when the table is empty,
with a default section for the names every rose farm used; a site changes or adds rows as it needs. A
site without a Crop Type list (Margin Par, Mutara) gets no rows and nothing changes for it.

What the rows do:
- crop_type accepts them (the Select's options are the switch plus the mapped values),
- protocol_merge leaves them as they are instead of moving them onto the switch,
- production_bridge.section_for reads a protocol's section off them.
"""

import frappe

SETTINGS = "Upande Production Settings"
TABLE = "crop_type_sections"
CHILD = "Production Crop Type Section"
SWITCH = ("Roses", "Summer Flowers")

# Defaults a site can change: the section each common Crop Type name stands for, when that section exists.
DEFAULT_SECTIONS = {
	"Rose": "Standard Roses",
	"Standard Rose": "Standard Roses",
	"Standard Roses": "Standard Roses",
	"Spray Rose": "Spray Roses",
	"Spray Roses": "Spray Roses",
	"Summer Flower": "Summer Flowers",
	"Summer Flowers": "Summer Flowers",
}

PROPERTY_SETTER = "Crop Protocol-crop_type-options"


def _ready() -> bool:
	return bool(frappe.db.exists("DocType", CHILD)) and frappe.db.table_exists(CHILD)


def mapped() -> dict[str, str | None]:
	"""{crop_type value: section or None} from the settings rows."""
	if not _ready():
		return {}
	cache = getattr(frappe.local, "_crop_type_map", None)
	if cache is not None:
		return cache
	rows = frappe.get_all(
		CHILD,
		filters={"parent": SETTINGS, "parenttype": SETTINGS, "parentfield": TABLE},
		fields=["crop_type", "section"],
		order_by="idx asc",
	)
	out = {r.crop_type: (r.section or None) for r in rows if r.crop_type}
	frappe.local._crop_type_map = out
	return out


def clear_cache():
	frappe.local._crop_type_map = None


def section_of(crop_type: str | None) -> str | None:
	"""The section a mapped crop type stands for, when that section exists."""
	section = mapped().get(crop_type or "")
	return section if section and frappe.db.exists("Production Section", section) else None


def is_kept(crop_type: str | None) -> bool:
	return bool(crop_type) and crop_type in mapped()


def site_crop_types() -> list[str]:
	"""The site's own Crop Type list, where it still has one (a site that ran upande_agriculture)."""
	if not frappe.db.table_exists("Crop Type"):
		return []
	return frappe.get_all("Crop Type", pluck="name", order_by="name asc")


def seed() -> list[str]:
	"""Fill the table from the site's Crop Type list when it is empty. Returns the values added."""
	if not _ready() or not frappe.db.exists("DocType", SETTINGS):
		return []
	if mapped():
		return []
	values = [v for v in site_crop_types() if v not in SWITCH]
	if not values:
		return []
	settings = frappe.get_single(SETTINGS)
	for value in values:
		section = DEFAULT_SECTIONS.get(value)
		settings.append(TABLE, {
			"crop_type": value,
			"section": section if section and frappe.db.exists("Production Section", section) else None,
		})
	settings.flags.ignore_mandatory = True
	settings.save(ignore_permissions=True)
	clear_cache()
	return values


def sync_options() -> None:
	"""crop_type accepts the switch and every mapped value. The options are a Property Setter (the field's
	Select comes from this app's customisations); only touched when there are mapped values, so a site
	without any keeps exactly what it had."""
	if not frappe.db.has_column("Crop Protocol", "crop_type"):
		return
	extra = [v for v in mapped() if v not in SWITCH]
	if not extra:
		return
	meta = frappe.get_meta("Crop Protocol")
	field = meta.get_field("crop_type")
	if not field or field.fieldtype != "Select":
		return
	current = [o for o in (field.options or "").split("\n") if o]
	wanted = list(dict.fromkeys([*current, *extra]))
	if wanted == current:
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	make_property_setter("Crop Protocol", "crop_type", "options", "\n" + "\n".join(wanted), "Text",
		validate_fields_for_doctype=False)
	frappe.clear_cache(doctype="Crop Protocol")


def on_settings_update(doc, method=None):
	clear_cache()
	sync_options()


def after_migrate():
	"""Before protocol_merge: seed the rows, then let crop_type accept them."""
	clear_cache()
	seed()
	sync_options()
