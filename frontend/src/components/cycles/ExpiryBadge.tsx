import { expiryLabel, type CycleExpiry } from "@/lib/cycle-expiry-api";

/** Rose "Overdue · cutback due 12 Dec (3 weeks ago)" or amber "Due soon · …"; nothing for a cycle on time. */
export function ExpiryBadge({ row, today }: { row: CycleExpiry | undefined; today?: Date }) {
  const label = expiryLabel(row, today);
  if (!row || !label) return null;
  const overdue = row.level === "overdue";
  return (
    <span
      data-testid={`expiry-badge-${row.cycle}`}
      data-level={row.level}
      className="inline-block rounded-full px-2 py-0.5 text-[10.5px] font-medium"
      style={{
        color: overdue ? "var(--sd-expiry-overdue)" : "var(--sd-expiry-soon)",
        background: overdue ? "var(--sd-expiry-overdue-bg)" : "var(--sd-expiry-soon-bg)",
      }}
    >
      {label}
    </span>
  );
}

/** A quiet hint for a cycle whose length nothing gives, linking to where it can be set. */
export function NoLengthHint({ row }: { row: CycleExpiry | undefined }) {
  if (!row?.missing) return null;
  return (
    <span data-testid={`expiry-missing-${row.cycle}`} className="text-[11px] text-[var(--sd-quiet)]">
      No cycle length set
      {row.variety && (
        <>
          {" · "}
          <a className="underline-offset-2 hover:underline" href={`/app/production-variety/${encodeURIComponent(row.variety)}`} title="Set weeks in ground, harvest window or lifespan">
            variety
          </a>
        </>
      )}
      {row.protocol && (
        <>
          {" · "}
          <a className="underline-offset-2 hover:underline" href={`/app/production-protocol/${encodeURIComponent(row.protocol)}`} title="Add a Cutback key activity">
            protocol
          </a>
        </>
      )}
    </span>
  );
}
