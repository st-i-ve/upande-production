# Crop properties, grouping dashboards and onboarding

Date: 2026-12-02. App: upande_production, branch `main`. Builds on the crop hierarchy
(2026-11-25-crop-hierarchy-design.md) and the Kaitet-first rose standard (survey 2026-12-02).

## Why
Main must stay one structure for every crop: avocado, fruits and vegetables, summer flowers, spray and
standard roses, and whatever a farm adds next. What a crop *does* (is it cut by stem length? has it got
buds? is it harvested in buckets?) is decided today partly by section flags (dry matter, silage, crates,
count sizes, grades) and partly by hard-coded crop keys in the frontend (`avocado`, `isFlowerCrop`,
`NOT_FOR`). That does not scale to Kaitet or to a new crop. A crop should carry ticked properties, and
everything else (settings, pages, sidebar, fields) should follow from those ticks.

## The model

1. **Crop grouping = farm section (`Production Crop`, shown as "Section").** One dashboard and one
   sidebar per grouping. Fruits & Vegetables is one grouping holding Onion, Potato, Cabbage, Passion
   Fruit…; Avocado is a grouping with one crop. **Groupings are dynamic: they are whatever the farm makes
   them.** A section has a "Crops in this section" table the user fills (in onboarding or Settings, by
   adding or moving crops between sections); a crop may sit in more than one section. Nothing about a
   grouping is fixed in code: Standard and Spray Roses stay two sections, or become one "Roses" section,
   purely by how the user places them. Crops that already have varieties or cycles in a section are added
   to its table by the migration, so today's sections keep their crops.
   (The agronomic Crop Group tree stays for classification, filters and totals; it never decides a
   dashboard.)
2. **Crop (`Production Field Crop`, optional sub-crop) carries the properties.** A sub-crop inherits its
   crop's properties and may override any of them (Standard vs Spray rose).
3. **Properties are checkboxes, each unlocking its own settings**, configured on the crop:

| Property (check) | Unlocks settings | Unlocks pages / fields |
|---|---|---|
| Uses crop cycles | default cycle type | Cycles, Plan |
| Has flowering / buds | bud stages, weeks to first flowering | bud counts, flowering on cycles and forecast |
| Stem length grading | stem length profile (lengths, e.g. 42–92 cm) | grades by length on forecast and harvest |
| Has cut stages | cut stage list | cut stage on harvest |
| Harvested in buckets | bucket quality (stems per bucket, checks) — configured afterwards | bucket fields on harvest |
| Head size | head size rules (read from upande_quality when installed) | head size on harvest |
| Harvested in crates | kg per crate | crates on harvest |
| Count sizes | count size table | count size grading |
| Flushes (perennial cuts) | flush table, weeks between cuts | flush forecast |
| Dry matter testing | target %, from stage, gain/week | Dry Matter |
| Grown for silage | — | Silage |
| Irrigation | mm/week | Irrigation |

   Existing section flags become crop properties; a migration copies each section's current values onto
   its crops, so nothing changes on Mutara or Margin Par the day it lands.
4. **Varieties** keep their figures (yield, flushes, grade mix, stages); the fields shown on the variety
   form follow the crop's properties.

## Dashboard and sidebar
- Opening a grouping shows its dashboard. A **crop switcher at the top** (All · Onion · Potato · …) scopes
  every page to one crop or to all.
- The **sidebar shows a page when at least one crop in the grouping has the property it needs**; picking
  a crop in the switcher hides pages that crop lacks. Shared pages (Overview, Blocks, Plan, Approvals,
  Costs, Machines, Settings) are always there.
- Each view declares the property it needs; the hard-coded crop keys and the separate "flower" page set are
  replaced by those declarations (flower pages become property pages, e.g. Cut stages needs "Has cut
  stages").

## Onboarding (part of main)
A first-run wizard, reachable again from Settings:
1. Farm and sections (groupings), unit labels (Pivot / Block / Greenhouse / Bed).
2. Crops per grouping, picked from the standard tree or added.
3. Tick each crop's properties; the wizard then asks only for the settings those ticks unlock (stem
   lengths, cut stages, bucket quality, count sizes, crates, dry matter…).
4. Varieties per crop (or import).
5. Labour, approvals and plug-ins (Crop Nutrition, SCP, Work Management) as today.
A site that already has data skips straight to a review screen showing what the migration set.

## Sampling types and methods (added 2026-12-03)
Sampling is data, not code (production/logic/sampling.py):
- **Sampling Type** (user master): what is sampled (Bed / Plant / Fruit / Unit), what it measures, and where it is
  recorded (`records_in`: Dry Matter Test, Yield Sample, or the generic Sampling Record), plus its default method.
- **Sampling Method** (per type, user master): how a value is obtained (`calculation`): *Wet and dry weights* (the %
  is computed, e.g. oven drying), *Direct value* (entered as read off a machine, optional instrument), *Count*,
  *Measurement*; result unit, sample size, every N days.
- **Crop** (Production Field Crop > Sampling table): the types it samples and the default method of each, with
  optional sample size / frequency. A sub-crop's rows replace the crop's row of the same type.
- Records: Dry Matter Test and Yield Sample keep their pages and data and gain a `sampling_method`; a Dry Matter Test
  computes each sample's % from the wet and dry weights for a weights method and takes the % as entered for a
  direct one. Types without a document of their own (bed, fruit sampling) are saved as Sampling Record.
- Setup (install.after_sync / after_migrate, no patch): the starting types are made once (Dry matter with Oven drying
  and Direct reading; Fruit, Bed and Yield sampling), flagged in settings so a deleted one stays deleted; each crop
  testing dry matter gets a Dry matter row, its `dry_matter_method` mapped to a method (Samples -> the direct method,
  Tagged fruit -> the weights method). `dry_matter_method` itself stays: it still chooses the pages (sample tests or
  tagged fruit), the sampling method says how the value is obtained.
- Onboarding step 5 "Sampling" (after Settings) and Settings > Sampling are the same editor.

## Kaitet compatibility (install main today, run as before)
- The settings rename (`Upande Production Settings`) removes the clash with upande_quality.
- The ported rose code keeps Kaitet's doctypes and field names, so data is re-homed, not copied.
- A setup step derives Kaitet's properties from its data: crops with Stem Length values get Stem length
  grading, Cut Stage → Has cut stages, Bucket QR codes → Harvested in buckets, head-size rules → Head size.
- The roses mobile endpoints keep working at their old paths (compatibility only).

## Harvest as data entry (pending, not built now)
Harvest stops being a production mobile entry. It becomes a desk data-entry process whose fields come
from the crop's properties: date, unit (greenhouse/block), optional bed, crop / sub-crop / variety,
quantity in the crop's harvest unit, then stem length, cut stage, bucket id, head size, crates or count
size as ticked. **Kept as a pending action** until the user confirms the process; the existing harvest
endpoints stay for compatibility meanwhile.

## Out of scope (go to their apps, as agreed)
Sea-freight harvesting and greenhouse audits → packhouse / quality. Mobile app centralisation → awaiting
the user's feedback.

## Testing
- Migration: section flags copied to crops on Mutara and Margin Par; pages and sidebars identical before
  and after for each existing section (snapshot of visible views per section).
- Property → view rules: unit tests per view; switcher hides pages a crop lacks.
- Avocado, F&V and flower test modules and the frontend suite stay green.
- Onboarding: a blank site reaches a working dashboard through the wizard.
