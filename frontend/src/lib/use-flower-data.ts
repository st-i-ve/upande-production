import { useCallback, useEffect, useRef, useState } from "react";
import { isError } from "@/lib/frappe";
import { flowerData, type FlowerData } from "@/lib/flowers-api";
import { useRecordChanged } from "@/lib/open-record";
import { useFarmBlockFilter } from "@/lib/use-farm-block-filter";

/** The crop's blocks/greenhouses, beds and cycles (one call), narrowed by the Farm / Block filter, with a reload. */
export function useFlowerData(crop: string, onError?: (msg: string) => void) {
  const { farm, block } = useFarmBlockFilter();
  const [data, setData] = useState<FlowerData | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const onErr = useRef(onError);
  onErr.current = onError;
  const load = useCallback(async () => {
    const mine = ++seq.current;
    setLoading(true);
    const r = await flowerData(crop, { farm, block });
    if (mine !== seq.current) return; // a newer filter is already on its way
    setLoading(false);
    if (isError(r)) {
      onErr.current?.(r.error);
      return;
    }
    setData(r as FlowerData);
  }, [crop, farm, block]);
  useEffect(() => {
    void load();
  }, [load]);
  // The record modal saved or ran an operation: the rows under it are stale.
  useRecordChanged(useCallback(() => void load(), [load]));
  return { data, loading, reload: load };
}
