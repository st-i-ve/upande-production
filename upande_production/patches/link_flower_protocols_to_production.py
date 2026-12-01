"""Every Crop Protocol gets its Production Section and Production Variety, and every flower Crop Cycle's item
a Production Variety (summer_flowers/production_bridge.link_all). Idempotent."""

from upande_production.summer_flowers import production_bridge


def execute():
	report = production_bridge.link_all(apply=True)
	print(f"flower protocols linked: {report['protocols_linked']}, varieties made: {len(report['varieties_created'])}, "
		f"not linked: {[p['protocol'] for p in report['protocols_unlinked']]}")
