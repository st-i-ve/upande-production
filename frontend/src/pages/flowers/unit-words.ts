import { pluralise } from "@/lib/unit-words";

/** What a flower crop's planted units are called. These screens read the crop_production records (Block or
 *  Greenhouse doctypes), and `mode` says which one the crop's cycles are planted on, so the word is the
 *  record's own name: Margin Par's summer flowers are planted per block, roses per greenhouse. */
export function unitWord(mode?: "block" | "greenhouse") {
  return mode === "block"
    ? { singular: "Block", plural: "Blocks", doctype: "Block" }
    : { singular: "Greenhouse", plural: "Greenhouses", doctype: "Greenhouse" };
}

/** The units page title: the units and, when the section names them, their parts (Blocks & Beds). */
export function unitsTitle(word: { plural: string }, subUnit?: string | null): string {
  return subUnit ? `${word.plural} & ${pluralise(subUnit)}` : word.plural;
}
