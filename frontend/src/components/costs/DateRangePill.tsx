import { DateRangePicker } from "@/components/DateRangePicker";

/** From – to as one pill: the shared DateRangePicker (keeps from <= to). */
export function DateRangePill({
  from,
  to,
  onChange,
  className,
}: {
  from: string;
  to: string;
  onChange: (from: string, to: string) => void;
  className?: string;
}) {
  return (
    <DateRangePicker
      label="Period"
      value={{ from, to }}
      onChange={(r) => onChange(r.from, r.to)}
      className={className}
    />
  );
}
