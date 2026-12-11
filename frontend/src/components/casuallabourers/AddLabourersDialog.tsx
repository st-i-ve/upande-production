import { useDraftFields } from "@/hooks/useDialogDraft";
import { DraftBar } from "@/components/DraftBar";
import { useEffect, useMemo, useState } from "react";
import { useToast } from "@/components/Toast";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { SearchPicker } from "@/components/ui/search-picker";
import { SearchInput } from "@/components/SearchInput";
import { isError } from "@/lib/frappe";
import { addLabourers, candidateEmployees, getSupervisorOptions, listTeams, type Candidate } from "@/lib/labourers-api";
import { cn } from "@/lib/utils";
import { labourTerm, labourWords } from "../../lib/labour-term";

/** The designation the list starts on: the farm's word, singular ("Casual Labourer", "Value Adder"). */
const defaultDesignation = () => labourTerm().singular;

/** Pick any number of existing Employees to put on the casual labour roster. The list is filtered
 *  by department and designation (default: the farm's labour term, e.g. Casual Labourer) and searchable; people already on the
 *  roster are not offered. They may join one existing production team on the way in. */
export function AddLabourersDialog({
  open,
  onOpenChange,
  onAdded,
  crop,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onAdded: () => void;
  /** The crop group whose production teams are offered (teams for every crop group are offered too). */
  crop?: string | null;
}) {
  const toast = useToast();
  const [people, setPeople] = useState<Candidate[] | null>(null);
  const [departments, setDepartments] = useState<string[]>([]);
  const [designations, setDesignations] = useState<string[]>([]);
  const [department, setDepartment] = useState("");
  const [designation, setDesignation] = useState(defaultDesignation);
  const [search, setSearch] = useState("");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [supervisor, setSupervisor] = useState("");
  const [team, setTeam] = useState("");
  const [teams, setTeams] = useState<{ value: string; label: string }[]>([]);
  const [sups, setSups] = useState<{ value: string; label: string }[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setPicked(new Set());
    setSupervisor("");
    setTeam("");
    let live = true;
    void getSupervisorOptions().then((r) => {
      if (live && Array.isArray(r)) setSups(r.map((x) => ({ value: x.name, label: `${x.employee_name} (${x.name})` })));
    });
    void listTeams({ crop }).then((r) => {
      if (live && !isError(r)) setTeams(r.teams.map((t) => ({ value: t.name, label: t.team_name })));
    });
    return () => {
      live = false;
    };
  }, [open, crop]);

  const draft = useDraftFields({
    key: "add-labourers",
    open,
    fields: { department: [department, setDepartment], designation: [designation, setDesignation], search: [search, setSearch], picked: [[...picked], (a: string[]) => setPicked(new Set(a))], supervisor: [supervisor, setSupervisor], team: [team, setTeam] },
  });
  useEffect(() => {
    if (!open) return;
    let live = true;
    const t = setTimeout(() => {
      void candidateEmployees({ search, department, designation }).then((r) => {
        if (!live) return;
        if (isError(r)) {
          setError(r.error);
          setPeople([]);
          return;
        }
        setError(null);
        setPeople(r.people);
        setDepartments(r.departments);
        setDesignations(r.designations);
      });
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [open, search, department, designation]);

  const list = people ?? [];
  const allShown = list.length > 0 && list.every((p) => picked.has(p.name));
  const toggle = (id: string) =>
    setPicked((s) => {
      const n = new Set(s);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  const toggleAll = () =>
    setPicked((s) => {
      const n = new Set(s);
      for (const p of list) {
        if (allShown) n.delete(p.name);
        else n.add(p.name);
      }
      return n;
    });
  const designationOptions = useMemo(() => designations.map((d) => ({ value: d, label: d })), [designations]);

  async function add() {
    setBusy(true);
    const r = await addLabourers([...picked], supervisor || null, team || null);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(`${r.added.length} labourer${r.added.length === 1 ? "" : "s"} added to the roster.`);
    onOpenChange(false);
    draft.clear();
    onAdded();
  }

  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent className="max-w-3xl">
        <DialogHeader>
          <DialogTitle>Add {labourWords().plural}</DialogTitle>
          <DialogDescription>
            Choose people from the Employee list. Filter by department or designation, then tick as many as you need.
          </DialogDescription>
        </DialogHeader>
        <DraftBar restored={draft.restored} onDiscard={draft.discard} />

        <div className="flex flex-wrap items-center gap-2">
          <SearchInput size="md" value={search} onChange={setSearch} placeholder="Search employees" className="w-56" />
          <Picker
            label="Designation"
            value={designation}
            onChange={setDesignation}
            options={designationOptions}
            clearable
            clearLabel="All designations"
            placeholder="All designations"
            className="w-48"
          />
          <Picker
            label="Department"
            value={department}
            onChange={setDepartment}
            options={departments}
            clearable
            clearLabel="All departments"
            placeholder="All departments"
            className="w-48"
          />
        </div>

        <div className="max-h-[340px] overflow-y-auto rounded-[var(--sd-radius-lg)] bg-[var(--sd-bg-soft)] shadow-[var(--sd-shadow-inset)]">
          <label className="flex cursor-pointer items-center gap-3 border-b border-[var(--sd-line)] px-4 py-2 text-[12.5px] font-medium text-[var(--sd-muted)]">
            <input type="checkbox" checked={allShown} onChange={toggleAll} disabled={!list.length} aria-label="Select all shown" />
            Select all shown ({list.length})
          </label>
          {people == null ? (
            <p className="px-4 py-6 text-[13px] text-[var(--sd-muted)]">Loading employees…</p>
          ) : error ? (
            <p className="px-4 py-6 text-[13px] text-[var(--sd-muted)]">{error}</p>
          ) : list.length === 0 ? (
            <p className="px-4 py-6 text-[13px] text-[var(--sd-muted)]">
              No employees to add with these filters. People already on the roster are not listed.
            </p>
          ) : (
            <ul className="divide-y divide-[var(--sd-line-soft)]">
              {list.map((p) => (
                <li key={p.name}>
                  <label
                    className={cn(
                      "flex cursor-pointer items-center gap-3 px-4 py-2 text-[13px] hover:bg-[var(--sd-card)]",
                      picked.has(p.name) && "bg-[var(--sd-card)]",
                    )}
                  >
                    <input type="checkbox" checked={picked.has(p.name)} onChange={() => toggle(p.name)} aria-label={p.employee_name} />
                    <span className="min-w-0 flex-1 truncate font-medium text-[var(--sd-ink)]">{p.employee_name}</span>
                    <span className="text-[12px] text-[var(--sd-muted)]">{[p.designation, p.department].filter(Boolean).join(" · ")}</span>
                    <span className="w-24 text-right text-[11.5px] tabular-nums text-[var(--sd-quiet)]">{p.name}</span>
                  </label>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="al-sup">Default supervisor (optional)</Label>
            <SearchPicker id="al-sup" label="Default supervisor" value={supervisor} onChange={setSupervisor} options={sups} placeholder="Choose a supervisor…" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="al-team">Production team (optional)</Label>
            <Picker
              id="al-team"
              label="Production team"
              value={team}
              onChange={setTeam}
              options={teams}
              clearable
              clearLabel={teams.length ? "No team" : "No teams yet"}
              disabled={!teams.length}
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3">
          <span className="text-[13px] text-[var(--sd-muted)]">{picked.size} selected</span>
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
              Cancel
            </Button>
            <Button onClick={() => void add()} disabled={busy || picked.size === 0}>
              {busy ? "Adding…" : `Add ${picked.size || ""} to roster`.replace("  ", " ")}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
