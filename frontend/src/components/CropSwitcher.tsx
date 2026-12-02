import { useCropScope } from "@/lib/crop-scope";
import { useCurrentCrop } from "@/lib/crops";
import { landingView, viewAllowed } from "@/lib/nav";
import { useRoute } from "@/lib/router";
import { cn } from "@/lib/utils";

/**
 * All · <crop> · <crop> … at the top of the workspace: which crop of the section the pages show.
 * A section with one crop (or none) shows nothing, so it looks as it always has. Picking a crop that
 * does not have the open page lands on the section's first page with that crop in scope.
 *
 * One row of pills, wrapping on a phone rather than scrolling the page sideways.
 */
export function CropSwitcher() {
  const section = useCurrentCrop();
  const { fieldCrop, crops, setFieldCrop } = useCropScope();
  const [route, navigate] = useRoute();

  if (crops.length < 2) return null;

  const pick = (name: string | null) => {
    if (name === fieldCrop) return;
    if (name && !viewAllowed(route.view, section.crop, name)) {
      navigate(section.crop_key, landingView(section.crop), { scope: name });
      return;
    }
    setFieldCrop(name);
  };

  const pill = (active: boolean) =>
    cn(
      "inline-flex h-7 min-w-0 max-w-full cursor-pointer items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-[background-color,box-shadow,color] duration-150",
      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-foreground/30",
      active
        ? "bg-card text-foreground shadow-[var(--sd-shadow-1)] ring-1 ring-foreground/15"
        : "text-[var(--sd-muted)] hover:bg-[var(--sd-bg-soft)] hover:text-foreground",
    );

  return (
    <nav
      aria-label="Crop"
      className="flex min-w-0 flex-row flex-wrap items-center gap-1.5 px-4 pt-3 md:px-6 md:pt-4"
    >
      <button type="button" aria-pressed={!fieldCrop} className={pill(!fieldCrop)} onClick={() => pick(null)}>
        All
      </button>
      {crops.map((c) => (
        <button
          key={c.name}
          type="button"
          aria-pressed={fieldCrop === c.name}
          className={pill(fieldCrop === c.name)}
          onClick={() => pick(c.name)}
        >
          <span
            aria-hidden
            className="size-2 shrink-0 rounded-full bg-[var(--crop-accent,var(--sd-quiet))]"
            style={c.color ? { backgroundColor: c.color } : undefined}
          />
          <span className="truncate">{c.crop_name}</span>
        </button>
      ))}
    </nav>
  );
}
