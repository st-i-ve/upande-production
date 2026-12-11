"""Production's hooks on the doctypes it shares with upande_agriculture / upande_summer_flowers, each skipped while
coexisting (production/logic/coexistence.py): the old apps run their own handlers on those doctypes until the
take-over, and two sets on one save would fight (two autonames on Bed and Block, two Crop Protocol recomputes, two
Greenhouse bed-ledger syncs).

hooks.py points here; each name runs the function in its docstring. Production's handlers on its own doctypes (and
on Stock Entry, Employee ...) are hooked directly and always run.
"""

from upande_production.production.logic.coexistence import guard

# doc_events
crop_cycle_on_update = guard("upande_production.controllers.crop_cycle_on_update")
crop_cycle_on_trash = guard("upande_production.controllers.crop_cycle_on_trash")
crop_protocol_before_validate = guard("upande_production.summer_flowers.crop_protocol.before_validate")
crop_protocol_validate = guard("upande_production.summer_flowers.crop_protocol.validate")
crop_protocol_on_update = guard("upande_production.summer_flowers.crop_protocol.on_update")
block_validate = guard("upande_production.summer_flowers.block.validate_block")
block_autoname = guard("upande_production.summer_flowers.bed_naming.block_autoname")
bed_validate = guard("upande_production.summer_flowers.bed.validate_bed")
bed_autoname = guard("upande_production.summer_flowers.bed_naming.bed_autoname")
bed_farm_from_block = guard("upande_production.summer_flowers.bed_naming.bed_farm_from_block")
greenhouse_sync_logs = guard(
	"upande_production.crop_production.doctype.greenhouse.greenhouse.sync_logs_to_crop_cycles")
greenhouse_sync_bed_master = guard("upande_production.crop_production.doctype.greenhouse.greenhouse.sync_bed_master")
production_plan_form_before_save = guard("upande_production.controllers.production_plan_form_before_save")
production_plan_form_on_update = guard("upande_production.controllers.production_plan_form_on_update")
production_plan_form_on_trash = guard("upande_production.controllers.production_plan_form_on_trash")
# the crop types a site keeps become Crop Protocol's crop_type options (a property setter on the old app's doctype)
crop_type_settings_update = guard("upande_production.summer_flowers.crop_type_map.on_settings_update")

# after_migrate: the old summer flowers app runs its own copies of both
protocol_merge_after_migrate = guard("upande_production.summer_flowers.protocol_merge.after_migrate")
sync_form_tours = guard("upande_production.summer_flowers.tours.sync_form_tours")
# the take-over's linking patches again, for records that came in after it (summer_flowers/late_links.py)
late_links_after_migrate = guard("upande_production.summer_flowers.late_links.after_migrate")

# scheduler: upande_agriculture rolls its plan tasks up itself
rollup_plan_tasks = guard("upande_production.scheduled.rollup_plan_tasks")
