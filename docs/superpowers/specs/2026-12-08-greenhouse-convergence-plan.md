# Plan: move the "Beds" layout onto Production Unit and Production Crop Cycle

## 0. What the data shows (and how it changes the design)

**Margin Par (copy of live data on mp-takeover.local)**
- **No warehouse links anywhere.**
  - 980 Blocks (doctype in upande_propagation, named like `Bondet - Block 14A1`). `Block.greenhouse` is empty on all of them.
  - 15,363 Beds, all of unit type `Bed`. `Bed.greenhouse` is empty on all of them. Beds point to their block only through `Bed.custom_block`, spread over 311 blocks.
  - 641 Crop Cycles. `greenhouse` and `custom_greenhouse` are empty on all of them; `custom_block` is set on all 641 (611 different blocks).
  - Some blocks run several cycles at once, up to 4 (for example `Carzan Mr - Block A20`).
- **`custom_block` is not shipped by any app.** It exists only as Custom Field rows on the site (module "Crop Production"). `crop_production/custom/bed.json` and `crop_cycle.json` do not include it, but the code relies on it (`summer_flowers/bed_naming.py`, `api/flowers.py`, `operations_api.py`, planning's `planning_api.py`).
- **The real cycle status is in a custom field.** `Crop Cycle.status` is "Active" on all 641. The true status is `custom_sf_cycle_status`: 614 Active, 27 Ended.
- **How cycles record their beds:**
  - 7,955 `Crop Cycle Bed` rows, covering only 209 cycles.
  - 57 cycles have only a text `bed_range`.
  - All 641 have `custom_beds_planted`.
- **Other cycle data:** 2,090 weekly-target rows and 8,340 flush rows. 337 cycles have `custom_crop_protocol_version`; 304 have no `crop_protocol`.
- **Varieties:** every cycle's variety has a Production Variety, and all of them are in Summer Flowers. That includes the 19 Rosa cycles (17 Rosa large flowered, 2 Rosa small flowered). 81 blocks that carry cycles have `custom_is_summer_flower_block=0`.
- **Warehouses and companies:** there are no block warehouses yet. The farm group warehouses exist (`BT-Kariki Nanyuki - KRK`, `KN-…`, `KR-…`, `KS-/MR-/ST-… - CZN`). The companies are Kariki Limited and Carzan Flowers (Kenya) Limited.
- **Six farms have blocks:** Nanyuki 166, Ks 347, Mr 95, St 121, Thika 47, Naivasha 204.
  - The site prefixes in block names do not always match the farm. One "Karen" block is under Kariki Naivasha.
  - 980 blocks plus 6 farm parent units is about 986, which is probably where the design figure of ~985 comes from.
- **Other counts:**
  - 0 of each: Production Unit, Production Crop Cycle, Bed Work Order, Block Change Request, Production Plan Form, Cut Stage.
  - 5 Greenhouse documents, all test ones.
  - 49 Planting Calendars, 35 Crop Protocols, 19 Production Protocols (Summer Flowers, Active or Draft).
  - SCP is not installed (0 Zone rows).

**Kaitet (frappe15 bench, kaitet.local, upande_production branch `kaitet`)**
- **Old production version:** this branch has no Production Section and no `crop_production` module.
- **What exists:**
  - Crop Cycle: 0 rows.
  - Production Crop Cycle: 0 rows.
  - Production Unit: 97 (78 Orchard Block + 19 Other).
- **Beds by unit type:**
  - Bed: 19,866 rows, in 100 warehouses of type Greenhouse (the roses). None of these warehouses has a Production Unit.
  - Hexa: 46,262 rows, in 61 Block warehouses. No Production Units.
  - Row: 1,887 rows, in 78 Block warehouses that are already units.
- **Triads:** 262,499 rows, pointing at those 61 Block warehouses through `Triad.block`.
- **What Kaitet depends on:**
  - `Bed.greenhouse` points to a Warehouse.
  - `Bed.unit_type` is Bed, Hexa or Row.
  - SCP doctypes link to Warehouse everywhere (Spray Plan Block, Scouting, Trap and others) and never to Production Unit. Zone links to Bed. Triad links its row (`row` → Bed) and its block warehouse (`block`).
- **What Kaitet needs:** about 100 greenhouse units attached to the warehouses that already exist. No cycles need copying.

**Code facts**
- **Bed comes from upande_core, not ERPNext.**
  - It is defined in `upande_core/upande_core/upande_core/doctype/bed/bed.json`.
  - Its fields include `greenhouse` (Link to Warehouse) and `unit_type` (Select).
  - Production replaces the default naming: `summer_flowers/bed_naming.bed_autoname` names a bed `{custom_block} - Bed N`.
- **Bed names must never change.** Zone, Triad and Crop Cycle Bed refer to beds by name.
- **`Production Unit.after_insert` creates a cost centre automatically** (`production/logic/units.ensure_unit_cost_center`). Without a guard, creating 980 units would create 980 cost centres.
- **What `Production Crop Cycle.validate` enforces:**
  - Only an Active Production Protocol can be used.
  - The crop must use crop cycles.
  - The cycle stays in one crop group (`check_one_group`).
  - Overlapping cycles only produce a warning (`warn_overlap`), so several running cycles on one block are allowed.
- **The BEDS/FIELDS split hangs on one check.** `crop_properties.section_layout()` returns "beds" when `desk_launcher` is "Crop Production desk". That value drives `nav.ts` FLOWER_VIEWS/FLOWER_GROUPS, and also the default for `has_cut_stages` (`crop_properties.py:241`).
- **Production Section already has unit labels.** `parent_unit_label`, `unit_label` and `sub_unit_label` all link to Production Unit Type, so `sub_unit_label = Bed` can replace "layout".

## 1. Data model

**Rule: three records join through one Warehouse.** `Block.greenhouse` (an existing empty field) = `Production Unit.warehouse` = `Bed.greenhouse`. That gives no new link fields on Bed or Unit, and keeps SCP's meaning of "greenhouse" (a warehouse).

**Production Unit** (existing fields are enough): `unit_name` = Block name on MP, warehouse name on Kaitet; `unit_type` = "Block" on MP, "Greenhouse" on Kaitet (both types already exist); `crop`; `farm`; `company`; `area_ha`; `plant_count`; `warehouse`; `cost_center` (see the open decision); `status`; optional farm-level parent unit. No new fields. Whether a unit "has beds" is read from the data (any Bed with `greenhouse = unit.warehouse`) and from the section's `sub_unit_label`.

**Production Unit Type**: no change.

**Production Crop Cycle** (new generic fields, about 30 lines of JSON):
- `beds`: a Table that reuses the existing child doctype `Crop Cycle Bed` (bed, length, width, area, fraction_planted, plants, plants_remaining, status). No new doctype, and rows copy across one to one.
- `bed_range` (Data, same syntax as `plan.parse_beds`, for example "1-12, 15") and `bed_count` (Int): for the 57 cycles that have only a range, and for any crop that partly uses a unit.
- `plants_standing` (Int): plants left after partial uprooting. `plant_count` stays the number planted.
- `legacy_crop_cycle` (Link to Crop Cycle, read-only, unique, hidden when empty): the key the copy uses.

**Crop Cycle (old)**: one new custom field, `production_crop_cycle` (Link), shipped in `crop_production/custom/crop_cycle.json`. Planning and propagation can follow it from the old record to the new one.

**Planting Calendar**: one new field, `cycle` (Link to Production Crop Cycle), beside the existing `crop_cycle`. The doctype lives in crop_material_planning when that app is installed, else in production (decision 7), so `cycle` is a shared field (`shared_fields.LINKED_FIELDS`), made wherever the doctype exists.

**Work Plan Task**: one new field, `beds` (Data, bed range). This takes over from Bed Work Orders.

**Production Harvest**: optional `bed` (Data), which the harvest-entry spec already expects.

**Ship `custom_block`**: add `Bed.custom_block` and `Crop Cycle.custom_block` to production's `custom/*.json`. Today they exist only on the live site.

**How each field moves to Production Crop Cycle**

| Crop Cycle field | Production Crop Cycle field |
|---|---|
| `custom_block` | `unit` (the unit whose warehouse is the block's) |
| variety (Item) | `item` |
| the Item's Production Variety | `variety` (`field_crop` and `sub_crop` follow by `set_field_crop`) |
| `planting_date` or `custom_planting_date` | `planting_date` and `start_date` |
| `custom_sf_cycle_status` Active / Ended | Active or Harvesting (Harvesting if any harvest is recorded) / Closed |
| `custom_actual_uproot_date` | `closed_on`, with `close_reason` = Uprooted |
| `custom_planned_uproot_date` | `expected_harvest_end` |
| first flush week | `expected_harvest_start` |
| actual pinch, first and second bending dates | `stage_actuals` rows ("Pinch", "Bending 1", "Bending 2") |
| `qty_planted` | `plant_count` |
| `custom_live_plant_count` or `plants_standing` | `plants_standing` |
| `custom_area_planted_sqm` / 10000 | `area_ha` |
| `replaces` | `previous_cycle` (filled in a second pass) |
| (set on every copied cycle) | `existing_cycle` = 1, so no schedule is seeded |
| `protocol` | the Active Production Protocol for that variety (and farm) if one exists, else empty. The flower Crop Protocol Version stays reachable through `legacy_crop_cycle` until the two protocol systems are merged. |

**Where flower-only features go** (all generic doctypes or crop properties)

| Feature | Goes to |
|---|---|
| Cut stages | Field Crop `cut_stages` (Production Crop Option), property `has_cut_stages`, filled from Cut Stage rows. The `Cut Stage` doctype stays because `Stock Entry.custom_cut_stage` links to it. |
| Stem lengths | Field Crop `stem_lengths`, `has_stem_lengths` |
| Bud stages | Field Crop `bud_stages`, `has_flowering` |
| Flushes | Variety `flushes`, `total_flushes`, `stems_per_cut`; `has_flushes`. Each cycle's flush schedule becomes a `Crop Forecast` (cycle-linked) with its weeks. Weekly targets go into `Crop Forecast Week` `override_qty` with `overridden=1`, and the forecast is `locked` once validated. Actual stems go into `Production Harvest`. |
| Grade split | Production Variety Grade / Production Protocol Harvest Split |
| Planting calendars | A Planned Production Crop Cycle. Planting Calendar stays as the plant-supply and approval document (the PO, Propagation Batch and Stock Entry links belong to planning and propagation), now linked through the new `cycle` field. |
| Bed work orders (0 rows) | Work Plan Task with `beds` and a Field Operation (role Planting or Uprooting) |
| Block changes (0 rows) | Production Cycle Change Request "Split unit" / "Merge units" (already built). Adds a step that moves `Bed.greenhouse` for beds in the moved range. |
| Protocol override and uproot deviation approvals | Production Cycle Change Request (Edit) and the Clear block flow |
| Greenhouse doctype (rose replanting/uprooting logs, `varieties_grown`, `individual_beds`) | Retired: Unit + Cycles + Beds. Only 5 test records on MP; Kaitet doesn't have the doctype. |
| Block custom rollups (`custom_beds*`, `custom_plants_standing`, coverage) | Worked out from Bed rows and cycle bed rows |
| Royalty and biological asset | Stay on the old record (no MP assets); open decision |

## 2. Every reader and writer, and what it becomes

**Hooks (`upande_production/hooks.py`)**
- `doc_events` for Crop Cycle (`controllers.crop_cycle_on_update` / `on_trash`), Block (`summer_flowers.block.validate_block`, `bed_naming.block_autoname`), Bed (`bed.validate_bed`, `bed_autoname`, `bed_farm_from_block`), Greenhouse (`sync_logs_to_crop_cycles`, `sync_bed_master`):
  - Keep them through phase 2.
  - From phase 3, `bed_farm_from_block` also fills `greenhouse` from `Block.greenhouse`.
  - Retire the Greenhouse events in phase 4.
- `override_doctype_class` (Bed → `SummerFlowerBed`, Crop Cycle → `SummerFlowerCropCycle`): keep until phase 4, then drop the Crop Cycle override.
- Add new events on Production Crop Cycle: bed checks, plus a one-way copy back to the old Crop Cycle (§3, phase 3).
- `override_whitelisted_methods` (`MOBILE_ENDPOINTS`, `SUMMER_FLOWERS_OVERRIDES`): keep the old paths and point them at the new code.

**Server code**

| File | What it does today → what it becomes |
|---|---|
| `summer_flowers/crop_cycle.py` (1,205 lines: lifecycle, flush schedule, weekly targets, royalty, asset, override and uproot approvals) | The generic parts move to `production/logic/` (new `cycle_beds.py`, `forecast.py` flush method, `cycle_requests.py`). The file stays as the old controller until phase 4. Size: L. |
| `summer_flowers/operations_api.py` (1,630 lines: `crop_cycles`, `crop_cycle_detail`, `record_harvest`, `set_weekly_target`, `end_cycle_on`, `set_block`, `set_actual_pinch`, `review_queue`) | Each endpoint gets a Production Crop Cycle branch when the settings switch is on. `record_harvest` writes a Production Harvest; `set_weekly_target` writes the Crop Forecast Week. Size: L. |
| `summer_flowers/crop_cycle_api.py`, `crop_cycle_ops.py` | Merge into `production/logic/cycle_setup.py` (`save_cycle` with beds). Size: M. |
| `summer_flowers/block.py`, `bed.py`, `bed_naming.py` | Keep (Bed stays). Block rollups are worked out from Units and Beds. `validate_bed`: the bed's greenhouse must be its block's warehouse. Size: S. |
| `crop_production/doctype/crop_cycle/crop_cycle.py` (bed-range parse, conflicts, `prepare_bed_range`) | Move into the generic `production/logic/cycle_beds.py`, keyed on unit → warehouse → Bed. Size: M. |
| `crop_production/doctype/greenhouse/greenhouse.py`, `controllers.py` (greenhouse and bed-master sync) | Retire in phase 4. While both systems run, the copy back to the old record replaces them. |
| `crop_production/doctype/planting_calendar/planting_calendar.py` | On approval, create or link a Planned Production Crop Cycle (`cycle`). Size: S. |
| `bed_work_order.py`, `block_change_request.py` | Freeze (no new documents). Their screens move to Plan and Approvals. |
| `api/flowers.py` (Overview, Units, Cycles, map data from the two shapes) | Remove. `api/production.py` `list_units` / `get_unit` gain bed counts (beds, occupied, free); `list_cycles` / `save_cycle` accept `beds` / `bed_range`. Size: M. |
| `api/record.py:454` (lists cycles by `custom_block`) | Read Production Crop Cycle by unit. Size: S. |
| `api/crop_production.py` (`mark_cycle_harvestable`, `list_active_cycles`) | Read Production Crop Cycle. Size: S. |
| `farm_map.py` (`map_payload`, `bed_geometry`, Crop Cycle Bed count) | Generic map with a beds layer when the unit has beds. Size: M. |
| `plan.py` (`house_bed_load`, `parse_beds`) | Already generic; read Work Plan Task `beds`. Size: S. |
| `mobile/crop_production.py` (2,129 lines: roses phone app endpoints such as `getGreenhouseData`, `productionCreateCropCycle`, `productionListCropCycles`, `productionRecordReplant`/`Uproot`, `productionListGreenhouses`/`Specs`, `GreenhouseVarietyBreakdown`) | Keep the request and response shapes. Re-implement on Unit (with beds) + Production Crop Cycle + Bed. Size: L. |
| `summer_flowers/production_bridge.py`, `patches/link_flower_protocols_to_production.py` | Keep (variety and section links are the base). |
| `production/logic/crop_properties.py` | Remove `section_layout` and the `has_cut_stages` default taken from the layout (line 241); use data instead (Cut Stage rows or Field Crop `cut_stages`). Size: S. |
| `production/setup/shared_fields.py` | Add `Crop Cycle.production_crop_cycle` and `Planting Calendar.cycle` (made only where the doctype exists). Size: S. |
| Reports `crop_protocol_yield`, `summer_flower_planting_slippage` | Keep (on the old data). Add a Production Crop Cycle source after phase 3. Size: S. |

**Frontend**
- Screens in `pages/flowers/*` (being renamed to `pages/beds/*` in the clean-crop-pages worktree): FlowerOverview, FlowerUnits (Greenhouses, FlowerCycles), FlowerProtocols, FlowerLists (CutStages, PlanForm, Harvesting, PlantingCalendars, BedWorkOrders, BlockChanges), FarmMap. Plus `lib/flowers-api.ts`, `lib/use-flower-data.ts` and `components/flowers/*`.
- They move into the generic screens per §4.

**Other apps**
- **Planning** (Margin Par bench only): `upande_crop_material_planning/budget.py`, `summer_flowers/planning_api.py`, `material_request.py`, Block Production Budget. They read Crop Cycle, `custom_block` and `Bed.custom_block`.
- **Propagation:** `upande_propagation/api.py:948` creates and updates Crop Cycles (replant); `plans_api.py` and `plant_receipt.py` use `custom_block`.
- Neither changes in phase 1–3; they keep working on the old records (§3). They move later, in their own repos, by reading `production_crop_cycle` or `Block.greenhouse` and the unit. SF doctypes are not renamed.

## 3. Migration (patches in `upande_production/patches/`, post_model_sync)

Every patch:
- Does nothing on a site without the relevant data (Mutara, fresh sites).
- Is safe to re-run: it matches on `Block.greenhouse`, `Production Unit.warehouse` and `legacy_crop_cycle`.
- Prints counts.
- Never deletes anything.
- Writes with `frappe.db` (no autoname or validate on Bed).
- Inserts units with `flags.in_cc_sync=True` (no cost centres until that is decided).
- Inserts cycles with a new `flags.in_cycle_import` (skips the protocol-must-be-Active check, schedule seeding and the overlap warning).
- **Add the patches with care.** `install_app` marks every patch in the list as done without running it, so a fresh MP install never runs them. Run them by hand (`bench execute`) or from `after_install` / `after_migrate`, as the runbook already does.

**Phase 1: copy** (size: M + L)
1. `greenhouse_units` (about 250 lines). For each Block, or on Kaitet for each Bed-holding Greenhouse-type warehouse with no unit:
   - Create the warehouse `<Block name> - <abbr>`. Parent: the farm's group warehouse (by Warehouse farm/`custom_farm`, else the `<code>-<Farm> - <abbr>` name pattern, else a new `<Farm> Blocks - <abbr>`). Type Greenhouse. Set `custom_farm` if that field exists.
   - Set `Block.greenhouse`.
   - Create the Production Unit:
     - `crop`: the section of the running cycle's variety, else Summer Flowers if `custom_is_summer_flower_block`, else per the Rosa decision.
     - `area_ha`: `custom_net_area_ha`, else `block_area`/10000.
     - `status`: Active if a cycle is running, else Fallow.
     - parent: an optional farm unit.
   - Expected on MP: 980 warehouses, about 985 units. Kaitet: about 100 units on existing warehouses, no new warehouses.
2. `copy_flower_cycles` (about 400 lines). Each Crop Cycle without `production_crop_cycle` becomes a Production Crop Cycle:
   - Copy fields per §1, bed rows one to one, and stage actuals.
   - Second pass: fill `previous_cycle`.
   - Set the links both ways.
   - Then build a Crop Forecast per cycle from the flush schedule and weekly targets (source "Imported", locked when the targets were validated).
   - Expected: 641 cycles, 7,955 bed rows, 2,090 target weeks.

**Phase 2: link** (size: S + S)

3. `beds_to_unit_warehouse`: for beds with `custom_block` set and `greenhouse` empty, set `Bed.greenhouse = Block.greenhouse`, in batches of 2,000. If a bed already has a different value, report it and don't overwrite. Expected: 15,363 rows.
4. `link_flower_records`: fill `Planting Calendar.cycle` (49 rows), and add Production Harvest rows from recorded flush actuals. Report (don't change) Material Request `custom_sf_crop_cycle` and Block Production Budget links. They stay on Crop Cycle.

**Phase 3: switch readers** (size: L, mostly code)

5. A settings switch, `Upande Production Settings.flower_cycles_source` ("Crop Cycle" / "Production Crop Cycle"), turned on per site after phase 1–2 are checked. When on:
   - Pages, API, mobile and operations_api read and write Production Crop Cycle.
   - A one-way copy (`Production Crop Cycle.on_update`) writes status, plants, dates and beds back to the linked old Crop Cycle, so planning and propagation keep working. A flag prevents loops.
   - Writes that propagation still makes to Crop Cycle (replant) are copied forward by the old controller's `on_update`.

**Phase 4: retire** (size: M)

6. `retire_flower_cycle_ui`: make Crop Cycle, Greenhouse, Bed Work Order and Block Change Request read-only for users; remove them from workspaces; drop the Crop Cycle class override and Greenhouse hooks once planning and propagation read the new records. Keep the tables and data.

**Checks before each next phase** (SELECT only):
- Units: `count(Production Unit where warehouse in Block.greenhouse) = count(Block)`.
- Beds: zero rows where `Bed.greenhouse` is not the block's warehouse.
- Cycles:
  - One to one: `count(PCC.legacy_crop_cycle) = count(Crop Cycle)`.
  - Bed rows: equal row counts and equal sums of plants.
  - Status: 614 open and 27 Closed.
- Kaitet: name/greenhouse checksums of Bed and Triad are identical before and after.

## 4. Pages and routes (by function; ignores the current file names)

- **Remove the split.** Delete `SectionLayout`, `FLOWER_VIEWS`, `FLOWER_GROUPS` and the beds entry in `MANAGER_ONLY` from `lib/nav.ts`. `VIEW_RULES` keep only `needs`; `landingView` is always Overview; `sectionLayout` is removed from `lib/properties.ts` and the server.
- **What stays crop-specific:**
  - Properties decide what shows.
  - The Units group heading comes from `unit_label` (Blocks / Greenhouses).
  - Bed parts show when `sub_unit_label` is Bed and the unit has beds.
  - `desk_launcher` only chooses the desk launcher.
- **Where each beds screen goes:**

| Beds screen | Becomes | Note |
|---|---|---|
| Flower overview | Overview | Crop group dashboard tiles by property (stems/week if `has_flushes`; beds occupied/free if the section has beds) |
| Greenhouses | Units | Beds tab in the unit drawer |
| Flower cycles | Cycles | Bed picker / bed range in the cycle dialog; conflicts checked by `cycle_beds` |
| Protocols | Protocols | Lists both systems, labelled, until they are merged |
| Cut stages | Settings > Crop properties | Option tables |
| Plan form | Plan | |
| Harvesting | Harvest | Generic entry with stem length, cut stage and head size by property |
| Farm map | Map | Beds layer |
| Planting calendars | Cycles (Planned filter) | The plant-supply list is a link from the planning app through the existing `pluginGroups` |
| Bed work orders | Plan | Tasks with beds |
| Block changes | Approvals | Cycle changes: split/merge |

- **Coordinate with the clean-crop-pages agent:** land this after its renames and delete the beds folder rather than renaming it again. Size: M (nav plus 4 screens extended, about 6 removed).

## 5. Tests, risks, open decisions

**Tests**
- Python: `tests/test_greenhouse_units.py` (warehouse and unit creation, safe to re-run, no cost centres), `test_cycle_beds.py` (range parse, conflicts, a bed must belong to the unit's warehouse, split moves beds), `test_flower_cycle_copy.py` (field mapping, statuses, bed rows, forecast from targets, second run changes nothing), `test_dual_write.py`, and one per mobile endpoint (same response shape).
- Frontend: `nav.test` (no layout; views by property; sidebar snapshot per section before and after).
- Rehearse on MP staging, after the go-live runbook, with the SELECT checks above. Kaitet staging needs the newer production branch first.

**Risks**
1. `custom_block` exists only on the live site: ship it before anything else.
2. 980 automatic cost centres, possibly clashing with existing names.
3. Save hooks on Bed: write directly with `frappe.db`.
4. Block name prefixes don't match farms (Bondet, Karen): pick the warehouse parent by `Block.farm`.
5. Several running cycles per block: conflicts must be checked per bed.
6. The real status is in `custom_sf_cycle_status`.
7. Planning and propagation still write Crop Cycle: the one-way copy must not loop.
8. `install_app` marks patches done without running them.
9. MP live is still on the old apps: this must come after the go-live.
10. Kaitet runs an old production branch on frappe15: it needs an upgrade first.
11. When a unit splits, beds move to another warehouse. SCP history is by bed name, so it is safe, but its zones change house.
12. Conflicts with the parallel page-renaming worktrees.

**Decisions (made 2026-12-09; they override the plan above where they differ)**
1. **Cost centres: never created.** A cost centre is an accounting dimension that accounts assign later. Units made by the greenhouse patches get an empty `cost_center`; the units are inserted with `flags.in_cc_sync`, and `Production Unit.on_update` no longer back-fills a missing cost centre on a later save (only an interactive insert still makes one, as before).
2. **Crop groups follow the variety's crop, as data.** A cycle's crop is the Item Group of its variety item (the Production Field Crops on MP are named after those item groups). A child of an Item Group named like a crop group (Production Section) goes to that group: every child of Item Group "Summer Flowers" is a Summer Flowers crop (listed in its `section_crops`); a Field Crop is made only for an item group that has cycles. Cycles whose item group is the bare "Summer Flowers" have no crop: they are reported and not copied (no guessing).
   - **Roses: one "Roses" crop group, crop "Roses", sub-crops "Standard" and "Spray"** (the existing Production Sub Crop mechanism). Rosa large flowered = Standard, Rosa small flowered = Spray: the 19 Rosa cycles go to Roses. The old "Standard Roses" and "Spray Roses" sections fold into Roses: their varieties get crop Roses and the matching sub-crop, cycles and units follow. The old sections are not deleted or renamed; they just stop being a target. The mapping is a marked data table in `production/logic/flower_groups.py` (`CROP_MAP`, `SECTION_FOLDS`).
   - The 81 blocks without `custom_is_summer_flower_block` and no running cycle go to Roses; flagged blocks without a running cycle go to Summer Flowers; a block with a running cycle takes the cycle's group.
3. **One protocol system: Crop Protocol is merged into Production Protocol.** This phase copies only: each Crop Protocol Version (and each Crop Protocol that has no version) becomes a Production Protocol that keeps `legacy_crop_protocol` / `legacy_crop_protocol_version`. Readers switch later.
4. **Rollout: Mutara (code and tests) → Kaitet → MP staging → MP live after its go-live.** Every patch is a no-op where its source doctype or data is missing, safe to re-run, and prints counts.
5. **Margin Par: two crop groups, Roses (crop Roses) and Summer Flowers (Eryngium, Solidago, ...).** Unit type for MP blocks is "Block"; for Kaitet greenhouses "Greenhouse". Beds stay `Bed` records with `greenhouse` → the unit's Warehouse.
6. **Farm-level parent units: yes.** One group unit per farm (unit type "Farm") above the blocks / greenhouses the patch makes.
7. **Planting Calendar lives in crop_material_planning when that app is installed, else in production** (`"crop_material_planning" in frappe.get_installed_apps()`). It is not moved now; its `cycle` field is a shared field made wherever the doctype exists, and readers resolve the doctype's home that way when they are next touched.
8. **Planning and propagation keep writing the old Crop Cycle.** A one-way copy (old → new) keeps Production Crop Cycle in step for now. Hook point: `Crop Cycle.on_update` (controllers.crop_cycle_on_update) calls `flower_cycle_copy.copy_one(name)` for a cycle that already has a copy; built in a later slice.
9. **Royalty and biological-asset fields stay on the old Crop Cycle.** They are not copied.

**Phase 1 as built (2026-12-09)** — what differs from §3:
- Phase 1 writes nothing on the old records (Block, Bed, Crop Cycle, Crop Protocol stay untouched). The copies key on new-side fields (`legacy_crop_cycle`, `legacy_crop_protocol_version`, the unit's warehouse). `Block.greenhouse`, `Bed.greenhouse`, `Crop Cycle.production_crop_cycle` and `Planting Calendar.cycle` are filled by the phase 2 link patch.
- A block's warehouse is `<Block name> - <abbr>` under the farm's group warehouse; its Warehouse Type is the unit type (Block) when that type exists.
- Kaitet: a Greenhouse-type warehouse holding beds and no unit becomes a Greenhouse unit in the one crop group whose unit word is Greenhouse; with none (Mutara) or several, nothing is made and the count is printed.
- Patches, in order: `flower_crop_groups`, `greenhouse_units`, `copy_crop_protocols`, `copy_flower_cycles` (each also runnable with `bench execute upande_production.patches.<name>.execute`).
- Read-only check of the rule on mp-takeover.local (2026-12-09): 614 of 641 cycles resolve to a Summer Flowers crop, 19 to Roses (17 Standard, 2 Spray), 8 (item group "Summer Flowers") to none. **To confirm with the user:** of the 81 unflagged blocks that carry cycles, 64 run Summer Flowers cycles (Eryngium, Solidago ...), 12 run the Rosa cycles and 5 have only ended cycles. A unit follows its running cycle's group (`unit_groups`), so the 64 show under Summer Flowers, not Roses; the 12 + 5, and the 27 unflagged blocks with no cycle, go to Roses.
- Next slices: generic API/pages with beds (`list_units` / `get_unit` bed counts, `save_cycle` with `beds` / `bed_range`); phase 2 link patch (`Block.greenhouse`, `Bed.greenhouse`, `Crop Cycle.production_crop_cycle`, `Planting Calendar.cycle`, harvests from flush actuals); the old → new one-way copy on `Crop Cycle.on_update`; then switching readers to Production Protocol and Production Crop Cycle.

**Order and size:** shipped fields + `cycle_beds` logic (M) → phase 1 patches (L) → generic API/pages with beds (M) → phase 2 (S) → switch + one-way copy + mobile + operations_api (L) → nav cleanup (M) → phase 4 (M).

### Critical Files for Implementation
- /mnt/data/code/frappe16-mutara/apps/upande_production/upande_production/production/doctype/production_crop_cycle/production_crop_cycle.json (and its controller `.py`)
- /mnt/data/code/frappe16-mutara/apps/upande_production/upande_production/summer_flowers/crop_cycle.py
- /mnt/data/code/frappe16-mutara/apps/upande_production/upande_production/api/production.py (with `api/flowers.py`, `mobile/crop_production.py`)
- /mnt/data/code/frappe16-mutara/apps/upande_production/frontend/src/lib/nav.ts (with `production/logic/crop_properties.py`)
- /mnt/data/code/frappe16-mutara/apps/upande_production/upande_production/hooks.py (with `patches.txt`, `install.py`)