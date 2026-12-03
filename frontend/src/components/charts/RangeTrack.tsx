/** Row track (reference "route" line): a value on a 0…max scale with a tick at the reference. */
import { IconDrop } from "@/components/ui/icons";

export function RangeTrack({ value, max = 200, reference = 100, color = "#424242", label }: { value: number | null; max?: number; reference?: number; color?: string; label: string }) {
  const pct = value === null ? null : Math.max(0, Math.min(1, value / max));
  return (
    <div className="relative h-5 w-full" role="img" aria-label={label}>
      <div className="absolute left-0 right-0 top-1/2 h-0 -translate-y-1/2 border-t-[1.5px] border-dotted border-ink/35" />
      <div className="absolute left-0 top-1/2 h-1.5 w-1.5 -translate-y-1/2 rounded-full bg-ink" />
      <div className="absolute right-0 top-1/2 h-1.5 w-1.5 -translate-y-1/2 rounded-full border border-ink/50 bg-white" />
      <div className="absolute top-1/2 h-3 w-px -translate-y-1/2 bg-ink/40" style={{ left: `${(reference / max) * 100}%` }} />
      {pct !== null ? (
        <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2" style={{ left: `${pct * 100}%`, color }}>
          <IconDrop width={15} height={15} fill="currentColor" stroke="white" strokeWidth={1.2} />
        </div>
      ) : null}
    </div>
  );
}
