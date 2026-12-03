"""What a section's units are called on the dashboards, and which of them the dashboards count.

A Production Unit Type can be marked primary (`is_primary`): the Greenhouse, Block, Pivot or Pond a section is
run by. The words come from the section's own units, not from a typed label:

* unit word: the most common primary type among the section's units (Retired ones left out);
* parent word: the most common type of the parents of those units;
* sub-unit word: the most common non-primary type of the units whose parent is a primary unit (Bed, Row).

A word the units cannot give (no units yet, no primary unit in the section, no children) falls back to the
section's typed labels (unit_label, parent_unit_label, sub_unit_label), and the unit word then to "Unit".
While no type is marked primary at all, nothing changes: the typed labels are used as before and the
dashboards count leaf units.

The bootstrap writes the words into the same keys the app reads (unit_label, parent_unit_label,
sub_unit_label) and adds unit_label_plural and primary_unit_type.
"""

from collections import Counter

import frappe

UNIT = "Production Unit"
UNIT_TYPE = "Production Unit Type"
NEUTRAL = "Unit"
LABEL_KEYS = ("unit_label", "parent_unit_label", "sub_unit_label")


# -- pure helpers (no database) ------------------------------------------------------------------------------


def pluralise(word):
	"""Greenhouse -> Greenhouses, Nursery -> Nurseries, Pivot Block -> Pivot Blocks; a word ending in s stays."""
	if not word:
		return word
	if word[-1:].lower() == "s":
		return word
	if len(word) > 1 and word[-1:].lower() == "y" and word[-2:-1].lower() not in "aeiou":
		return word[:-1] + "ies"
	return word + "s"


def most_common(values, prefer=None):
	"""The most frequent non-blank value; a tie goes to `prefer` when it is among the tied, else alphabetical."""
	counts = Counter(v for v in values if v)
	if not counts:
		return None
	top = max(counts.values())
	tied = sorted(v for v, n in counts.items() if n == top)
	return prefer if prefer in tied else tied[0]


def derive_words(units, primaries, typed=None):
	"""{unit_label, parent_unit_label, sub_unit_label, primary_unit_type} for one section.

	units: [{name, unit_type, parent}] of the section (not retired). primaries: the primary type names.
	typed: the section's typed labels, the fallback.
	"""
	typed = typed or {}
	words = {k: typed.get(k) or None for k in LABEL_KEYS}
	words["primary_unit_type"] = None
	if primaries:
		by_name = {u["name"]: u for u in units}
		prim = [u for u in units if u.get("unit_type") in primaries]
		kind = most_common([u["unit_type"] for u in prim], prefer=typed.get("unit_label"))
		if kind:
			words["unit_label"] = kind
			words["primary_unit_type"] = kind
			chosen = [u for u in prim if u["unit_type"] == kind]
			parent = most_common(
				[by_name[u["parent"]]["unit_type"] for u in chosen if u.get("parent") in by_name],
				prefer=typed.get("parent_unit_label"),
			)
			if parent:
				words["parent_unit_label"] = parent
			names = {u["name"] for u in chosen}
			sub = most_common(
				[u.get("unit_type") for u in units if u.get("parent") in names and u.get("unit_type") not in primaries],
				prefer=typed.get("sub_unit_label"),
			)
			if sub:
				words["sub_unit_label"] = sub
	words["unit_label"] = words["unit_label"] or NEUTRAL
	words["unit_label_plural"] = pluralise(words["unit_label"])
	return words


# -- reads ---------------------------------------------------------------------------------------------------


def primary_types() -> set:
	"""Names of the unit types marked primary; empty before the field is migrated."""
	if not frappe.db.has_column(UNIT_TYPE, "is_primary"):
		return set()
	return set(frappe.get_all(UNIT_TYPE, filters={"is_primary": 1}, pluck="name", limit_page_length=0))


def _units_by_section(sections):
	rows = frappe.get_all(
		UNIT, filters={"crop": ("in", list(sections)), "status": ("!=", "Retired")},
		fields=["name", "crop", "unit_type", "parent_production_unit as parent"], limit_page_length=0,
	) if sections else []
	out = {}
	for r in rows:
		out.setdefault(r.crop, []).append(r)
	return out


def apply_words(sections):
	"""Write the derived words into each section dict (keyed by `name`, carrying its typed labels). In place."""
	primaries = primary_types()
	units = _units_by_section([s["name"] for s in sections]) if primaries else {}
	for s in sections:
		s.update(derive_words(units.get(s["name"], []), primaries, {k: s.get(k) for k in LABEL_KEYS}))
	return sections


def mark_primary(rows, type_key="unit_type"):
	"""Add is_primary (0/1) to unit rows from their type. Every row gets 0 while no type is primary, so a page
	counts leaf units as before."""
	primaries = primary_types()
	for r in rows:
		r["is_primary"] = 1 if r.get(type_key) in primaries else 0
	return rows
