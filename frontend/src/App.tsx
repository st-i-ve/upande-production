import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useState } from "react";
import { CropSwitcher } from "@/components/CropSwitcher";
import { AppSidebar } from "@/components/AppSidebar";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ToastProvider } from "@/components/Toast";
import { PageSkeleton } from "@/components/Loading";
import { Page } from "@/components/PageShell";
import { Button } from "@/components/ui/button";
import { CropProvider, useCrops, useCurrentCrop } from "@/lib/crops";
import { useSectionScope } from "@/lib/crop-scope";
import { filterQuery } from "@/lib/use-farm-block-filter";
import { approvalCounts, type ApprovalCounts } from "@/lib/approvals-api";
import { isError } from "@/lib/frappe";
import { landingView, viewAllowed } from "@/lib/nav";
import { RecordHost } from "@/components/record/RecordHost";
import { replaceRoute, useRoute, type View } from "@/lib/router";
import { sectionLayout, type SectionLayout } from "@/lib/properties";

/**
 * Every chunk's loader, kept so they can be warmed after first paint.
 *
 * SWITCHING PAGES SHOULD BE WAITING FOR DATA, NOT FOR CODE. Lazy routes mean
 * first paint never pulls the whole app down a rural line — which is right —
 * but it also meant every first visit to a screen stopped on a bare "Loading…"
 * while its JavaScript arrived, and only THEN started asking for the farm's
 * figures. Two waits, one of them invisible to the skeletons built for the
 * other.
 *
 * So the chunks are fetched quietly once the first page is up and the browser
 * is idle. By the time anybody clicks, the code is in cache and the only thing
 * left to wait for is the data — which is what the skeletons are for.
 */
const CHUNKS: Array<() => Promise<unknown>> = [];

function page<T extends React.ComponentType<Record<string, never>>>(
  load: () => Promise<{ default: T }>,
) {
  CHUNKS.push(load);
  return lazy(load);
}

/** Pull every route's code in the background, gently and only once. */
function warmChunks() {
  let warmed = false;
  return () => {
    if (warmed) return;
    warmed = true;
    const idle =
      (window as unknown as { requestIdleCallback?: (fn: () => void) => void })
        .requestIdleCallback || ((fn: () => void) => window.setTimeout(fn, 400));
    idle(() => {
      // One at a time: a rural connection asked for twenty chunks at once
      // serves the one the operator is waiting for last.
      void CHUNKS.reduce(
        (queue, load) => queue.then(() => load().then(() => undefined, () => undefined)),
        Promise.resolve(),
      );
    });
  };
}

const warm = warmChunks();

// Each built page is loaded lazily, so first paint never pulls the whole app
// and the next slices can add pages without growing it.
const Overview = page(() => import("@/pages/Overview").then((m) => ({ default: m.Overview })));
const Units = page(() => import("@/pages/Units").then((m) => ({ default: m.Units })));
const Cycles = page(() => import("@/pages/Cycles").then((m) => ({ default: m.Cycles })));
const Plan = page(() => import("@/pages/Plan").then((m) => ({ default: m.Plan })));
const CasualLabourers = page(() =>
  import("@/pages/CasualLabourers").then((m) => ({ default: m.CasualLabourers })),
);
const Supervisors = page(() => import("@/pages/Supervisors").then((m) => ({ default: m.Supervisors })));
const Attendance = page(() => import("@/pages/Attendance").then((m) => ({ default: m.Attendance })));
const Costs = page(() => import("@/pages/Costs").then((m) => ({ default: m.Costs })));
const Forecast = page(() => import("@/pages/Forecast").then((m) => ({ default: m.Forecast })));
const Settings = page(() => import("@/pages/Settings").then((m) => ({ default: m.Settings })));
const Approvals = page(() => import("@/pages/Approvals").then((m) => ({ default: m.Approvals })));
const CoverageMap = page(() =>
  import("@/pages/CoverageMap").then((m) => ({ default: m.CoverageMap })),
);
const Outlook = page(() => import("@/pages/Outlook").then((m) => ({ default: m.Outlook })));
const BlockForecast = page(() =>
  import("@/pages/BlockForecast").then((m) => ({ default: m.BlockForecast })),
);
const HarvestCalendar = page(() =>
  import("@/pages/HarvestCalendar").then((m) => ({ default: m.HarvestCalendar })),
);
const PickingPlan = page(() =>
  import("@/pages/PickingPlan").then((m) => ({ default: m.PickingPlan })),
);
const Irrigation = page(() => import("@/pages/Irrigation").then((m) => ({ default: m.Irrigation })));
const Grading = page(() => import("@/pages/Grading").then((m) => ({ default: m.Grading })));
const DryMatter = page(() =>
  import("@/pages/DryMatter").then((m) => ({ default: m.DryMatter })),
);

