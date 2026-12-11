import { useCallback, useEffect, useState } from "react";
import { RowsSkeleton } from "@/components/Loading";
import { useToast } from "@/components/Toast";
import { WmGapsList, WorkManagementBanner, hasGaps } from "@/components/WorkManagementBanner";
import { LabourTermForm } from "@/components/settings/LabourTermForm";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { Switch } from "@/components/ui/switch";
import { isError } from "@/lib/frappe";
import { shortDate } from "@/lib/format";
import type { LabourTerm } from "@/lib/labour-term";
import {
  disconnectWorkManagement,
  getLabourSettings,
  saveLabourSettings,
  wmBridgeStatus,
  type LabourModeStatus,
  type LabourSettings,
  type WmBridgeStatus,
} from "@/lib/labourpay-api";

/** The one-line state of the labour connection, in plain words. */
export function modeLine(s: Pick<LabourModeStatus, "wm_installed" | "connected" | "connected_on" | "connected_by">): string {
  if (s.connected) {
    const when = s.connected_on ? ` on ${shortDate(s.connected_on.slice(0, 10))}` : "";
    const who = s.connected_by ? ` by ${s.connected_by}` : "";
    return `Labour: Work Management — connected${when}${who}. Production sends its plan tasks there and reads back what was done`;
  }
  if (s.wm_installed) return "Labour: Built-in — production records labour itself. Work Management is installed but not connected";
  return "Labour: Built-in — Work Management is not installed, production records labour on its own";
}

type Draft = Record<string, string>;

const toDraft = (s: LabourSettings): Draft => ({
  duplicate_rule: s.duplicate_rule ?? "",
  multiple_jobs_per_day: s.multiple_jobs_per_day ?? "",
  attendance_required: String(Number(s.attendance_required) ? 1 : 0),
  attendance_source: s.attendance_source ?? "",
  max_backdate_days: String(s.max_backdate_days ?? 0),
});

const SELECTS: { key: string; label: string; help: string }[] = [
  { key: "duplicate_rule", label: "Duplicate work", help: "What happens when the same person, day, operation and block is keyed twice. Block refuses it, Warn lets it through with a message, Off ignores it." },
  { key: "multiple_jobs_per_day", label: "Several jobs in one day", help: "Whether one person may be recorded on different jobs in the same day. Warn allows it but tells the supervisor." },
  { key: "attendance_source", label: "Attendance source", help: "Where attendance comes from when it is required: marked in production, read from HRMS Attendance, or either." },
];

/**
 * The Labour settings: what the farm calls its casual workers, the Work Management connection (connect / disconnect, the setup gaps), the guards on
 * keyed work and where attendance comes from. Managers edit; others read. Values come from the server together
 * with the allowed choices for each dropdown. Pay and rates are not here: Work Management keeps them.
 */
