import { useMemo, useState } from "react";
import { Trash2 } from "lucide-react";
import { useToast } from "@/components/Toast";
import { ChipPicker } from "@/components/casuallabourers/ChipPicker";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Picker } from "@/components/ui/picker";
import { SearchPicker, type SearchOption } from "@/components/ui/search-picker";
import { Switch } from "@/components/ui/switch";
import { isError } from "@/lib/frappe";
import { deleteTeam, saveTeam, type ProductionTeam } from "@/lib/labourers-api";

/** A person who can be put in a team or lead one. */
export interface TeamPerson {
  employee: string;
  employee_name: string;
}

const personOption = (p: TeamPerson): SearchOption => ({ value: p.employee, label: `${p.employee_name} (${p.employee})`, short: p.employee_name });

/** Create or edit a production team in a modal: name, on/off, farm and crop group (blank = every one), leader
 *  and members picked from the roster. Delete sits at the bottom. `canEdit` false shows it read-only. */
export function TeamDialog({
  team,
  roster,
  leaders = [],
  farms,
  crops,
  defaultCrop,
  defaultFarm,
  canEdit,
  onClose,
  onSaved,
}: {
  /** null to create one. */
  team: ProductionTeam | null;
  /** The casual labour roster: who can be a member. */
  roster: TeamPerson[];
  /** Others who may lead a team (supervisors); the roster may lead too. */
  leaders?: TeamPerson[];
  farms: string[];
  crops: string[];
  defaultCrop?: string | null;
  defaultFarm?: string | null;
  canEdit: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const toast = useToast();
  const [teamName, setTeamName] = useState(team?.team_name ?? "");
  const [enabled, setEnabled] = useState(team ? team.enabled : true);
  const [farm, setFarm] = useState(team ? team.farm ?? "" : defaultFarm ?? "");
  const [crop, setCrop] = useState(team ? team.crop ?? "" : defaultCrop ?? "");
  const [leader, setLeader] = useState(team?.team_leader ?? "");
  const [members, setMembers] = useState<string[]>(team?.members.map((m) => m.employee) ?? []);
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // Members already in the team stay listed even when they are no longer on the roster.
  const memberOptions = useMemo(() => {
    const seen = new Set<string>();
    const out: SearchOption[] = [];
    for (const p of [...roster, ...(team?.members ?? [])]) {
      if (seen.has(p.employee)) continue;
      seen.add(p.employee);
      out.push(personOption(p));
    }
    return out;
  }, [roster, team]);
  const leaderOptions = useMemo(() => {
    const seen = new Set<string>();
    const out: SearchOption[] = [{ value: "", label: "No leader" }];
    const current = team?.team_leader ? [{ employee: team.team_leader, employee_name: team.team_leader_name || team.team_leader }] : [];
    for (const p of [...leaders, ...roster, ...current]) {
      if (seen.has(p.employee)) continue;
      seen.add(p.employee);
      out.push(personOption(p));
    }
    return out;
  }, [leaders, roster, team]);
  const farmOptions = useMemo(() => [...new Set([...farms, ...(team?.farm ? [team.farm] : [])])], [farms, team]);
  const cropOptions = useMemo(() => [...new Set([...crops, ...(team?.crop ? [team.crop] : [])])], [crops, team]);

  async function save() {
    if (!teamName.trim()) {
      toast("Give the team a name.", "error");
      return;
    }
    setBusy(true);
    const r = await saveTeam({ name: team?.name ?? null, team_name: teamName.trim(), enabled, farm, crop, team_leader: leader, members });
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(team ? "Team saved." : "Team added.");
    onSaved();
    onClose();
  }

  async function remove() {
    if (!team) return;
    setBusy(true);
    const r = await deleteTeam(team.name);
    setBusy(false);
    if (isError(r)) {
      toast(r.error, "error");
      return;
    }
    toast(`${team.team_name} deleted.`);
    onSaved();
    onClose();
  }

  const ro = !canEdit;
  return (
    <Dialog open onOpenChange={(o) => !o && !busy && onClose()}>
      <DialogContent className="max-w-2xl" aria-describedby="team-desc">
        <DialogHeader>
          <DialogTitle>{team ? team.team_name : "New production team"}</DialogTitle>
          <DialogDescription id="team-desc">
            People picked together when recording who did a task. A person can be in more than one team.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="team-name">Team name</Label>
            <Input id="team-name" value={teamName} onChange={(e) => setTeamName(e.target.value)} disabled={ro} placeholder="e.g. Pruning team A" />
          </div>
          <label className="flex items-center gap-2 self-end pb-2 text-[13px] text-[var(--sd-muted)]">
            In use
            <Switch aria-label="In use" checked={enabled} onCheckedChange={setEnabled} disabled={ro} />
          </label>
        </div>

        <div className="grid gap-3 sm:grid-cols-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="team-crop">Crop group</Label>
            <Picker id="team-crop" label="Crop group" value={crop} onChange={setCrop} options={cropOptions} clearable clearLabel="Every crop group" disabled={ro} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="team-farm">Farm</Label>
            <Picker id="team-farm" label="Farm" value={farm} onChange={setFarm} options={farmOptions} clearable clearLabel="Every farm" disabled={ro} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="team-leader">Team leader</Label>
            {ro ? (
              <p className="py-2 text-[13px] text-[var(--sd-ink)]">{team?.team_leader_name || team?.team_leader || "—"}</p>
            ) : (
              <SearchPicker id="team-leader" label="Team leader" value={leader} onChange={setLeader} options={leaderOptions} placeholder="No leader" />
            )}
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="team-members">Members ({members.length})</Label>
          <ChipPicker
            id="team-members"
            label="Members"
            value={members}
            onChange={setMembers}
            options={memberOptions}
            placeholder="Add a person by name or ID…"
            empty="No members yet."
            disabled={ro}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--sd-line)] pt-3">
          {team && canEdit ? (
            confirmDelete ? (
              <div className="flex items-center gap-2 text-[13px] text-[var(--sd-ink)]">
                Delete this team?
                <Button size="sm" variant="outline" onClick={() => void remove()} disabled={busy}>
                  Yes, delete
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirmDelete(false)} disabled={busy}>
                  Keep
                </Button>
              </div>
            ) : (
              <Button size="sm" variant="outline" onClick={() => setConfirmDelete(true)} disabled={busy}>
                <Trash2 className="h-3.5 w-3.5" /> Delete team
              </Button>
            )
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <Button variant="outline" onClick={onClose} disabled={busy}>
              {canEdit ? "Cancel" : "Close"}
            </Button>
            {canEdit && (
              <Button onClick={() => void save()} disabled={busy || !teamName.trim()}>
                {busy ? "Saving…" : team ? "Save" : "Add team"}
              </Button>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
