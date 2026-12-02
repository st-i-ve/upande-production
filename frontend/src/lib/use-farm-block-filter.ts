import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { call, isError } from "@/lib/frappe";

/**
 * The Farm / Block filter of the flower pages. It lives in the hash query
 * (`#/summer-flowers/cycles?farm=Bondet&block=Bondet%20-%20Block%201`), so a refresh keeps it,
 * a link shares it, and every page of the crop (the sidebar carries it along) reads the same one.
 */

export interface FarmBlock {
  farm: string;
  block: string;
}

const KEYS = ["farm", "block"] as const;

/** The `?query` part of a hash, as URLSearchParams. */
function queryOf(hash: string): URLSearchParams {
  const i = hash.indexOf("?");
  return new URLSearchParams(i < 0 ? "" : hash.slice(i + 1));
}

export function parseFilter(hash: string): FarmBlock {
  const q = queryOf(hash);
  return { farm: q.get("farm") ?? "", block: q.get("block") ?? "" };
}

/** `hash` with the filter replaced (other query keys kept; empty values dropped). */
export function withFilter(hash: string, next: Partial<FarmBlock>): string {
  const i = hash.indexOf("?");
  const base = i < 0 ? hash : hash.slice(0, i);
  const q = queryOf(hash);
  for (const k of KEYS) {
    if (!(k in next)) continue;
    const v = next[k] ?? "";
    if (v) q.set(k, v);
    else q.delete(k);
  }
  const s = q.toString();
  return s ? `${base}?${s}` : base;
}

/** The hash query key of the crop scope (lib/crop-scope.ts SCOPE_KEY); spelled here too so this
 *  module does not import the scope's React side. */
const SCOPE_KEY = "fc";

/** Just the part of a hash's query that the pages of one section share ("farm=..&block=..&fc=.."
 *  or ""): the Farm / Block filter and the crop scope, to carry across pages. */
export function filterQuery(hash: string = window.location.hash): string {
  const f = parseFilter(hash);
  const q = new URLSearchParams();
  if (f.farm) q.set("farm", f.farm);
  if (f.block) q.set("block", f.block);
  const fc = queryOf(hash).get(SCOPE_KEY);
  if (fc) q.set(SCOPE_KEY, fc);
  return q.toString();
}

function subscribe(cb: () => void) {
  window.addEventListener("hashchange", cb);
  return () => window.removeEventListener("hashchange", cb);
}
const snapshot = () => window.location.hash;

/** Rewrite the hash in place (no history entry) and tell every listener. */
function write(next: Partial<FarmBlock>) {
  const h = withFilter(window.location.hash || "#/", next);
  if (h === window.location.hash) return;
  window.history.replaceState(null, "", h);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

export function useFarmBlockFilter() {
  const hash = useSyncExternalStore(subscribe, snapshot, () => "");
  const { farm, block } = parseFilter(hash);
  // Choosing another farm drops a block that belongs to the previous one.
  const setFarm = useCallback((v: string) => write({ farm: v, block: "" }), []);
  const setBlock = useCallback((v: string) => write({ block: v }), []);
  const clear = useCallback(() => write({ farm: "", block: "" }), []);
  return { farm, block, setFarm, setBlock, clear, active: !!(farm || block) };
}

export interface BlockOption {
  name: string;
  label: string;
  beds: number;
  cycles: number;
}
export interface FarmOptions {
  mode: "block" | "greenhouse";
  farms: { farm: string; blocks: BlockOption[] }[];
}

const cache = new Map<string, Promise<FarmOptions | null>>();

/** Farms and the blocks (greenhouses) that have beds or cycles for this crop; fetched once per crop. */
export function loadFarmsAndBlocks(crop: string, fresh = false): Promise<FarmOptions | null> {
  if (fresh) cache.delete(crop);
  let p = cache.get(crop);
  if (!p) {
    p = call<FarmOptions>("upande_production.api.flowers.farms_and_blocks", { crop }).then((r) => {
      if (isError(r)) {
        cache.delete(crop);
        return null;
      }
      return r as FarmOptions;
    });
    cache.set(crop, p);
  }
  return p;
}

export function useFarmsAndBlocks(crop: string): FarmOptions | null {
  const [opts, setOpts] = useState<FarmOptions | null>(null);
  useEffect(() => {
    let live = true;
    setOpts(null);
    void loadFarmsAndBlocks(crop).then((o) => live && setOpts(o));
    return () => {
      live = false;
    };
  }, [crop]);
  return opts;
}

/** Block options for the chosen farm (all farms when none), each labelled with its farm when several are in play. */
export function blockOptions(opts: FarmOptions | null, farm: string): { value: string; label: string }[] {
  if (!opts) return [];
  return opts.farms
    .filter((f) => !farm || f.farm === farm)
    .flatMap((f) => f.blocks.map((b) => ({ value: b.name, label: farm ? b.label : `${f.farm} · ${b.label}` })));
}
