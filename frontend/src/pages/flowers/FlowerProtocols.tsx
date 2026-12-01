import { useCallback, useEffect, useMemo, useState } from "react";
import { Lock } from "lucide-react";
import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { FilterSelect } from "@/components/FilterSelect";
import { KpiCard } from "@/components/KpiCard";
import { RowsSkeleton, firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { SearchInput } from "@/components/SearchInput";
import { useToast } from "@/components/Toast";
import { CATEGORIES, OperationsTable } from "@/components/settings/OperationsTable";
import { ProtocolsList, type ProtocolActions } from "@/components/settings/ProtocolsList";
import { Card, CardContent, CardDescription, CardHeaderRow, CardHeading, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { listOperations, type Row } from "@/lib/api";
import {
  approveProtocol,
  listProtocolFamilies,
  newVersion,
  saveProtocolDraft,
  sendBackProtocol,
  submitForApproval,
  type ProtocolFamily, retireProtocol, unretireProtocol } from "@/lib/protocols-api";
import { APPROVALS_CHANGED } from "@/pages/Approvals";
import { useCurrentCrop, viewLabel } from "@/lib/crops";
import { isError } from "@/lib/frappe";
import { matchesQuery } from "@/lib/utils";

/**
 * A flower crop's Protocols: the same screen the other crops have in Settings (key activities, then cultural
 * and capital ones, versioned and approved by a manager), over the crop's Production Protocols, with the
 * Activities (Field Operations) they are made of. Growing cycles, grades and losses are crop material
 * planning and are not shown here.
 */
export function FlowerProtocols() {
  const crop = useCurrentCrop();
  const toast = useToast();
  const canManage = crop.boot.can_manage;
  const canSeePay = crop.boot.can_see_pay;
  const [tab, setTab] = useState("protocols");
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [ops, setOps] = useState<Row[] | null>(null);
  const [protocols, setProtocols] = useState<ProtocolFamily[] | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    const [o, p] = await Promise.all([listOperations(crop.name), listProtocolFamilies(crop.name)]);
    setLoading(false);
    if (isError(o)) toast(o.error, "error");
    if (isError(p)) toast(p.error, "error");
    setOps(isError(o) ? [] : (o.rows ?? []));
    setProtocols(isError(p) ? [] : (p.families ?? []));
  }, [crop.name, toast]);

  useEffect(() => {
    setOps(null);
    setProtocols(null);
    void load();
  }, [load]);

  const protocolOps = useMemo(
    () => (ops ?? []).map((o) => ({ value: String(o.name), label: String(o.operation_name ?? o.name), type: String(o.activity_type ?? "Cultural") })),
    [ops],
  );
  const visibleProtocols = useMemo(
    () => (protocols ?? []).filter((p) => !q || matchesQuery(`${p.label} ${p.item ?? ""}`, q)),
    [protocols, q],
  );
  const steps = useMemo(
    () =>
      (protocols ?? []).reduce((t, p) => {
        const v = p.versions.find((x) => x.name === p.active) ?? p.versions[0];
        return t + (v ? (v.key_activities?.length ?? 0) + (v.cultural_activities?.length ?? 0) : 0);
      }, 0),
    [protocols],
  );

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
      saveDraft: (v, tables) => void run(saveProtocolDraft({ name: v.name, ...tables }), "Draft saved."),
      retire: (v, reason) => void run(retireProtocol(v.name, reason), "Retired. New cycles and plans no longer use it."),
      unretire: (v) => void run(unretireProtocol(v.name), "Un-retired. This version is active again."),
    }),
    [run],
  );

  const first = firstLoad(loading, !!ops && !!protocols);
  const dirty = !!q || !!category;
  const categories = useMemo(() => {
    const seen = new Set((ops ?? []).map((o) => String(o.category ?? "")).filter(Boolean));
    return CATEGORIES.filter((c) => seen.has(c)).concat([...seen].filter((c) => !CATEGORIES.includes(c)));
  }, [ops]);

  return (
    <Tabs value={tab} onValueChange={setTab} className="flex min-w-0 flex-1 flex-col">
      <PageShell
        title={viewLabel("protocols", crop)}
        eyebrow={crop.name}
        tab={tab}
        description={`The key and cultural activities each ${crop.name.toLowerCase()} variety is grown by.`}
        tabs={
          <TabsList>
            <TabsTrigger value="protocols">Protocols</TabsTrigger>
            <TabsTrigger value="operations">Activities</TabsTrigger>
          </TabsList>
        }
        filters={[
          {
            key: "q",
            node: <SearchInput size="md" value={q} onChange={setQ} placeholder={tab === "protocols" ? "Search protocols" : "Search activities"} className="w-52" />,
          },
          {
            key: "category",
            tabs: ["operations"],
            node: <FilterSelect label="Category" value={category} onChange={setCategory} options={categories} allLabel="All categories" />,
          },
        ]}
        actions={
          <>
            <ClearFiltersPill active={dirty} onClear={() => { setQ(""); setCategory(""); }} />
            <RefreshButton onClick={load} loading={loading} label="the protocols" />
          </>
        }
      >
        {!canManage && (
          <div role="note" className="flex items-center gap-2.5 rounded-[var(--sd-radius-toast)] bg-[var(--sd-alert-info)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            <Lock className="h-4 w-4 shrink-0 text-[var(--sd-quiet)]" />
            You can read these protocols but not change them.
          </div>
        )}

        <div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
          <KpiCard loading={first} label="Protocols" value={protocols?.length ?? 0} hint={`${steps} activities in all`} />
          <KpiCard loading={first} label="Activities" value={ops?.length ?? 0} hint="defined for this crop" />
          <KpiCard loading={first} label="Waiting for approval" value={(protocols ?? []).filter((p) => p.has_pending).length} hint="protocols with a pending version" />
        </div>

        <TabsContent value="protocols" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Protocols</CardTitle>
                <CardDescription>Repeating work schedules, versioned. Only the active version plans work; changes need a manager's approval.</CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!protocols ? <RowsSkeleton rows={4} /> : <ProtocolsList families={visibleProtocols} operations={protocolOps} canPlan={crop.boot.can_plan} canManage={canManage} actions={actions} />}
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="operations" className="mt-0">
          <Card>
            <CardHeaderRow>
              <CardHeading>
                <CardTitle>Activities</CardTitle>
                <CardDescription>
                  The activities protocols are made of. Mark each as a key or a cultural activity.
                </CardDescription>
              </CardHeading>
            </CardHeaderRow>
            <CardContent>
              {!ops ? (
                <RowsSkeleton rows={6} />
              ) : (
                <OperationsTable crop={crop.name} rows={ops} canEdit={canManage} canSeePay={canSeePay} onSaved={load} query={q} category={category} />
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </PageShell>
    </Tabs>
  );
}
