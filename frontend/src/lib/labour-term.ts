/**
 * The farm's word for its casual workers, chosen in Upande Production Settings (Labour Term): "Casual Labourers"
 * at Mutara, "Value Adders" at Margin Par. Set once from the bootstrap; every label about these people
 * reads it from here, so a farm never sees the other farm's word.
 */
export interface LabourTerm {
  plural: string;
  singular: string;
}

const DEFAULT: LabourTerm = { plural: "Casual Labourers", singular: "Casual Labourer" };
let current: LabourTerm = DEFAULT;

export function setLabourTerm(t?: Partial<LabourTerm> | null) {
  current = t?.plural && t?.singular ? { plural: t.plural, singular: t.singular } : DEFAULT;
}

/** {plural, singular} in title case, e.g. "Value Adders" / "Value Adder". */
export function labourTerm(): LabourTerm {
  return current;
}

/** Lower case for running text: "value adders", "value adder". */
export function labourWords() {
  return { plural: current.plural.toLowerCase(), singular: current.singular.toLowerCase() };
}

/** Sentence case for labels and headings: "Value adders", "Value adder". */
export function labourLabel() {
  const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();
  return { plural: cap(current.plural), singular: cap(current.singular) };
}
