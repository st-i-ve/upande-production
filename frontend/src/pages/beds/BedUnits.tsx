import { useMemo, useState } from "react";
import { firstLoad } from "@/components/Loading";
import { PageShell } from "@/components/PageShell";
import { RefreshButton } from "@/components/RefreshButton";
import { ScrollTable, STICKY_HEAD } from "@/components/ScrollTable";
import { SearchInput } from "@/components/SearchInput";
import { useToast } from "@/components/Toast";
import { FarmBlockFilter } from "@/components/FarmBlockFilter";
import { EmptyNote, Panel } from "@/components/overview/Panel";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useCurrentCrop, viewLabel } from "@/lib/crops";
import { classicList } from "@/lib/beds-api";
import { RecordLink, rowOpens } from "@/components/record/RecordLink";
import { useBedsData } from "@/lib/use-beds-data";
import { ClassicLink } from "./ClassicLink";
import { unitWord } from "./unit-words";

const n = (v: number | null | undefined) => (v ?? 0).toLocaleString("en-US", { maximumFractionDigits: 1 });
const match = (q: string, ...vals: (string | null | undefined)[]) =>
  !q.trim() || vals.some((v) => (v ?? "").toLowerCase().includes(q.trim().toLowerCase()));

/** The planted units and their beds: beds, plants, area and cycles per unit. The column names the
 *  records' own type (Block or Greenhouse, from the data). */
export function BedUnits() {
  const crop = useCurrentCrop();
  const toast = useToast();
  const { data, loading, reload } = useBedsData(crop.name, (m) => toast(m, "error"));
  const [q, setQ] = useState("");
  const word = unitWord(data?.mode);
  const title = viewLabel("units", crop);
  const rows = useMemo(() => (data?.units ?? []).filter((u) => match(q, u.name, u.farm)), [data, q]);
  const waiting = firstLoad(loading, !!data);
  return (
    <PageShell
      title={title}
      eyebrow={crop.name}
      description={`${word.plural} and their beds, with the plants standing in them.`}
      actions={
        <>
          <FarmBlockFilter />
          <SearchInput value={q} onChange={setQ} placeholder={`Search ${word.plural.toLowerCase()}`} className="w-56" />
          <ClassicLink href={classicList(word.doctype)} />
          <RefreshButton onClick={() => void reload()} loading={loading} label={word.plural.toLowerCase()} />
        </>
      }
    >
      <Panel title={word.plural} hint={data ? `${rows.length} of ${data.units.length}` : undefined}>
        {waiting ? (
          <EmptyNote>Loading…</EmptyNote>
        ) : rows.length === 0 ? (
          <EmptyNote>No {word.plural.toLowerCase()} yet.</EmptyNote>
        ) : (
          <ScrollTable tall>
            <Table>
              <TableHeader>
                <TableRow>
                  {[word.singular, "Farm", "Beds", "Plants", "Planted m²", "Gross m²", "Varieties", "Cycles"].map((h, i) => (
                    <TableHead key={h} className={`${STICKY_HEAD} ${i > 1 ? "text-right" : ""}`}>{h}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((u) => (
                  <TableRow key={u.name} {...rowOpens(word.doctype, u.name)}>
                    <TableCell><RecordLink doctype={word.doctype} name={u.name}>{u.label}</RecordLink></TableCell>
                    <TableCell>{u.farm || "—"}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(u.beds)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(u.plants)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(u.area_planted)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(u.gross_area)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(u.varieties)}</TableCell>
                    <TableCell className="text-right tabular-nums">{u.cycles}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </ScrollTable>
        )}
      </Panel>
    </PageShell>
  );
}

/** Crop cycles of this crop: variety (by name), unit, farm, planting, plants, area and beds. */
export function BedCycles() {
  const crop = useCurrentCrop();
  const toast = useToast();
  const { data, loading, reload } = useBedsData(crop.name, (m) => toast(m, "error"));
  // `?q=` seeds the search (the protocol modal links here with its variety's name).
  const [q, setQ] = useState(() => new URLSearchParams(window.location.hash.split("?")[1] ?? "").get("q") ?? "");
  const word = unitWord(data?.mode);
  const rows = useMemo(
    () => (data?.cycles ?? []).filter((c) => match(q, c.name, c.variety_name, c.variety, c.unit, c.farm, c.product)),
    [data, q],
  );
  const waiting = firstLoad(loading, !!data);
  return (
    <PageShell
      title="Crop Cycles"
      eyebrow={crop.name}
      description={`Each cycle is one variety planted in one ${word.singular.toLowerCase()}'s bed range, from planting to uprooting.`}
      actions={
        <>
          <FarmBlockFilter />
          <SearchInput value={q} onChange={setQ} placeholder="Search crop cycles" className="w-56" />
          <ClassicLink href={classicList("Crop Cycle")} />
          <RefreshButton onClick={() => void reload()} loading={loading} label="crop cycles" />
        </>
      }
    >
      <Panel title="Crop Cycles" hint={data ? `${rows.length} of ${data.cycles.length}` : undefined}>
        {waiting ? (
          <EmptyNote>Loading…</EmptyNote>
        ) : rows.length === 0 ? (
          <EmptyNote>No crop cycles yet.</EmptyNote>
        ) : (
          <ScrollTable tall>
            <Table>
              <TableHeader>
                <TableRow>
                  {["Cycle", "Variety", "Product", word.singular, "Farm", "Status", "Planted", "Plants", "Area m²", "Beds"].map((h, i) => (
                    <TableHead key={h} className={`${STICKY_HEAD} ${i >= 7 ? "text-right" : ""}`}>{h}</TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((c) => (
                  <TableRow key={c.name} {...rowOpens("Crop Cycle", c.name)}>
                    <TableCell><RecordLink doctype="Crop Cycle" name={c.name} /></TableCell>
                    <TableCell title={c.variety ? `Item ${c.variety}` : undefined}>{c.variety_name || "—"}</TableCell>
                    <TableCell>{c.product || "—"}</TableCell>
                    <TableCell>{c.unit ? <RecordLink doctype={c.unit_kind === "block" ? "Block" : "Greenhouse"} name={c.unit} /> : "—"}</TableCell>
                    <TableCell>{c.farm || "—"}</TableCell>
                    <TableCell>{c.status || "—"}</TableCell>
                    <TableCell>{c.planting_date || "—"}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(c.plants)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(c.area)}</TableCell>
                    <TableCell className="text-right tabular-nums">{n(c.beds)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </ScrollTable>
        )}
      </Panel>
    </PageShell>
  );
}
