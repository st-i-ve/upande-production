import { useEffect, useState } from "react";
import { RowsSkeleton } from "@/components/Loading";
import { ScrollTable } from "@/components/ScrollTable";
import { Chip, TONE } from "@/components/StatusKit";
import { ToolbarButton } from "@/components/ToolbarButton";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { isError } from "@/lib/frappe";
import { listTeams, type ProductionTeam } from "@/lib/labourers-api";
import { cn } from "@/lib/utils";

const TH = "px-3 py-2.5 font-medium";
const TD = "px-3 py-2.5";

/** The Production teams tab: the teams serving this crop group (and farm, when one is chosen), searchable;
 *  a row opens the team in its dialog. Teams with no crop group or farm serve every one. */
export function ProductionTeams({
  crop,
  farm,
  search,
  showDisabled,
  tick,
  onLoaded,
  onOpen,
}: {
  crop: string;
  farm: string;
  search: string;
  showDisabled: boolean;
  tick: number;
  onLoaded?: (canEdit: boolean) => void;
  onOpen: (team: ProductionTeam) => void;
}) {
  const [teams, setTeams] = useState<ProductionTeam[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [again, setAgain] = useState(0);

  useEffect(() => {
    let live = true;
    const t = setTimeout(() => {
      void listTeams({ crop, farm, search, includeDisabled: showDisabled }).then((r) => {
        if (!live) return;
        if (isError(r)) {
          setError(r.error);
          return;
        }
        setError(null);
        setTeams(r.teams);
        onLoaded?.(r.can_edit);
      });
    }, 200);
    return () => {
      live = false;
      clearTimeout(t);
    };
    // onLoaded is a callback from the page; a new identity must not read again
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [crop, farm, search, showDisabled, tick, again]);

  if (error) {
    return (
      <div role="alert" className="flex flex-col items-start gap-3 text-[13px] text-[var(--sd-muted)]">
        {error}
        <ToolbarButton onClick={() => setAgain((n) => n + 1)}>Try again</ToolbarButton>
      </div>
    );
  }
  if (!teams) return <RowsSkeleton rows={5} />;

  return (
    <Card data-testid="production-teams">
      <CardHeader className="pb-2">
        <CardTitle className="text-[14px]">Production teams</CardTitle>
        <CardDescription>
          Groups of people picked together when recording who did a task. A team with no crop group or farm serves them all.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {teams.length === 0 ? (
          <p className="py-6 text-center text-[13px] text-[var(--sd-muted)]">
            {search ? "No teams match your search." : "No production teams yet."}
          </p>
        ) : (
          <ScrollTable tall className="rounded-[var(--sd-radius-lg)] border border-[var(--sd-line)]">
            <table className="w-full min-w-[44rem] text-[13px]" aria-label="Production teams">
              <thead className="sticky top-0 bg-[var(--sd-card)]">
                <tr className="border-b border-[var(--sd-line)] text-left text-[11px] uppercase tracking-[0.1em] text-[var(--sd-quiet)]">
                  <th className={TH}>Team</th>
                  <th className={TH}>Leader</th>
                  <th className={TH}>Farm</th>
                  <th className={TH}>Crop group</th>
                  <th className={`${TH} text-right`}>Members</th>
                  <th className={TH}>Status</th>
                </tr>
              </thead>
              <tbody>
                {teams.map((t) => (
                  <tr
                    key={t.name}
                    data-testid={`team-row-${t.name}`}
                    className={cn("cursor-pointer border-b border-[var(--sd-line-soft)] last:border-0 hover:bg-[var(--sd-bg-soft)]", !t.enabled && "opacity-60")}
                    onClick={() => onOpen(t)}
                  >
                    <td className={TD}>
                      <button
                        type="button"
                        className="text-left font-medium text-[var(--sd-ink)] hover:underline"
                        onClick={(e) => (e.stopPropagation(), onOpen(t))}
                      >
                        {t.team_name}
                      </button>
                    </td>
                    <td className={cn(TD, "text-[var(--sd-muted)]")}>{t.team_leader_name || t.team_leader || "—"}</td>
                    <td className={cn(TD, "text-[var(--sd-muted)]")}>{t.farm || "Every farm"}</td>
                    <td className={cn(TD, "text-[var(--sd-muted)]")}>{t.crop || "Every crop group"}</td>
                    <td className={cn(TD, "text-right tabular-nums")}>{t.member_count}</td>
                    <td className={TD}>
                      <Chip className={t.enabled ? TONE.ok : TONE.quiet}>{t.enabled ? "In use" : "Not in use"}</Chip>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollTable>
        )}
      </CardContent>
    </Card>
  );
}
