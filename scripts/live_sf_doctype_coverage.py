"""Which live Summer Flowers doctypes have no JSON in upande_production, upande_crop_material_planning or
upande_propagation (so `bench uninstall-app upande_summer_flowers` would drop their tables).

    python3 scripts/live_sf_doctype_coverage.py <source> [<apps folder>]

<source> is either a live export folder (its schema/Summer Flowers/*.json, as ~/stive/mp_export.py writes it) or a
JSON list of live DocType rows ([{"name": ...}, ...], e.g. a GET of /api/resource/DocType filtered on module
"Summer Flowers"). <apps folder> defaults to the bench apps folder this app sits in. Read-only: no site, no
database. Exit status 1 when a doctype is missing, other than those listed in EXPECTED_MISSING.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APPS = ("upande_production", "upande_crop_material_planning", "upande_propagation")
# Field Activity: merged into Field Operation (merge_field_activity_into_field_operation), not shipped on purpose.
# The six added on live after the port (2 Dec / 26 Nov): no app ships them yet; uninstalling would drop them.
EXPECTED_MISSING = {
	"Field Activity",
	"Summer Flower Protocol Supplier",
	"Summer Flower Plan Arrival", "Summer Flower Plan Consignment", "Summer Flower Plan Delivery",
	"Summer Flower Plan Raiser", "Summer Flower Plan Supply",
}


def live_names(source: str) -> list[str]:
	if os.path.isdir(source):
		folder = os.path.join(source, "schema", "Summer Flowers")
		return sorted(f[:-5] for f in os.listdir(folder) if f.endswith(".json"))
	with open(source) as f:
		data = json.load(f)
	data = data.get("data", data) if isinstance(data, dict) else data
	return sorted(row["name"] if isinstance(row, dict) else row for row in data)


def shipped(apps_folder: str) -> dict[str, str]:
	"""{doctype: app} for every <module>/doctype/<x>/<x>.json in the three apps."""
	out = {}
	for app in APPS:
		for root, dirs, files in os.walk(os.path.join(apps_folder, app, app)):
			dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__", "public", "frontend")]
			base = os.path.basename(root)
			if os.path.basename(os.path.dirname(root)) != "doctype" or base + ".json" not in files:
				continue
			try:
				with open(os.path.join(root, base + ".json")) as f:
					doc = json.load(f)
			except ValueError:
				continue
			if isinstance(doc, dict) and doc.get("doctype") == "DocType":
				out[doc["name"]] = app
	return out


def main(argv):
	if len(argv) < 2:
		print(__doc__)
		return 2
	apps_folder = argv[2] if len(argv) > 2 else os.path.normpath(os.path.join(HERE, "..", ".."))
	names, have = live_names(argv[1]), shipped(apps_folder)
	missing = [n for n in names if n not in have]
	for n in names:
		print(f"{n:45} {have.get(n, 'MISSING')}")
	unexpected = sorted(set(missing) - EXPECTED_MISSING)
	print(f"\n{len(names)} live Summer Flowers doctypes; {len(names) - len(missing)} shipped; missing: {missing}")
	if unexpected:
		print(f"UNEXPECTED missing: {unexpected}")
	return 1 if unexpected else 0


if __name__ == "__main__":
	sys.exit(main(sys.argv))
