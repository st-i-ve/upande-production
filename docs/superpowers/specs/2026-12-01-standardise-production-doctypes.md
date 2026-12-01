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

## 2. Crop Type -> Production Section
- Crop Protocol.crop_type: Link to Production Section, labelled Section (the Select override goes).
- Patch: "Roses" -> "Standard Roses"; "Summer Flowers" already is a section. Crop Type is dropped.
- "Summer Flowers" stays the value, so crop material planning's `startswith("Summer F")` still holds.

## 3. Variety -> Production Variety
- Every Item a flower Crop Protocol or Crop Cycle names gets a Production Variety on its section
  (Summer Flowers; roses on Standard / Spray Roses). Idempotent setup function + patch.
- Crop Protocol gets `production_variety` (read-only, set from the item) so the bridge is explicit.

## 4. Protocol -> Production Protocol
- Production Protocol gains the planning figures the farm workbook asks for: weeks in ground, flushes,
  weeks between flushes, stems per plant (life) and per cut, field losses %, establishment weeks,
  net bed m2, plants per bed, harvest weeks per year, growing cycle type, lighting hours (wet / dry)
  and window, crop height at lights on / off.
- New child tables: flush schedule, harvest split, grade mix, growth stages, feeding programme
  (EC, pH, irrigation dry / wet, base feeding, foliar, drench / spray, pre-harvest interval).
- New versions copy every table. The app's protocol view shows the new sections.
- `seed_flower_protocols` fills them from the Crop Protocols (blanks only, never overwrites).
