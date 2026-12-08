# Post-harvest handover: what the post-harvest (packhouse) app ships

Decided 2026-12-08: harvest in production is **data entry**. Scanning crates and buckets, crate QR codes and the
packhouse links belong to a post-harvest app. Production finds that app through a hook, never by its name. This
note lists what that app must ship so the sites that scanned before keep working once it is installed.

Production commits that made the change (branch `harvest-entry`, off `main` 3393289): data entry by default and
the hook, the move-out of the doctypes and endpoints, and getWeekForecast. The code that left production is in
git at **3393289** (paths below).

## 1. The hook

```python
# hooks.py of the post-harvest app
production_post_harvest = "my_packhouse.production_bridge"
```

The value is a dotted path to a module (or an object). Production reads it in
`upande_production/production/logic/post_harvest.py`. Having the hook turns scanning on: `get_session_info`
answers `harvest_mode: "scan"`, `scanning: true`. The bridge may offer any of the following; production uses
whatever it finds.

| Name | Called by | Contract |
| --- | --- | --- |
| `scan_crate`, `scan_crates_bulk`, `mark_ready_for_collection`, `lookup_crate_for_fix`, `update_crate_block`, `bulk_create_crates` | the phone's scan endpoints in `upande_production.mobile.harvest` | Same keyword arguments and response shape as production's. Any the bridge does not offer runs production's built-in scan flow (Harvest Crate, Harvest Crate Scan, `close_batch`), so the current phone app keeps working without change. |
| `on_harvest_batch_submit(batch)` | `Harvest Batch.on_submit`, after production posted the stock entry, Production Harvest and picker work | Packhouse linking. It runs inside the batch's transaction, so an exception stops the submit. It is called for entered and scanned batches. `batch.entry_mode` is `Entry` or `Scan`. |
| `on_harvest_batch_cancel(batch)` | `Harvest Batch.before_cancel`, before production reverses its records | Undo the packhouse links. An exception stops the cancel. |
| `createHarvestStockEntry`, `createGradingStockEntry`, `fetchBucketContents`, `getBucketStatus`, `amendHarvestEntry`, `productionListSeaFreightOrders`, `productionMarkSeaFreightDone`, `productionListUnderHarvestReasons`, `productionListAudits`, `productionGetAudit`, `productionSaveAudit` | the old `upande_agriculture.mobile.api.<name>` paths (production's `hooks.py` maps them to `upande_production.mobile.post_harvest_paths`) | Called with no arguments, the way the roses app calls them. They read `frappe.request` and write `frappe.response` like the agriculture originals. |

Without the hook, the scan endpoints answer `{"error": "Scanning needs the post-harvest module. ...",
"needs_post_harvest": true}`. Each old path is forwarded to upande_agriculture while that app is still installed
(Kaitet). Otherwise it answers HTTP 400 with `"<name> belongs to the post-harvest module, which is not installed on
this site."` in `error`, `message` and `data.error`.

## 2. Doctypes to adopt

Production no longer ships these doctypes. On migrate, the guarded pre-sync patch
`move_out_post_harvest_doctypes` makes each one a custom doctype in a custom module **"Post Harvest"**. That
Module Def is `custom=1` and `app_name="frappe"`, so uninstalling production can never drop the tables. Tables and
rows stay. The definitions, with module "Post Harvest", are in `docs/post-harvest/doctypes/`:

- `Bucket Reuse Anomaly` (`format:BRA-{bucket_id}-{#####}`, links Bucket QR Code, Farm, Warehouse, Item, Discard
  Request, Stock Entry)
- `Scan Location Mapping` (`format:{farm}-MAP`, table `items`)
- `Scan Location Mapping Items` (child table: action Receiving / Receiving Quarantined / Grading, source and target
  warehouse)

The post-harvest app must:

1. Put "Post Harvest" in its `modules.txt` (or rename the module, see the end of this list) and ship the three JSONs
   under `<app>/post_harvest/doctype/<name>/` with controllers. The controllers are plain `Document` classes.
2. **Before the doctype import**, flip what production left behind. Run this from its `before_install`, and from a
   `pre_model_sync` patch for sites where it is already installed. `install-app`'s `add_module_defs` keeps an
   existing Module Def, and the JSON import does not reset `custom`.
   ```python
   frappe.db.set_value("Module Def", "Post Harvest", {"app_name": "<app>", "custom": 0})
   for dt in ("Bucket Reuse Anomaly", "Scan Location Mapping", "Scan Location Mapping Items"):
       if frappe.db.exists("DocType", dt):
           frappe.db.set_value("DocType", dt, {"module": "Post Harvest", "custom": 0})
   ```
   To use another module name, set that module on the three DocType rows instead. Production's patch leaves alone
   any doctype whose module is not one it owned before, so the app's module is never touched again.
3. Own `Bucket QR Code` as well. Production never shipped it: it came from upande_agriculture / the packhouse.
   The app should take it over the same way if it is not already its own.

## 3. Code that left production (take it from git 3393289)

`git show 3393289:upande_production/mobile/crop_production.py`:

| What | Lines at 3393289 |
| --- | --- |
| `validate_bucket_stem_limit` (per-bucket stem cap) | 96-150 |
| `validate_variety_planted_in_greenhouse` | 180-210 |
| `_release_stale_holds`, `cleanup_bucket_reuse_anomalies` (writes Bucket Reuse Anomaly), `TRANSFER_FLAGS`, `stale_transfer_rows`, `close_stale_transfers`, `_not_found_via_packhouse`, `_farm_of` | 213-398 |
| `createGradingStockEntry` (Spray Roses grading into a bucket; reads Bucket QR Code and Scan Location Mapping) | 401-664 |
| `_sea_freight_harvest_elsewhere`, `createHarvestStockEntry` (Standard Roses harvest into a bucket) | 754-1049 |
| `fetchBucketContents`, `getBucketStatus`, `amendHarvestEntry` | 1052-1477 |

These helpers stay in production and can be imported from `upande_production.mobile.crop_production`:
`quality_settings_has`, `_harvest_item_group_configs`, `resolve_item_group_stem_limit`, `item_group_is_under`,
`head_size_mandatory`, `default_head_size`, `head_size_mandatory_rules`, `head_size_rule`,
`variety_needs_head_size`.

Also from 3393289:

- `upande_production/scheduled.py` `release_stale_buckets`: the nightly job (daily) that frees buckets left
  "In Use" from an earlier day. Add it to the app's `scheduler_events`.
- `upande_production/production/setup/shared_fields.py` LINKED_FIELDS: the Stock Entry field
  `custom_bucket_id` (Link to Bucket QR Code, after `custom_greenhouse`, indexed). Production no longer creates it,
  and a site that has it keeps it. Production's `custom_harvester` field still goes after it whenever the column
  exists.
- Sea freight (`productionListSeaFreightOrders`, `productionMarkSeaFreightDone`,
  `productionListUnderHarvestReasons`) and the greenhouse 5S / DMS audits (`productionListAudits`,
  `productionGetAudit`, `productionSaveAudit`): production never ported these. Take them from
  upande_agriculture `origin/develop` `upande_agriculture/mobile/api.py`, with the doctypes they read.

These still read bucket data in production, guarded so they degrade without the post-harvest app:

- `productionGreenhouseVarietyBreakdown` reads `Stock Entry.custom_bucket_id` only when the column exists. Without
  it, a variety has no bucket detail.
- `production/setup/crop_properties.py` `site_signals`: a site with Bucket QR Code rows suggests a Bucket container
  during crop setup. This is a read-only signal.
- `stock_entry_connections.py` (the Stock Entry Connections override for the Harvesting / Grading -> Receiving
  chain, guarded by `custom_receiving_entry`). The post-harvest app should take this over with its own
  `override_doctype_dashboards` once it is installed everywhere.

## 4. Data entry stays production's

With or without the app, harvest is recorded by entry. The phone calls `upande_production.mobile.harvest.
record_harvest_entry` and the desk uses the Record harvest dialog. Each entry posts the Harvest Batch
(`entry_mode` Entry), the Harvesting stock entry in the crop's harvest unit, the Production Harvest and, with
built-in labour, the picker work drafts. A post-harvest app links these through `on_harvest_batch_submit`. It does
not need its own harvest posting.

## 5. Phone app (upande-production, React Native) changes to use entry

Not done in that repo. This is the list:

1. `src/services/harvest.ts`: add
   `recordHarvestEntry(ctx, {containers?, qty?, rows?, team_id?, harvestor?, warehouse?, harvest_date?})` ->
   `upande_production.mobile.harvest.record_harvest_entry` (block, cycle, ...). The response has the
   `mark_ready_for_collection` keys plus `entry_mode` and `pickers[]`. Add
   `getEntryOptions(block)` -> `get_entry_options` (teams with members, the block's running cycles with `container`
   / `weighed` / `content_per_container` / `harvest_uom`, stores, default store, `harvest_mode`).
2. `getCrops`, `getFarms`, `getSections`, `getBlocks`: pass `mode: "entry"` so weighed crops and their blocks are
   listed too. Without it, only crops harvested in containers are listed. Each block row's `weighed` says whether
   to ask for a quantity or a count.
3. `src/types` `SessionInfo`: add `harvest_mode: "entry" | "scan"` and `scanning: boolean`.
4. `app/(tabs)/index.tsx` (Harvest tab): when `harvest_mode === "entry"`, replace the scan card ("Scan crate QR",
   type-the-id field, the pending crate list and "Close & record harvest") with an entry form. The form has the
   block and cycle, the date (default today, no future dates), and a count of `container_label` (or a quantity in
   `harvest_uom` when `weighed`). It can be entered in total, with an optional picker, or per picker from the
   team's members. It also has the optional team and the store from `get_stores`. Show the estimate
   (count x `content_per_container`). Keep the scan UI only when `harvest_mode === "scan"`.
5. `src/services/harvest-queue.ts` / `src/stores/harvestStore.ts`: the offline outbox queues
   `scan_crates_bulk` + `mark_ready_for_collection` batches. Add an entry kind that replays `record_harvest_entry`.
   That call is not idempotent, so give each queued entry a client id and do not resend after a success.
6. `app/(tabs)/report.tsx`: "Fix a crate's block" (`lookup_crate_for_fix`, `update_crate_block`) and crate counts
   apply only when `scanning`. Hide them otherwise. They answer `needs_post_harvest`. The farm manager report
   still works, and its `by_crop` and `totals.estimated_kg` include entered batches.
7. `app/configure.tsx`: "team" is optional for entry. Do not require a team leader before recording.
8. Errors: treat `needs_post_harvest: true` in a response as "this site records harvest by entry" and switch to
   the entry form rather than showing a failure.
