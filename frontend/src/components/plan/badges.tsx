import { cn } from "@/lib/utils";

export const STATUSES = ["Open", "In Progress", "Done", "Partly Done", "Skipped"] as const;

const PILL = "inline-flex items-center whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11.5px] font-medium";

const STATUS_TONE: Record<string, string> = {
  Open: "bg-[var(--sd-bg-soft)] text-[var(--sd-muted)]",
  "In Progress": "bg-[#e6f0fa] text-[#1d5fa8]",
  Done: "bg-[var(--sd-alert-ok)] text-[var(--sd-sev-moderate)]",
  "Partly Done": "bg-[var(--sd-amber-bg)] text-[var(--sd-amber)]",
  Skipped: "bg-[var(--sd-bg-soft)] text-[var(--sd-quiet)]",
};

export function StatusPill({ status }: { status: string }) {
  return <span className={cn(PILL, STATUS_TONE[status] ?? STATUS_TONE.Open)}>{status}</span>;
}

const DEVIATION_TONE: Record<string, string> = {
  Late: "bg-[var(--sd-amber-bg)] text-[var(--sd-amber)]",
  Partial: "bg-[#e6f0fa] text-[#1d5fa8]",
  Skipped: "bg-[var(--sd-bg-soft)] text-[var(--sd-quiet)]",
};

export function DeviationBadge({ deviation }: { deviation: string | null | undefined }) {
  if (!deviation) return null;
  return (
    <span className={cn(PILL, "ring-1 ring-inset ring-current/20", DEVIATION_TONE[deviation] ?? DEVIATION_TONE.Skipped)}>
      {deviation}
    </span>
  );
}

/** A filled star before the operation name of a task from a protocol key activity (task.is_key). */
export function KeyStar({ size = 14, className }: { size?: number; className?: string }) {
  return (
    <svg
      role="img"
      aria-label="Key activity"
      data-testid="key-star"
      width={size}
      height={size}
      viewBox="0 0 16 16"
      className={cn("inline-block shrink-0 align-[-2px] text-[var(--sd-target)]", className)}
    >
      <title>Key activity</title>
      <path
        d="M8 1.2l1.95 4.1 4.5.55-3.3 3.1.85 4.45L8 11.2l-4 2.2.85-4.45-3.3-3.1 4.5-.55z"
        fill="currentColor"
        stroke="currentColor"
        strokeWidth="0.6"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** A task generated for a week already past: a read-only record of what the protocols planned. */
export function PastPlannedBadge() {
  return (
    <span
      data-testid="past-planned"
      title="Generated for a past week: read only"
      className={cn(PILL, "bg-[var(--sd-bg-soft)] text-[var(--sd-quiet)] ring-1 ring-inset ring-[var(--sd-line)]")}
    >
      Past planned date
    </span>
  );
}

export const PAST_PLANNED_MESSAGE = "This task is past its planned date and is read only.";

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]!.toUpperCase())
    .join("");
}

/** Overlapping initials for the people recorded on a task, then a +n. */
export function AvatarStack({ names }: { names: string[] }) {
  if (!names.length) return null;
  const shown = names.slice(0, 3);
  return (
    <span className="inline-flex items-center" title={names.join(", ")}>
      {shown.map((n, i) => (
        <span
          key={n + i}
          className="-ml-1.5 flex h-6 w-6 items-center justify-center rounded-full bg-[var(--sd-pistachio)] text-[10px] font-semibold text-[var(--sd-ink)] ring-2 ring-[var(--sd-card)] first:ml-0"
        >
          {initials(n)}
        </span>
      ))}
      {names.length > shown.length && (
        <span className="ml-1 text-[11px] tabular-nums text-[var(--sd-quiet)]">+{names.length - shown.length}</span>
      )}
    </span>
  );
}
