import { createContext, useContext, useMemo, useState, type KeyboardEvent } from "react";
import { DayButton, type DayButtonProps } from "react-day-picker";
import { Calendar as CalendarIcon, ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { cn, isoWeek, parseYmd as parseYmdMaybe, ymd } from "@/lib/utils";
import { isoWeekOf, shiftWeek, weekStart, type IsoWeek } from "@/lib/weeks";
import { marksByDay, statusColour, useKeyEvents, type DayMark, type KeyEventStatus } from "@/lib/key-events-api";
import { KeyEventLegend } from "@/components/KeyEventLegend";

/** parseYmd that always returns a Date (callers pass validated YYYY-MM-DD). */
const parseYmd = (s: string): Date => parseYmdMaybe(s) ?? new Date(NaN);

export interface WeekRange {
  from: string; // YYYY-MM-DD
  to: string; // YYYY-MM-DD
}

export interface WeekPickerProps {
  value: WeekRange;
  onChange: (next: WeekRange) => void;
  label?: string;
  className?: string;
  disabled?: boolean;
  /** Hide the "Narrow to days" row: the value is always a whole Mon–Sun week. */
  wholeWeeksOnly?: boolean;
  /** Days to colour-mark in the calendar (key events), keyed YYYY-MM-DD. */
  marks?: Map<string, DayMark>;
  /** The calendar moved to another month (its first day): fetch that month's marks. */
  onMonthChange?: (month: Date) => void;
}

/** The marks reach the day buttons through context, so the DayButton component stays one stable type. */
const MarksContext = createContext<Map<string, DayMark> | undefined>(undefined);

/** A day button that carries its key-event colour, a count when there are several, and a tooltip naming them. */
function MarkedDayButton(props: DayButtonProps) {
  const marks = useContext(MarksContext);
  const mark = marks?.get(ymd(props.day.date));
  if (!mark) return <DayButton {...props} />;
  const { children, ...rest } = props;
  return (
    <DayButton {...rest} title={mark.title} data-key-status={mark.status} aria-label={`${props["aria-label"] ?? ""} ${mark.count} key ${mark.count === 1 ? "activity" : "activities"}`.trim()}>
      {children}
      {mark.count > 1 && (
        <span
          data-testid="key-day-count"
          className="pointer-events-none absolute -right-0.5 -top-0.5 min-w-[14px] rounded-full px-[3px] text-[9px] font-semibold leading-[14px] text-white tabular-nums"
          style={{ background: statusColour(mark.status) }}
        >
          {mark.count}
        </span>
      )}
    </DayButton>
  );
}

const MON = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const mondayOf = (d: Date): Date => {
  const x = new Date(d);
  const wd = (x.getDay() + 6) % 7; // 0 = Monday … 6 = Sunday
  x.setDate(x.getDate() - wd);
  x.setHours(0, 0, 0, 0);
  return x;
};
const addDays = (d: Date, n: number): Date => {
  const x = new Date(d);
  x.setDate(x.getDate() + n);
  return x;
};
const shortDate = (s: string): string => {
  const d = parseYmd(s);
  return `${d.getDate()} ${MONTHS[d.getMonth()]}`;
};

/**
 * Week-first range picker. Selecting any date highlights its whole ISO week
 * (Mon–Sun) and sets the range to that week. A Mon–Sun chip row below the
 * calendar narrows the range to specific days within the selected week: tap a
 * start day, then an end day; "Whole week" resets. The value is always a
 * from/to pair that stays inside one ISO week.
 */
export function WeekPicker({
  value,
  onChange,
  label,
  className,
  disabled,
  wholeWeeksOnly,
  marks,
  onMonthChange,
}: WeekPickerProps) {
  const [open, setOpen] = useState(false);
  // The month the calendar shows; back to the selected week's each time it opens.
  const [month, setMonth] = useState<Date>(() => mondayOf(parseYmd(value.from || ymd(new Date()))));
  // Pending start day while building a sub-range from the chips.
  const [pendingStart, setPendingStart] = useState<string | null>(null);

  const anchorMonday = useMemo(
    () => mondayOf(parseYmd(value.from || ymd(new Date()))),
    [value.from],
  );
  const weekDays = useMemo(
    () => Array.from({ length: 7 }, (_, i) => ymd(addDays(anchorMonday, i))),
    [anchorMonday],
  );
  const weekNo = useMemo(() => isoWeek(anchorMonday), [anchorMonday]);
  const isWholeWeek = value.from === weekDays[0] && value.to === weekDays[6];

  const display = useMemo(() => {
    if (!value.from) return "Pick a week";
    if (isWholeWeek) return `W${weekNo} · ${shortDate(value.from)} – ${shortDate(value.to)}`;
    if (value.from === value.to) return `W${weekNo} · ${shortDate(value.from)}`;
    return `W${weekNo} · ${shortDate(value.from)} – ${shortDate(value.to)}`;
  }, [value.from, value.to, isWholeWeek, weekNo]);

  // Highlight the selected week in the calendar grid.
  const weekModifier = useMemo(() => weekDays.map((s) => parseYmd(s)), [weekDays]);

  // Key-event marks: one modifier per status, so each marked cell gets its colour class.
  const markModifiers = useMemo(() => {
    const m: Record<`key_${KeyEventStatus}`, Date[]> = { key_actual: [], key_assumed: [], key_proposed: [] };
    for (const [day, mark] of marks ?? []) m[`key_${mark.status}`].push(parseYmd(day));
    return m;
  }, [marks]);

  const showMonth = (d: Date) => {
    setMonth(d);
    onMonthChange?.(new Date(d.getFullYear(), d.getMonth(), 1));
  };

  const selectWeek = (d: Date) => {
    const mon = mondayOf(d);
    setPendingStart(null);
    onChange({ from: ymd(mon), to: ymd(addDays(mon, 6)) });
    if (wholeWeeksOnly) setOpen(false);
  };

  const tapDay = (day: string) => {
    if (pendingStart == null) {
      setPendingStart(day);
      onChange({ from: day, to: day });
      return;
    }
    const a = pendingStart < day ? pendingStart : day;
    const b = pendingStart < day ? day : pendingStart;
    setPendingStart(null);
    onChange({ from: a, to: b });
  };

  return (
    <Popover
      open={open}
      onOpenChange={(o) => {
        if (o) showMonth(anchorMonday);
        setOpen(o);
      }}
    >
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          size="sm"
          disabled={disabled}
          className={cn(
            // Pill trigger — matches the DatePicker / header dropdowns.
            "h-9 gap-2 rounded-full border-transparent bg-card px-4 text-xs font-medium tabular-nums text-foreground shadow-[var(--sd-shadow-1)] hover:bg-card hover:text-foreground hover:shadow-[var(--sd-shadow-2)] [&>svg]:text-[var(--sd-quiet)]",
            !value.from && "text-muted-foreground",
            className,
          )}
          aria-label={label}
        >
          <CalendarIcon className="h-3.5 w-3.5" />
          {display}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-auto p-0" align="start">
        <MarksContext.Provider value={marks}>
          <Calendar
            mode="single"
            month={month}
            onMonthChange={showMonth}
            selected={value.from ? parseYmd(value.from) : undefined}
            onSelect={(d) => {
              if (d) selectWeek(d);
            }}
            modifiers={{ week: weekModifier, ...markModifiers }}
            modifiersClassNames={{
              week: "bg-accent/60 text-accent-foreground rounded-none",
              key_actual: "key-day key-day-actual",
              key_assumed: "key-day key-day-assumed",
              key_proposed: "key-day key-day-proposed",
            }}
            components={marks ? { DayButton: MarkedDayButton } : undefined}
          />
        </MarksContext.Provider>
        {marks && <KeyEventLegend className="border-t px-3 py-2" />}
        {!wholeWeeksOnly && (
        <div className="border-t p-3">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[0.7rem] uppercase tracking-wide font-semibold text-muted-foreground">
              {pendingStart ? "Tap the end day" : "Narrow to days"}
            </span>
            <button
              type="button"
              className="text-[0.65rem] px-2 py-0.5 rounded border bg-card hover:bg-muted"
              onClick={() => {
                setPendingStart(null);
                onChange({ from: weekDays[0], to: weekDays[6] });
              }}
            >
              Whole week
            </button>
          </div>
          <div className="flex gap-1">
            {weekDays.map((day, i) => {
              const inRange = day >= value.from && day <= value.to && !pendingStart;
              const isPending = pendingStart === day;
              return (
                <button
                  key={day}
                  type="button"
                  onClick={() => tapDay(day)}
                  className={cn(
                    "flex flex-col items-center justify-center rounded-md border w-9 py-1 text-[0.65rem] tabular-nums transition-colors hover:bg-muted",
                    (inRange || isPending) &&
                      "bg-primary text-primary-foreground border-primary hover:bg-primary",
                  )}
                  title={day}
                >
                  <span className="opacity-80">{MON[i]}</span>
                  <span className="font-semibold">{parseYmd(day).getDate()}</span>
                </button>
              );
            })}
          </div>
        </div>
        )}
      </PopoverContent>
    </Popover>
  );
}

/**
 * The same picker for screens that work in ISO weeks ({year, week}) rather
 * than a from/to range: picking any day selects its whole Mon–Sun week.
 */
export function IsoWeekPicker({
  value,
  onChange,
  label = "Week",
  className,
  disabled,
  stepper,
  keyEvents,
}: {
  value: IsoWeek;
  onChange: (next: IsoWeek) => void;
  label?: string;
  className?: string;
  disabled?: boolean;
  /** Previous / next week buttons either side of the picker (arrow keys on them step too). */
  stepper?: boolean;
  /** Colour-mark the days with key events of this section (and farm) in the calendar. */
  keyEvents?: { crop: string; farm?: string | null } | null;
}) {
  const mon = weekStart(value);
  const range = { from: ymd(mon), to: ymd(addDays(mon, 6)) };
  // The month whose marks are fetched: the selected week's until the calendar is paged.
  const [shown, setShown] = useState<Date | null>(null);
  const monthOf = shown ?? new Date(mon.getFullYear(), mon.getMonth(), 1);
  // The grid shows up to six days either side of the month (outside days).
  const frm = keyEvents ? ymd(addDays(monthOf, -7)) : null;
  const to = keyEvents ? ymd(addDays(new Date(monthOf.getFullYear(), monthOf.getMonth() + 1, 0), 7)) : null;
  const events = useKeyEvents(keyEvents?.crop, keyEvents?.farm, frm, to);
  const marks = useMemo(() => (keyEvents ? marksByDay(events) : undefined), [keyEvents, events]);

  const step = (delta: number) => {
    setShown(null);
    onChange(shiftWeek(value, delta));
  };
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      step(-1);
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      step(1);
    }
  };

  const picker = (
    <WeekPicker
      value={range}
      onChange={(r) => {
        setShown(null);
        onChange(isoWeekOf(parseYmd(r.from)));
      }}
      label={label}
      className={className}
      disabled={disabled}
      wholeWeeksOnly
      marks={marks}
      onMonthChange={keyEvents ? setShown : undefined}
    />
  );
  if (!stepper) return picker;
  const stepClass =
    "h-9 w-9 rounded-full border-transparent bg-card p-0 text-[var(--sd-quiet)] shadow-[var(--sd-shadow-1)] hover:bg-card hover:text-foreground hover:shadow-[var(--sd-shadow-2)]";
  return (
    <div role="group" aria-label={label} className="inline-flex items-center gap-1">
      <Button type="button" variant="outline" size="icon" className={stepClass} disabled={disabled} aria-label="Previous week" title="Previous week (←)" onClick={() => step(-1)} onKeyDown={onKey}>
        <ChevronLeft className="h-4 w-4" />
      </Button>
      {picker}
      <Button type="button" variant="outline" size="icon" className={stepClass} disabled={disabled} aria-label="Next week" title="Next week (→)" onClick={() => step(1)} onKeyDown={onKey}>
        <ChevronRight className="h-4 w-4" />
      </Button>
    </div>
  );
}