export function LabourPayPanel({ canEdit }: { canEdit: boolean }) {
  const toast = useToast();
  const [status, setStatus] = useState<WmBridgeStatus | null>(null);
  const [confirmOff, setConfirmOff] = useState(false);
  const [disconnecting, setDisconnecting] = useState(false);
  const [options, setOptions] = useState<Record<string, string[]>>({});
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saved, setSaved] = useState<Draft | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [term, setTerm] = useState<LabourTerm | null>(null);

  const apply = useCallback((s: LabourSettings) => {
    const d = toDraft(s);
    setDraft(d);
    setSaved(d);
    setOptions(s.options ?? {});
    if (s.term) setTerm(s.term);
  }, []);

  useEffect(() => {
    let live = true;
    void Promise.all([wmBridgeStatus(), getLabourSettings()]).then(([m, s]) => {
      if (!live) return;
      if (!isError(m)) setStatus(m);
      else if (!isError(s) && s.mode) setStatus(s as WmBridgeStatus); // the settings carry the connection too
      if (isError(s)) {
        setFailure(s.error);
        return;
      }
      apply(s);
    });
    return () => {
      live = false;
    };
  }, [apply]);

  if (failure) return <p role="alert" className="text-[13px] text-[var(--sd-muted)]">{failure}</p>;
  if (!draft) return <RowsSkeleton rows={5} />;

  const set = (k: string, v: string) => setDraft((d) => (d ? { ...d, [k]: v } : d));
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);

  async function disconnect() {
    setDisconnecting(true);
    const r = await disconnectWorkManagement();
    setDisconnecting(false);
    setConfirmOff(false);
    if (isError(r)) return void toast(r.error, "error");
    setStatus((prev) => ({ ...prev, ...r }));
    toast("Disconnected. Production records labour itself again.");
  }

  async function save() {
    if (!draft) return;
    setSaving(true);
    const values: Record<string, unknown> = {
      ...draft, // labour_mode is never sent: it changes only by connect / disconnect
      attendance_required: Number(draft.attendance_required),
      max_backdate_days: Number(draft.max_backdate_days) || 0,
    };
    const r = await saveLabourSettings(values);
    setSaving(false);
    if (isError(r)) return void toast(r.error, "error");
    apply(r);
    toast("Labour settings saved.");
  }

  const field = (key: string, label: string, help: string, control: React.ReactNode) => (
    <div key={key} className="flex flex-col gap-1.5">
      <Label htmlFor={`lp-${key}`}>{label}</Label>
      {control}
      <p className="text-[12px] text-[var(--sd-quiet)]">{help}</p>
    </div>
  );

  return (
    <div className="space-y-5" data-testid="labour-pay-panel">
      {term && (
        <section aria-label="Labour term">
          <LabourTermForm term={term} canEdit={canEdit} onSaved={setTerm} />
        </section>
      )}
      {status && (
        <section data-testid="wm-connection" aria-label="Work Management connection" className="flex flex-col gap-3">
          <div role="status" className="flex flex-wrap items-center gap-3 rounded-[var(--sd-radius-toast)] bg-[var(--sd-bg-soft)] px-4 py-3 text-[13px] font-medium text-[var(--sd-ink)]">
            <span className="min-w-0 flex-1">{modeLine(status)}</span>
            {status.connected && status.can_manage && (
              <Button type="button" size="sm" variant="outline" onClick={() => setConfirmOff(true)}>
                Disconnect
              </Button>
            )}
          </div>
          {status.connected ? null : <WorkManagementBanner status={status} showGaps={false} onChange={(next) => setStatus(next)} />}
          {status.wm_installed && hasGaps(status) && <WmGapsList gaps={status} className="px-1" />}
        </section>
      )}
      <Dialog open={confirmOff} onOpenChange={(o) => !o && !disconnecting && setConfirmOff(false)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Disconnect Work Management?</DialogTitle>
            <DialogDescription>
              Production goes back to recording labour itself: who did each task on the plan, attendance and labour approvals.
              What was already sent stays in Work Management.
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setConfirmOff(false)} disabled={disconnecting}>
              Cancel
            </Button>
            <Button type="button" disabled={disconnecting} onClick={() => void disconnect()}>
              {disconnecting ? "Disconnecting…" : "Disconnect"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <div className="grid gap-5 md:grid-cols-2">
        {SELECTS.map((f) =>
          field(
            f.key,
            f.label,
            f.help,
            <Picker id={`lp-${f.key}`} label={f.label} value={draft[f.key] ?? ""} onChange={(v) => set(f.key, v)} options={options[f.key] ?? []} disabled={!canEdit} />,
          ),
        )}
        {field(
          "max_backdate_days",
          "Backdating limit (days)",
          "How many days back work may be keyed. 0 means no limit. Future dates are always refused.",
          <Input id="lp-max_backdate_days" type="number" min="0" step="1" value={draft.max_backdate_days} disabled={!canEdit} onChange={(e) => set("max_backdate_days", e.target.value)} />,
        )}
        {field(
          "attendance_required",
          "Attendance required",
          "When on, work can only be keyed for a day the person was marked Present or Half Day.",
          <Switch id="lp-attendance_required" aria-label="Attendance required" checked={draft.attendance_required === "1"} disabled={!canEdit} onCheckedChange={(v) => set("attendance_required", v ? "1" : "0")} />,
        )}
      </div>
      {canEdit && (
        <div className="flex justify-end">
          <Button type="button" onClick={() => void save()} disabled={!dirty || saving}>
            {saving ? "Saving" : "Save labour settings"}
          </Button>
        </div>
      )}
    </div>
  );
}
