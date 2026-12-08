"""A crop group's unit words (Group / Block / Part of a Block Called) are links to Production Unit Type; a word that
names no type (Mutara's Avocado group says "Phase") stopped the crop group from saving ("Could not find Group Called:
Phase"). Each such word becomes a unit type (production/setup/unit_types.ensure_section_labels, which after_migrate
also runs). Idempotent; a no-op on a fresh site.
"""

from upande_production.production.setup import unit_types


def execute():
	if not unit_types._ready():
		return
	made = unit_types.ensure_section_labels()
	if made:
		print(f"section_label_unit_types: made unit types {', '.join(made)}")