const BedsOverview = page(() => import("@/pages/beds/BedsOverview").then((m) => ({ default: m.BedsOverview })));
const BedUnits = page(() => import("@/pages/beds/BedUnits").then((m) => ({ default: m.BedUnits })));
const BedCycles = page(() => import("@/pages/beds/BedUnits").then((m) => ({ default: m.BedCycles })));
const Protocols = page(() => import("@/pages/beds/Protocols").then((m) => ({ default: m.Protocols })));
const CutStages = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.CutStages })));
const PlanForm = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.PlanForm })));
const Harvesting = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.Harvesting })));
const PlantingCalendars = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.PlantingCalendars })));
const BedWorkOrders = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.BedWorkOrders })));
const BlockChanges = page(() => import("@/pages/beds/BedLists").then((m) => ({ default: m.BlockChanges })));
const FarmMap = page(() => import("@/pages/beds/FarmMap").then((m) => ({ default: m.FarmMap })));

const Silage = page(() => import("@/pages/Silage").then((m) => ({ default: m.Silage })));

const DryMatterMonitoring = page(() =>
  import("@/pages/DryMatterMonitoring").then((m) => ({ default: m.DryMatterMonitoring })),
);
const DryMatterTests = page(() =>
  import("@/pages/DryMatterTests").then((m) => ({ default: m.DryMatterTests })),
);

const Machines = page(() => import("@/pages/machines/Machines").then((m) => ({ default: m.Machines })));
const Allocations = page(() => import("@/pages/machines/Allocations").then((m) => ({ default: m.Allocations })));
const ScanMachine = page(() => import("@/pages/machines/ScanMachine").then((m) => ({ default: m.ScanMachine })));

// Setup (onboarding wizard / review). Not through page(): it takes props.
const loadOnboarding = () => import("@/pages/Onboarding").then((m) => ({ default: m.Onboarding }));
CHUNKS.push(loadOnboarding);
const Onboarding = lazy(loadOnboarding);

const CropSetup = page(() => import("@/pages/CropSetup").then((m) => ({ default: m.CropSetup })));

/** Reloads the bootstrap (and so the sidebar, sections and properties) after setup is saved. */
const ReloadContext = createContext<() => void>(() => undefined);

function SetupPage() {
  const { boot } = useCurrentCrop();
  const reload = useContext(ReloadContext);
  return <Onboarding boot={boot} onDone={reload} />;
}

/** A view a layout draws with its own page: the fields page, and the beds section's. */
type ByLayout = Record<SectionLayout, React.ComponentType>;

/** The page for each view. A shared view (overview, units, cycles, plan) is one route for every crop
 *  group, and the group's layout picks the page (lib/properties sectionLayout), the way a crop-dependent
 *  page is picked in the SCP app: nothing here knows a crop by name. */
const PAGES: Record<View, React.ComponentType | ByLayout> = {
  overview: { fields: Overview, beds: BedsOverview },
  units: { fields: Units, beds: BedUnits },
  cycles: { fields: Cycles, beds: BedCycles },
  plan: { fields: Plan, beds: PlanForm },
  "casual-labourers": CasualLabourers,
  supervisors: Supervisors,
  attendance: Attendance,
  costs: Costs,
  forecast: Forecast,
  settings: Settings,
  approvals: Approvals,
  map: CoverageMap,
  outlook: Outlook,
  "block-forecast": BlockForecast,
  "harvest-calendar": HarvestCalendar,
  "picking-plan": PickingPlan,
  "dry-matter": DryMatter,
  "dry-matter-monitoring": DryMatterMonitoring,
  "dry-matter-tests": DryMatterTests,
  "irrigation": Irrigation,
  "grading": Grading,
  protocols: Protocols,
  "cut-stages": CutStages,
  harvesting: Harvesting,
  "farm-map": FarmMap,
  "planting-calendars": PlantingCalendars,
  machines: Machines,
  allocations: Allocations,
  scan: ScanMachine,
  silage: Silage,
  "bed-work-orders": BedWorkOrders,
  "block-changes": BlockChanges,
  setup: SetupPage,
  "crop-setup": CropSetup,
};

/** Says why the workspace is empty, and what to do, in place of a blank page. */
function Notice({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <Page>
      <div className="flex max-w-xl flex-col items-start gap-3 rounded-[var(--sd-radius-lg)] bg-[var(--sd-card)] px-5 py-5 shadow-[var(--sd-shadow-1)]">
        <h1 className="text-[18px] font-semibold text-[var(--sd-ink)]">{title}</h1>
        {children}
      </div>
    </Page>
  );
}

