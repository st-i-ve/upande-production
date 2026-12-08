# Copyright (c) 2026, Upande and contributors
# For license information, please see license.txt

import re

import frappe
from frappe import _
from frappe.model.document import Document

from upande_production.production.logic import count_sizes, crop_properties


def slugify(text) -> str:
	"""Lowercase, anything but letters and digits becomes '-', no leading or trailing '-'."""
	return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")


class ProductionSection(Document):
	def validate(self):
		self.crop_key = slugify(self.crop_key or self.crop_name)
		self.drop_duplicate_crops()
		self.check_crops_in_one_group()
		if self.get("section_crops"):
			self.crops_set = 1  # the user placed crops: the setup never refills this table
		self.warn_count_size_bands()

	def drop_duplicate_crops(self):
		"""A crop sits once in a section's "Crops in this section": later repeats (and empty rows) are dropped."""
		seen, keep = set(), []
		for row in self.get("section_crops") or []:
			if not row.field_crop or row.field_crop in seen:
				continue
			seen.add(row.field_crop)
			keep.append(row)
		if len(keep) != len(self.get("section_crops") or []):
			self.set("section_crops", keep)
			for i, row in enumerate(keep, start=1):
				row.idx = i

	def check_crops_in_one_group(self):
		"""A crop is in one crop group: one listed in another section's crops is refused, naming that group."""
		for row in self.get("section_crops") or []:
			other = crop_properties.groups_listing(row.field_crop, exclude=self.name)
			if other:
				names = ", ".join(frappe.db.get_value("Production Section", o, "crop_name") or o for o in other)
				frappe.throw(_("{0} is already in the crop group {1}. A crop belongs to one crop group: take it out of {1} "
					"first.").format(row.field_crop, names), frappe.ValidationError)

	def on_update(self):
		crop_properties.clear_group_cache()

	def on_trash(self):
		crop_properties.clear_group_cache()

	def warn_count_size_bands(self):
		"""Gaps and overlaps between count sizes are a warning, not an error: save still goes through."""
		issues = count_sizes.band_issues(self.get("count_sizes"))
		if issues:
			frappe.msgprint(
				_("Check the count sizes:") + "<ul>" + "".join(f"<li>{_(i['message'])}</li>" for i in issues) + "</ul>",
				title=_("Count size bands"), indicator="orange",
			)
