import { useCallback, useEffect, useMemo, useState } from "react";
import { Lock, Plus, Sprout, Wand2 } from "lucide-react";
import { CropPropertiesEditor } from "@/components/onboarding/CropPropertiesEditor";
import { ForecastMethodsPanel } from "@/components/settings/ForecastMethodsPanel";
import { SamplingSetup } from "@/components/sampling/SamplingSetup";
import { getPropertyCatalog, type PropertyDef } from "@/lib/crop-properties-api";
import { getOnboarding } from "@/lib/onboarding-api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { NewProtocolDialog } from "@/components/settings/NewProtocolDialog";
import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { FilterSelect } from "@/components/FilterSelect";
import { KpiCard } from "@/components/KpiCard";
import { RowsSkeleton, firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { SearchInput } from "@/components/SearchInput";
import { ToolbarButton } from "@/components/ToolbarButton";
import { useToast } from "@/components/Toast";
import { CATEGORIES, OperationsTable } from "@/components/settings/OperationsTable";
import { ProtocolsList, type ProtocolActions } from "@/components/settings/ProtocolsList";
import { Card, CardContent, CardDescription, CardHeaderRow, CardHeading, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { BandsPanel } from "@/components/settings/BandsPanel";
import { BlockLinksPanel } from "@/components/settings/BlockLinksPanel";
import { LabourPayPanel } from "@/components/settings/LabourPayPanel";
import { CropModelPanel } from "@/components/settings/CropModelPanel";
import { RulesPanel } from "@/components/varieties/RulesPanel";
import { FieldCropsPanel } from "@/components/settings/FieldCropsPanel";
import { cropPickerOptions, hasFieldCrops } from "@/lib/field-crops";
import { getCropTree, type FieldCrop } from "@/lib/field-crops-api";
import { VarietiesPanel } from "@/components/varieties/VarietiesPanel";
import { listOperations, listProtocols, type Row } from "@/lib/api";
import { listRules, listVarieties, type ActivityRule, type Variety } from "@/lib/varieties-api";
import {
  approveProtocol,
  listProtocolFamilies,
  newVersion,
  saveProtocolDraft,
  sendBackProtocol,
  retireProtocol,
  unretireProtocol,
  submitForApproval,
  type ProtocolFamily,
} from "@/lib/protocols-api";
import { APPROVALS_CHANGED } from "@/pages/Approvals";
import { useCurrentCrop, viewLabel } from "@/lib/crops";
import { isError } from "@/lib/frappe";
import { routeHash } from "@/lib/router";
import { matchesQuery } from "@/lib/utils";
import { sectionLayout } from "@/lib/properties";
import { UNIT } from "@/lib/unit-words";

/** The tabs a beds section's Settings has: its crops, what they do and how they are sampled (its work is set up in the
 *  beds pages). */
const BEDS_TABS = ["crops", "properties", "sampling", "forecast"];

/**
 * Operations (with their default daily targets) and protocols for the crop, laid out
 * like SCP's Spray Plan Settings: pill tabs in the toolbar, a short summary
 * row, then one card per section. Editing is for managers; everyone else
 * reads the same lists. A beds section has only the Crops and Crop properties
 * tabs (and the setup wizard).
 */
export function Settings() {
  const crop = useCurrentCrop();
  const toast = useToast();
  const canManage = crop.boot.can_manage;
  const beds = sectionLayout(crop) === "beds";
  const [chosenTab, setTab] = useState(beds ? "properties" : "operations");
  const tab = beds && !BEDS_TABS.includes(chosenTab) ? "properties" : chosenTab;
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [cropFilter, setCropFilter] = useState("");
  const [ops, setOps] = useState<Row[] | null>(null);
  const [protocols, setProtocols] = useState<ProtocolFamily[] | null>(null);
  const [varieties, setVarieties] = useState<Variety[] | null>(null);
  const [rules, setRules] = useState<ActivityRule[] | null>(null);
  const [activeProtocols, setActiveProtocols] = useState<{ value: string; label: string }[]>([]);
  const [cropTree, setCropTree] = useState<{ crops: FieldCrop[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [openFamily, setOpenFamily] = useState<string | null>(null);
  // The crops placed in this section ("Crops in this section"): from the bootstrap when it carries them, else read
  // from get_onboarding the first time the Crops or Crop properties tab opens.
  const bootSectionCrops = crop.section_crops;
  const [sectionCrops, setSectionCropsState] = useState<{ name: string; crop_name: string }[] | null>(
    bootSectionCrops ? bootSectionCrops.map((c) => ({ name: c.name, crop_name: c.crop_name || c.name })) : null,
  );
  const [sectionCropsFailure, setSectionCropsFailure] = useState<string | null>(null);
  const [propCrop, setPropCrop] = useState<string | null>(null);
  const [samplingCrop, setSamplingCrop] = useState<string | null>(null);
  const [catalog, setCatalog] = useState<PropertyDef[] | null>(null);
  useEffect(() => {
    setSectionCropsState(bootSectionCrops ? bootSectionCrops.map((c) => ({ name: c.name, crop_name: c.crop_name || c.name })) : null);
    setPropCrop(null);
    setSamplingCrop(null);
    // bootSectionCrops is read when the section changes; a new bootstrap object for the same section keeps local edits
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [crop.name]);
  const needCatalog = tab === "properties" && !catalog;
  useEffect(() => {
    if (needCatalog) void Promise.resolve(getPropertyCatalog()).then((r) => r && !isError(r) && setCatalog(r.properties));
  }, [needCatalog]);
  useEffect(() => {
    if ((tab !== "properties" && tab !== "crops" && tab !== "sampling") || sectionCrops) return;
    setSectionCropsFailure(null);
    let live = true;
    void Promise.resolve(getOnboarding()).then((r) => {
      if (!live || !r) return;
      // on a failure the placement switches stay hidden (an empty list would let one click wipe the table)
      if (isError(r)) return setSectionCropsFailure(r.error);
      const names = r.sections.find((s) => s.name === crop.name)?.crops ?? [];
      const label = new Map(r.crops.map((c) => [c.name, c.crop_name]));
      setSectionCropsState(names.map((n) => ({ name: n, crop_name: label.get(n) ?? n })));
    });
    return () => {
      live = false;
    };
  }, [tab, sectionCrops, crop.name]);
  const cropLabel = useCallback(
    (n: string) => sectionCrops?.find((c) => c.name === n)?.crop_name ?? cropTree?.crops.find((c) => c.name === n)?.crop_name ?? n,
    [sectionCrops, cropTree],
  );
  const shownPropCrop = sectionCrops?.some((c) => c.name === propCrop) ? propCrop : (sectionCrops?.[0]?.name ?? null);

  const load = useCallback(async () => {
    setLoading(true);
    const [o, p, v, r, ap] = await Promise.all([
      listOperations(crop.name),
      listProtocolFamilies(crop.name),
      listVarieties(crop.name),
      listRules(crop.name),
      listProtocols(crop.name),
    ]);
    setLoading(false);
    if (isError(o)) toast(o.error, "error");
    if (isError(p)) toast(p.error, "error");
    if (isError(v)) toast(v.error, "error");
    if (isError(r)) toast(r.error, "error");
    setVarieties(isError(v) ? [] : (v.varieties ?? []));
    setRules(isError(r) ? [] : (r.rules ?? []));
    setActiveProtocols(isError(ap) ? [] : (ap.rows ?? []).map((x) => ({ value: String(x.name), label: String(x.protocol_name ?? x.name) })));
    setOps(isError(o) ? [] : (o.rows ?? []));
    setProtocols(isError(p) ? [] : (p.families ?? []));
  }, [crop.name, toast]);

  const loadTree = useCallback(() => {
    void Promise.resolve(getCropTree()).then((r) => r && !isError(r) && setCropTree(r));
  }, []);
  useEffect(loadTree, [loadTree]);

  useEffect(() => {
    setOps(null);
    setProtocols(null);
    setVarieties(null);
    setRules(null);
    if (!beds) void load();
  }, [load, beds]);

  const protocolOps = useMemo(
    () => (ops ?? []).map((o) => ({ value: String(o.name), label: String(o.operation_name ?? o.name), type: String(o.activity_type ?? "Cultural") })),
    [ops],
  );

  // the group's crops: with more than one, each operation can be kept for some of them
  const cropChoices = useMemo(() => (crop.field_crops ?? []).map((c) => ({ value: c.name, label: c.crop_name || c.name })), [crop.field_crops]);
  const opOptions = useMemo(() => (ops ?? []).map((o) => ({ value: String(o.name), label: String(o.operation_name ?? o.name) })), [ops]);
  const visibleVarieties = useMemo(
    () => (varieties ?? []).filter((v) => !q || matchesQuery(`${v.variety_name} ${v.item}`, q)),
    [varieties, q],
  );
  const visibleRules = useMemo(
    () =>
      (rules ?? []).filter(
        (r) => !q || matchesQuery(`${r.rule_type} ${r.variety ?? ""} ${r.stage ?? ""} ${r.operation ?? ""} ${r.operation_category ?? ""} ${r.reason ?? ""}`, q),
      ),
    [rules, q],
  );

  const withCrops = hasFieldCrops(crop);
  // A protocol's crop: its own, else its variety's, else the variety whose item it is for.
  const protocolCrop = useCallback(
    (f: ProtocolFamily): string | null => {
      const v = f.versions.find((x) => x.name === f.active) ?? f.versions[0];
      const own = (v as { field_crop?: string | null } | undefined)?.field_crop;
      if (own) return own;
      const byVariety = (varieties ?? []).find((x) => x.name === v?.variety);
      return byVariety?.field_crop ?? (varieties ?? []).find((x) => f.item && (x.item === f.item || x.product === f.item))?.field_crop ?? null;
    },
    [varieties],
  );
  const visibleProtocols = useMemo(
    () =>
      (protocols ?? []).filter(
        (p) => (!q || matchesQuery(`${p.label} ${p.item ?? ""}`, q)) && (!cropFilter || protocolCrop(p) === cropFilter),
      ),
    [protocols, q, cropFilter, protocolCrop],
  );

  const stats = useMemo(() => {
    const list = ops ?? [];
    const steps = (protocols ?? []).reduce(
      (t, p) => {
        const v = p.versions.find((x) => x.name === p.active) ?? p.versions[0];
        return t + (v ? (v.key_activities?.length ?? 0) + (v.cultural_activities?.length ?? 0) : 0);
      },
      0,
    );
    return {
      ops: list.length,
      harvest: list.filter((o) => !!Number(o.is_harvest ?? 0)).length,
      steps,
    };
  }, [ops, protocols]);

  const run = useCallback(
    async (r: Promise<{ error: string } | object>, done: string) => {
      const res = await r;
      if (isError(res as never)) {
        toast((res as { error: string }).error, "error");
        return;
      }
      toast(done);
      window.dispatchEvent(new Event(APPROVALS_CHANGED));
      await load();
    },
    [load, toast],
  );
  const actions = useMemo<ProtocolActions>(
    () => ({
      newVersion: (v) => void run(newVersion(v.name), "New draft version created."),
      submit: (v) => void run(submitForApproval(v.name), "Submitted for approval."),
      approve: (v) => void run(approveProtocol(v.name), "Approved. This version is now active."),
      sendBack: (v, note) => void run(sendBackProtocol(v.name, note), "Sent back to draft."),
      retire: (v, reason) => void run(retireProtocol(v.name, reason), "Retired. New cycles and plans no longer use it."),
      unretire: (v) => void run(unretireProtocol(v.name), "Un-retired. This version is active again."),
      saveDraft: (v, tables) => void run(saveProtocolDraft({ name: v.name, ...tables }), "Draft saved."),
    }),
    [run],
  );

  const first = firstLoad(loading, !!ops && !!protocols);
  const dirty = !!q || !!category || !!cropFilter;
  const categories = useMemo(() => {
    const seen = new Set((ops ?? []).map((o) => String(o.category ?? "")).filter(Boolean));
    return CATEGORIES.filter((c) => seen.has(c)).concat([...seen].filter((c) => !CATEGORIES.includes(c)));
  }, [ops]);

  return (
    <Tabs value={tab} onValueChange={setTab} className="flex min-w-0 flex-1 flex-col">
      <PageShell
        title={viewLabel("settings", crop)}
        eyebrow={crop.name}
        tab={tab}
        description={
          beds
            ? `The crops in ${crop.name.toLowerCase()} and what each of them does.`
            : `The operations, default rates and protocols used to plan work on ${crop.name.toLowerCase()}.`
        }
        tabs={
          beds ? (
            <TabsList>
              {(withCrops || canManage) && <TabsTrigger value="crops">Crops</TabsTrigger>}
              <TabsTrigger value="properties">Crop properties</TabsTrigger>
              <TabsTrigger value="sampling">Sampling</TabsTrigger>
              <TabsTrigger value="forecast">Forecast</TabsTrigger>
            </TabsList>
          ) : (
          <TabsList>
            <TabsTrigger value="operations">Activities</TabsTrigger>
            <TabsTrigger value="protocols">Protocols</TabsTrigger>
            <TabsTrigger value="varieties">Varieties</TabsTrigger>
            {(withCrops || canManage) && <TabsTrigger value="crops">Crops</TabsTrigger>}
            <TabsTrigger value="properties">Crop properties</TabsTrigger>
            <TabsTrigger value="sampling">Sampling</TabsTrigger>
            <TabsTrigger value="rules">Activity rules</TabsTrigger>
            <TabsTrigger value="labour">Labour</TabsTrigger>
            <TabsTrigger value="forecast">Forecast</TabsTrigger>
            <TabsTrigger value="model">Crop model</TabsTrigger>
            <TabsTrigger value="links">Unit links</TabsTrigger>
            <TabsTrigger value="bands">Bands</TabsTrigger>
          </TabsList>
          )
        }
        filters={beds ? [] : [
          {
            key: "q",
            node: <SearchInput size="md" value={q} onChange={setQ} placeholder={tab === "protocols" ? "Search protocols" : tab === "varieties" ? "Search varieties" : tab === "rules" ? "Search rules" : "Search operations"} className="w-52" />,
          },
          {
            key: "category",
            tabs: ["operations"],
            node: <FilterSelect label="Category" value={category} onChange={setCategory} options={categories} allLabel="All categories" />,
          },
          ...(withCrops
            ? [{ key: "crop", tabs: ["protocols"], node: <FilterSelect label="Crop" value={cropFilter} onChange={setCropFilter} options={cropPickerOptions(crop.field_crops, { includeDisabled: true })} allLabel="All crops" /> }]
            : []),
        ]}
        actions={
          <>
            <ClearFiltersPill
              active={dirty}
              onClear={() => {
                setQ("");
                setCategory("");
                setCropFilter("");
              }}
            />
            {!beds && <RefreshButton onClick={load} loading={loading} label="the settings" />}
            {canManage && (
              <ToolbarButton onClick={() => (window.location.hash = routeHash(crop.crop_key, "setup"))}>
                <Wand2 className="h-4 w-4" /> Setup wizard
              </ToolbarButton>
            )}
            {canManage && (
              <ToolbarButton onClick={() => (window.location.hash = routeHash(crop.crop_key, "crop-setup"))}>
                <Sprout className="h-4 w-4" /> Add a crop
              </ToolbarButton>
            )}
          </>
        }
      >
        {!canManage && (
          <div role="note" className="flex items-center gap-2.5 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            <Lock className="h-4 w-4 shrink-0 text-[var(--sd-quiet)]" />
            You can read these settings but not change them.
          </div>
        )}

        {!beds && (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
          <KpiCard loading={first} label="Operations" value={stats.ops} hint="defined for this crop" />
          <KpiCard loading={first} label="Harvest operations" value={stats.harvest} hint="count toward harvest quantity" />
          <KpiCard loading={first} label="Protocols" value={protocols?.length ?? 0} hint={`${stats.steps} activities in all`} />
        </div>
        )}

        <TabsContent value="operations" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Activities</CardTitle>
                <CardDescription>
                  {canManage ? "Edit a row, then save it. Work Management sets the rates." : "Work Management sets the rates."}
                </CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!ops ? (
                <RowsSkeleton rows={6} />
              ) : (
                <OperationsTable crop={crop.name} rows={ops} canEdit={canManage} canSeePay={crop.boot.can_see_pay} onSaved={load} query={q} category={category} cropChoices={cropChoices} />
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="protocols" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Protocols</CardTitle>
                <CardDescription>Repeating work schedules, versioned. Only the active version plans work; changes need a manager's approval.</CardDescription>
              </CardHeading>
              {crop.boot.can_plan && (
                <Button size="sm" onClick={() => setCreating(true)}>
                  <Plus className="h-4 w-4" /> New protocol
                </Button>
              )}
            </CardHeaderRow>
            <CardContent>
              {!protocols ? <RowsSkeleton rows={4} /> : <ProtocolsList families={visibleProtocols} operations={protocolOps} canPlan={crop.boot.can_plan} canManage={canManage} actions={actions} openFamily={openFamily} cropOf={withCrops ? protocolCrop : undefined} />}
            </CardContent>
          </Card>
          {creating && (
            <NewProtocolDialog
              crop={crop.name}
              varieties={(varieties ?? []).map((v) => ({ value: v.name, label: v.variety_name }))}
              families={protocols ?? []}
              opNames={Object.fromEntries(protocolOps.map((o) => [o.value, o.label]))}
              onClose={() => setCreating(false)}
              onCreated={(family) => {
                setCreating(false);
                setQ("");
                setOpenFamily(family);
                window.dispatchEvent(new Event(APPROVALS_CHANGED));
                void load();
              }}
            />
          )}
        </TabsContent>

        <TabsContent value="varieties" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Varieties</CardTitle>
                <CardDescription>Each variety is its own stock item, with growth stages that restrict what work can happen when.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!varieties ? (
                <RowsSkeleton rows={4} />
              ) : (
                <VarietiesPanel crop={crop.name} accent={crop.accent_color || "#3f7d3a"} varieties={visibleVarieties} protocols={activeProtocols} canEdit={canManage} onChanged={load} fieldCrops={withCrops ? crop.field_crops : undefined} dialogCrops={cropTree?.crops} sections={crop.boot.crops.map((c) => c.name)} />
              )}
            </CardContent>
          </Card>
        </TabsContent>

        {(withCrops || canManage) && (
          <TabsContent value="crops" className="mt-0">
            <Card>
              <CardHeaderRow>
                <CardHeading>
                  <CardTitle>Crops</CardTitle>
                  <CardDescription>Every crop, under its crop category, with its sub-crops, the product item it is sold as and the unit its harvest is counted in.</CardDescription>
                </CardHeading>
                {canManage && (
                  <Button size="sm" onClick={() => (window.location.hash = routeHash(crop.crop_key, "crop-setup"))}>
                    <Sprout className="h-4 w-4" /> Add a crop
                  </Button>
                )}
              </CardHeaderRow>
              <CardContent>
                <FieldCropsPanel
                  canEdit={canManage}
                  onChanged={() => { loadTree(); void load(); }}
                  section={crop.name}
                  sectionCrops={sectionCrops ? sectionCrops.map((c) => c.name) : null}
                  onSectionCropsChange={(next) => setSectionCropsState(next.map((n) => ({ name: n, crop_name: cropLabel(n) })))}
                />
              </CardContent>
            </Card>
          </TabsContent>
        )}

        <TabsContent value="properties" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Crop properties</CardTitle>
                <CardDescription>What each crop in this crop group does. Each tick unlocks only its own settings, and the pages that need it.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!sectionCrops ? (
                sectionCropsFailure ? <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{sectionCropsFailure}</p> : <RowsSkeleton rows={4} />
              ) : sectionCrops.length === 0 ? (
                <p className="text-[13px] text-[var(--sd-muted)]">
                  No crops are placed in {crop.name} yet.{canManage ? " Place them in the Crops tab or the setup wizard." : ""}
                </p>
              ) : (
                <div className="flex min-w-0 flex-col gap-4">
                  <div role="tablist" aria-label="Crop" className="flex flex-wrap gap-1.5">
                    {sectionCrops.map((c) => (
                      <button
                        key={c.name}
                        type="button"
                        role="tab"
                        aria-selected={shownPropCrop === c.name}
                        onClick={() => setPropCrop(c.name)}
                        className={cn(
                          "rounded-full border px-3 py-1 text-[12.5px]",
                          shownPropCrop === c.name ? "border-[var(--sd-ink)] bg-[var(--sd-ink)] text-[var(--sd-card)]" : "border-[var(--sd-line)] text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)]",
                        )}
                      >
                        {c.crop_name}
                      </button>
                    ))}
                  </div>
                  {shownPropCrop && <CropPropertiesEditor key={shownPropCrop} fieldCrop={shownPropCrop} mode="full" catalog={catalog} />}
                </div>
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="sampling" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Sampling</CardTitle>
                <CardDescription>The sampling types and methods of the farm, and which of them each crop in this crop group uses.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!sectionCrops ? (
                sectionCropsFailure ? <p role="alert" className="text-[13px] text-[var(--sd-sev-high)]">{sectionCropsFailure}</p> : <RowsSkeleton rows={4} />
              ) : (
                tab === "sampling" && (
                  <SamplingSetup
                    crops={sectionCrops}
                    selected={samplingCrop}
                    onSelect={setSamplingCrop}
                    empty={`No crops are placed in ${crop.name} yet.${canManage ? " Place them in the Crops tab or the setup wizard." : ""}`}
                  />
                )
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="rules" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Activity rules</CardTitle>
                <CardDescription>What a stage or the harvest date forbids. Block refuses the work; Warn needs a reason and is flagged to the manager.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!rules || !varieties ? (
                <RowsSkeleton rows={4} />
              ) : (
                <RulesPanel crop={crop.name} rules={visibleRules} varieties={varieties} operations={opOptions} canEdit={canManage} onChanged={load} />
              )}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="labour" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Labour</CardTitle>
                <CardDescription>What the farm calls its casual workers, and how their work is checked: the Work Management link, duplicate and backdating guards, and attendance. Pay is made in HR / Work Management; each activity's rate per unit (Activities) is a yardstick only.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              <LabourPayPanel canEdit={canManage} />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="forecast" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Forecast</CardTitle>
                <CardDescription>
                  How each crop's weekly forecast is worked out. A method missing its inputs cannot be picked; hover it to see what is
                  missing. Open a crop to set a variety apart.
                </CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>{tab === "forecast" && <ForecastMethodsPanel />}</CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="model" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Crop model</CardTitle>
                <CardDescription>The figures the forecasts, pick plans and crate counts are built on. Change one here and every page follows.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              <CropModelPanel crop={crop.name} canEdit={canManage} />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="links" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Unit links</CardTitle>
                <CardDescription>Each unit needs a cost centre and a warehouse of the same name, so chemicals issued to it are costed to it. Accounts assign the cost centre; production never creates one.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              <BlockLinksPanel crop={crop.name} unitLabel={UNIT} query={q} />
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="bands" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Bands</CardTitle>
                <CardDescription>The thresholds that colour KPIs on every page: forecast error, estimate accuracy and irrigation.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              <BandsPanel canEdit={canManage} />
            </CardContent>
          </Card>
        </TabsContent>
      </PageShell>
    </Tabs>
  );
}
