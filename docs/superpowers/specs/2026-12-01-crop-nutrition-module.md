# UpandeCNP plugged into Production (a lego piece)

2026-12-01. User: "CNP should use our doctypes ... like a lego piece that we plug into production."
Source: github.com/worksonmylocal/UpandeCNP (branch `develop`, 126 commits, Jun-Nov 2026; Hass avocado
at Lokitela). Read-only copy: /mnt/data/code/reference/UpandeCNP.

## Shape (decided 2026-12-01)
- **UpandeCNP stays its own app** (`upandecnp`), with `required_apps = ["upande_production"]`. It plugs
  in: it reads Production's master data instead of keeping its own, and production works without it.
- **Switch:** installed + `uses_crop_nutrition` on the Production Section. The production bootstrap
  says whether nutrition is on (`can_nutrition` per section, like livestock's `can.beef`); screens are
  hidden, not greyed, where it is off.
- **Built like our apps** (user, 2026-12-01): CNP gets its own `frontend/` (React + Vite, the same stack,
  shell and design tokens as production's), its bundle committed in `upandecnp/public/dist`, served at
  `/nutrition_app`, talking only to CNP's whitelisted API. The portal pages are retired.
- **Falls into production:** production stands alone; CNP cannot install without it. Where CNP is
  installed and the section uses it, production's sidebar shows a Crop Nutrition group that opens the
  CNP screens for that section, and CNP's shell leads back to production. One look, one set of farms,
  blocks and varieties.
- **Migration:** written anyway, guarded: a no-op on a site that never ran CNP (unknown whether one
  has live data).
- Work happens on a branch of the CNP repo (`production-plugin`) in each bench's apps/upandecnp.

## Master data: CNP -> Production

| CNP | Becomes | Notes |
|---|---|---|
| CNP Farm | Farm | manager, fertiliser warehouse, active -> a per-farm row in Crop Nutrition Settings |
| Section | Production Unit (parent, e.g. Phase) | |
| Farm Block | Production Unit (block) | area from the unit; trees / planting year / variety from its open Production Crop Cycle; last year's yield from Production Harvest; cost centre from the unit |
| Crop | Nutrition Profile, per Production Section (optionally Field Crop / Variety) | compost dose and N%, leaf adjustment, yield tiers, nutrient rules |
| Leaf Analysis Norm | rows of the Nutrition Profile | |
| Field Attendance | Casual Labour Attendance | |
| Production Calendar | Nutrition Calendar | renamed: "production calendar" means the work plan here |
| approved_by_<person> checks | roles + an approvers table in settings | no names in field names |

Kept as they are (nutrition's own): Fertilizer Product, Fertilizer Programme (+ lines, products, micro
mode), Block Fertilizer Plan (link -> Production Unit), Fertilizer Application (+ Stock Entry /
Material Request), Fertilizer Budget, Fertilizer Store Request, Correction Request, Leaf Analysis.

## Feeding
- Seasonal granular programme (CNP today) stays.
- New: **Fertigation Programme** for fertigated crops (flowers): per section, optionally narrowed to a
  variety and / or a farm (the most specific active one applies), rows by week or stage with EC, pH,
  irrigation dry / wet + unit, base feeding, foliar, drench / spray, PHI. Edited in the CNP app
  (#/fertigation).
- As built (2026-12-01): the step-4 `feeding_programme` table is gone from Production Protocol (patch
  feeding_to_crop_nutrition moves any rows first, and stops the migrate rather than lose them when CNP is
  not installed). Production asks the `production_protocol_feeding` hook and shows the answer read-only
  on the protocol, with a link to the programme in CNP; with no plug-in, no feeding is shown.
- Applications of either kind post through the same Fertilizer Application -> Stock Entry path.

## Phases
1. CNP re-pointed to Production's master data (table above), `required_apps`, guarded migration;
   installs on marginpar.local and mutara.local beside production.
2. Production side: `uses_crop_nutrition` on the section, bootstrap flag, a nav group that opens CNP.
3. Fertigation Programme in CNP; the step-4 feeding table moves there; workbook tab 5 loads into it.
4. CNP frontend (agronomist, field, manager, dashboard) in its own React app; portal pages retired.