export function App() {
  const state = useCrops();
  const [route, navigate] = useRoute();
  const boot = state.status === "ready" ? state.boot : null;
  const crop = boot?.crops.find((c) => c.crop_key === route.crop) ?? null;

  useEffect(warm, []);

  // Sidebar badge: pending approvals per crop, read once and whenever the page says they moved.
  const [approvals, setApprovals] = useState<ApprovalCounts | null>(null);
  const refreshApprovals = useCallback(() => {
    void approvalCounts().then((r) => {
      if (r && !isError(r)) setApprovals(r as ApprovalCounts);
    });
  }, []);
  useEffect(() => {
    refreshApprovals();
    window.addEventListener("production:approvals-changed", refreshApprovals);
    return () => window.removeEventListener("production:approvals-changed", refreshApprovals);
  }, [refreshApprovals]);
  const cropCounts = approvals?.crops.find((c) => c.crop_key === crop?.crop_key);
  // An assistant manager's badge is the work waiting for their check, not the manager's approve queue.
  const checksOnly = !!boot?.is_assistant_manager;
  const pendingApprovals = checksOnly ? (approvals?.to_check ?? 0) : (cropCounts?.pending ?? 0) + (cropCounts?.protocols_pending ?? 0) + (boot?.is_manager ? (approvals?.cycle_changes ?? 0) : 0);

  // No crop (or an unknown one) in the hash: land on the first crop's overview.
  useEffect(() => {
    if (boot && !crop && boot.crops.length) replaceRoute(boot.crops[0].crop_key, route.view);
  }, [boot, crop, route.view]);

  // A page this section (or the crop in scope) does not have: land on the section's first page,
  // keeping the filter and the scope.
  const scope = useSectionScope(crop);
  useEffect(() => {
    if (crop && !viewAllowed(route.view, crop, scope)) replaceRoute(crop.crop_key, landingView(crop), filterQuery());
  }, [crop, route.view, scope]);

  const entry = PAGES[route.view];
  const Built = "fields" in entry ? entry[sectionLayout(crop)] : entry;

  let main: React.ReactNode;
  if (state.status === "loading" || (boot && !crop && boot.crops.length)) {
    main = <PageSkeleton />;
  } else if (state.status === "error") {
    main = (
      <Notice title="Could not load Production">
        <p className="text-[13px] text-[var(--sd-muted)]">{state.error}</p>
        <Button onClick={state.reload}>Try again</Button>
      </Notice>
    );
  } else if (boot && !boot.crops.length && boot.onboarding?.needed) {
    // First run: a manager on a site with no section yet sets the farm up here.
    main = (
      <Suspense fallback={<PageSkeleton />}>
        <Onboarding boot={boot} onDone={state.reload} />
      </Suspense>
    );
  } else if (boot && !boot.crops.length && route.view === "crop-setup") {
    // No crop group yet, but the desk's "Add a crop" was followed: the wizard makes the first one.
    main = (
      <Suspense fallback={<PageSkeleton />}>
        <CropSetup />
      </Suspense>
    );
  } else if (boot && !boot.crops.length) {
    main = (
      <Notice title="No crop groups yet">
        <p className="text-[13px] text-[var(--sd-muted)]">
          Add a crop group (a Production Section in the desk) and it will appear here.
        </p>
      </Notice>
    );
  } else if (boot && crop) {
    main = (
      <ReloadContext.Provider value={state.reload}>
        <CropProvider crop={crop} boot={boot}>
          <CropSwitcher />
          <Suspense fallback={<PageSkeleton />}>
            <Built key={`${crop.crop_key}/${route.view}`} />
          </Suspense>
        </CropProvider>
      </ReloadContext.Provider>
    );
  }

  return (
    <TooltipProvider delayDuration={200}>
      <ToastProvider>
        <SidebarProvider>
          <AppSidebar
            crop={crop}
            view={route.view}
            onNavigate={navigate}
            scope={scope}
            pendingApprovals={pendingApprovals}
            plugins={boot?.plugin_nav ?? []}
            canManage={!!boot?.can_manage}
          />
          {/* min-w-0 so a wide table inside the workspace scrolls in its own box
              instead of refusing to shrink and pushing the page sideways. */}
          <SidebarInset className="min-w-0">{main}</SidebarInset>
        </SidebarProvider>
        {/* Rows of the beds pages open the record here, not in the desk (?open=<doctype>/<name>). */}
        <RecordHost />
      </ToastProvider>
    </TooltipProvider>
  );
}
