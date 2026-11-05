import { ClearFiltersPill } from "@/components/ClearFiltersPill";
import { FilterSelect } from "@/components/FilterSelect";
import { HEADER_PILL } from "@/components/header-controls";
import { SearchPicker } from "@/components/ui/search-picker";
import { useCurrentCrop } from "@/lib/crops";
import { blockOptions, useFarmBlockFilter, useFarmsAndBlocks } from "@/lib/use-farm-block-filter";
import { cn } from "@/lib/utils";

/**
 * The Farm and Block filters of the flower pages, for the page toolbar (`actions`), with the Clear
 * pill. State is in the URL hash query (see use-farm-block-filter). Block options follow the chosen
 * farm and are searchable. `farmOnly` for lists whose records have no block (protocols).
 */
export function FarmBlockFilter({ farmOnly = false }: { farmOnly?: boolean }) {
  const crop = useCurrentCrop();
  const { farm, block, setFarm, setBlock, clear, active } = useFarmBlockFilter();
  const opts = useFarmsAndBlocks(crop.name);
  const unit = opts?.mode === "greenhouse" ? "Greenhouse" : "Block";
  const farms = (opts?.farms ?? []).map((f) => f.farm);
  // a farm from the URL that this crop does not have still shows, so it can be cleared
  if (farm && !farms.includes(farm)) farms.push(farm);
  return (
    <>
      <FilterSelect label="Farm" value={farm} onChange={setFarm} options={farms} allLabel="All farms" />
      {!farmOnly && (
        <SearchPicker
          label={unit}
          value={block}
          onChange={setBlock}
          options={[{ value: "", label: `All ${unit.toLowerCase()}s` }, ...blockOptions(opts, farm)]}
          placeholder={`All ${unit.toLowerCase()}s`}
          className={cn(HEADER_PILL, "max-w-[15rem] font-normal")}
        />
      )}
      <ClearFiltersPill active={active} onClear={clear} />
    </>
  );
}
