import { useMemo } from "react";
import { X } from "lucide-react";
import { SearchPicker, type SearchOption } from "@/components/ui/search-picker";
import { cn } from "@/lib/utils";

/**
 * Several choices out of a list, found by typing: the chosen ones sit above as chips with a remove
 * button, the picker below offers the rest. Searches the label and the value (a person's name or ID).
 */
export function ChipPicker({
  value,
  onChange,
  options,
  label,
  placeholder = "Add…",
  empty = "None chosen.",
  disabled = false,
  id,
  className,
}: {
  value: string[];
  onChange: (next: string[]) => void;
  options: SearchOption[];
  /** Accessible name of the picker; chips read "Remove <label>". */
  label: string;
  placeholder?: string;
  /** Shown when nothing is chosen. */
  empty?: string;
  disabled?: boolean;
  id?: string;
  className?: string;
}) {
  const byValue = useMemo(() => new Map(options.map((o) => [o.value, o])), [options]);
  const rest = useMemo(() => options.filter((o) => !value.includes(o.value)), [options, value]);
  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {value.length ? (
        <ul className="flex flex-wrap gap-1.5" aria-label={label}>
          {value.map((v) => (
            <li
              key={v}
              className="inline-flex items-center gap-1 rounded-[var(--sd-radius-pill)] bg-[var(--sd-bg-soft)] py-0.5 pl-2.5 pr-1 text-[12.5px] text-[var(--sd-ink)] shadow-[var(--sd-shadow-inset)]"
            >
              <span className="max-w-[16rem] truncate">{byValue.get(v)?.short ?? byValue.get(v)?.label ?? v}</span>
              {!disabled && (
                <button
                  type="button"
                  aria-label={`Remove ${byValue.get(v)?.short ?? byValue.get(v)?.label ?? v}`}
                  className="rounded-full p-0.5 text-[var(--sd-quiet)] hover:text-[var(--sd-sev-critical)]"
                  onClick={() => onChange(value.filter((x) => x !== v))}
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[12.5px] text-[var(--sd-quiet)]">{empty}</p>
      )}
      {!disabled && (
        <SearchPicker
          id={id}
          label={label}
          value=""
          onChange={(v) => v && !value.includes(v) && onChange([...value, v])}
          options={rest}
          placeholder={placeholder}
        />
      )}
    </div>
  );
}
