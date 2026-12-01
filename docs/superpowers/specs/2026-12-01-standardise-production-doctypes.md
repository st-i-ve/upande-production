# Standardise on the Production doctypes (steps 1-4)

2026-12-01. One model for every crop, the way upande_livestock is one app: the **Production** doctypes
(Section, Unit, Variety, Protocol, Crop Cycle, Field Operation) carry every farm; what only roses and
flowers need is an add-on that the section's settings switch on. Dry matter, casual labour, yield,
forecasts and work plans already hang off Section / Unit / Cycle, so they come to flowers for free
once flowers sit on the same doctypes.

The Crop Production doctypes (ported from upande_agriculture + upande_summer_flowers, "the rose
doctypes") stay readable until their records have moved. Live Margin Par still runs the old apps:
every step is a patch (idempotent, guarded) that the go-live migrate runs there too.

| Step | From | To | Size |
|---|---|---|---|
| 1 | Field Activity (name + role) | Field Operation (+ `role`) | 6 records |
| 2 | Crop Type (dead: Crop Protocol's crop_type is a Select override) | Crop Protocol.crop_type links Production Section | 34-35 protocols |
| 3 | variety = Item on Crop Protocol / Crop Cycle | a Production Variety for every flower item | 62 exist (Summer Flowers) |
| 4 | Crop Protocol header + flush / grade / growth tables | Production Protocol planning figures + tables, incl. the farm workbook's gaps | 35 -> 19+ |

Not in this round: 5 (Crop Cycle -> Production Crop Cycle) and 6 (Greenhouse / Block / Bed ->
Production Unit). Crop Protocol keeps feeding the summer-flower cycle lifecycle until step 5.

## 1. Field Activity -> Field Operation
- Field Operation gets `role` (Planting / Pinching / Harvesting / Uprooting): the flower protocol
  code finds pinch, first harvest and uproot weeks by it.
- Crop Field Activity.activity links Field Operation; `role` still fetches from it.
- Patch: a Field Operation per Field Activity (same name, role, Summer Flowers section), child rows
  re-pointed, then Field Activity is dropped (its folder goes; orphan removal deletes the doctype).

## 2. Crop Type -> Production Section (as built)
- Finding: Crop Protocol.crop_type is not a crop. It is the form's Roses / Summer Flowers switch: 151
  fields show or hide on it and protocol_merge maps values back to it on every migrate. It stays, as a
  plain Select.
- Crop Protocol gets `section` (Link Production Section) beside it, filled on save and by patch
  link_flower_protocols_to_production: the variety's own section, else Summer Flowers / Standard /
  Spray Roses from the switch and the item.
- Crop Type is dropped (patch retire_crop_type, only when nothing else links it).

## 3. Variety -> Production Variety (as built)
- Crop Protocol gets `production_variety`; summer_flowers/production_bridge.py makes the variety on
  the section when the item has none (also for every flower Crop Cycle item). Margin Par local: 35/35
  protocols linked, 6 varieties made.

## 4. Protocol -> Production Protocol + Production Variety (as built)
The Production model reads the variety as the template (protocols.\_template), and Margin Par's Crop
Protocols are per variety AND farm. So the figures split:
- **Production Variety** (what the variety does): growing cycle type, weeks in ground, establishment
  weeks, flushes, stems per plant (life) and per cut, field losses %, harvest weeks per year, flush
  schedule (yield curve) and grade mix. Shown on the protocol through the template.
- **Production Protocol** (how a farm grows it): optional farm, net bed m2, plants per bed, lighting
  hours wet / dry, lighting window, crop height at lights on / off, harvest split, feeding programme
  (EC, pH, irrigation dry / wet + unit, base feeding, foliar, drench / spray, PHI). Copied into new
  versions, editable on a Draft through save_draft, compared in the approval diff, shown read-only in
  the app (in-app editing of these tables is a follow-up; the farm workbook import fills them).
- seed_planning_figures (production/setup/marginpar.py) fills blanks from the Crop Protocols and sets
  the harvest pattern the growing cycle type implies (continuous -> Continuous, distinct flushes ->
  Interval) while it is still the default Once. Run deliberately, like seed_flower_protocols:

    bench --site <site> execute upande_production.production.setup.marginpar.seed_planning_figures --kwargs '{"apply": 1}'

  Margin Par local: 25 varieties (23 with flush schedules), 19 protocols; a rerun changes nothing.

## Live (go-live runbook)
Patches run by themselves on migrate (merge_field_activity_into_field_operation, retire_crop_type,
link_flower_protocols_to_production). After them: seed_flower_protocols, then seed_planning_figures,
both dry-run first.
