"use client";

import clsx from "clsx";
import { useRef, type ButtonHTMLAttributes, type HTMLAttributes, type KeyboardEvent, type ReactNode } from "react";

export function GlassCard({ className, as: As = "section", ...p }: HTMLAttributes<HTMLElement> & { as?: "section" | "div" | "article" | "aside" | "nav" }) {
  return <As className={clsx("glass", className)} {...p} />;
}

export function CardHeader({ title, aside, id }: { title: ReactNode; aside?: ReactNode; id?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <h2 id={id} className="text-[13px] font-semibold text-ink">{title}</h2>
      {aside ? <div className="text-[12px] text-ink-faint">{aside}</div> : null}
    </div>
  );
}

export function Button({ variant = "light", className, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "light" | "dark" | "ghost" }) {
  return (
    <button
      className={clsx(
        "inline-flex h-10 items-center justify-center gap-2 rounded-[12px] px-4 text-[13.5px] font-medium transition-colors disabled:opacity-50",
        variant === "dark" && "bg-ink text-white shadow-[0_8px_20px_-10px_rgba(0,0,0,.5)] hover:bg-[#2f2f2f]",
        variant === "light" && "glass !rounded-[12px] text-ink hover:bg-white",
        variant === "ghost" && "text-ink-soft hover:bg-white/60",
        className,
      )}
      {...p}
    >
      {children}
    </button>
  );
}

export function IconButton({ label, className, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button aria-label={label} title={label} className={clsx("glass grid h-12 w-12 place-items-center !rounded-[14px] text-ink hover:bg-white", className)} {...p}>
      {children}
    </button>
  );
}

/** Segmented pill tabs (dark active). Keyboard: ←/→/Home/End. */
export function PillTabs<T extends string>({
  value,
  options,
  onChange,
  label,
  size = "md",
  className,
}: {
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "md";
  className?: string;
}) {
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const idx = options.findIndex((o) => o.value === value);
  const onKey = (e: KeyboardEvent) => {
    let n = idx;
    if (e.key === "ArrowRight") n = (idx + 1) % options.length;
    else if (e.key === "ArrowLeft") n = (idx - 1 + options.length) % options.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = options.length - 1;
    else return;
    e.preventDefault();
    onChange(options[n].value);
    refs.current[n]?.focus();
  };
  return (
    <div role="tablist" aria-label={label} onKeyDown={onKey} className={clsx("flex gap-1 rounded-[12px] bg-surface-2/80 p-1", className)}>
      {options.map((o, i) => (
        <button
          key={o.value}
          ref={(el) => {
            refs.current[i] = el;
          }}
          role="tab"
          aria-selected={o.value === value}
          tabIndex={o.value === value ? 0 : -1}
          onClick={() => onChange(o.value)}
          className={clsx(
            "flex-1 whitespace-nowrap rounded-[9px] font-medium transition-colors",
            size === "md" ? "px-3 py-1.5 text-[12.5px]" : "px-2.5 py-1 text-[12px]",
            o.value === value ? "bg-ink text-white shadow" : "text-ink-soft hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Chip({ selected, children, className, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean }) {
  return (
    <button
      aria-pressed={selected}
      className={clsx(
        "h-9 whitespace-nowrap rounded-full px-4 text-[13px] font-medium transition-colors",
        selected ? "bg-ink text-white" : "glass !rounded-full text-ink hover:bg-white",
        className,
      )}
      {...p}
    >
      {children}
    </button>
  );
}

export function Badge({ children, tone = "plain", className }: { children: ReactNode; tone?: "plain" | "provisional" | "dark"; className?: string }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1 rounded-[7px] px-2 py-0.5 text-[11.5px] font-medium tabular",
        tone === "plain" && "bg-surface-2 text-ink-soft",
        tone === "dark" && "bg-ink text-white",
        tone === "provisional" && "border border-[#b5763c]/50 bg-[#fbf3ea] text-[#7a4a1f]",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function ProvisionalBadge({ className }: { className?: string }) {
  return (
    <Badge tone="provisional" className={className}>
      <span aria-hidden className="h-1.5 w-1.5 rounded-full bg-[#b5763c]" />
      Provisional
    </Badge>
  );
}

export function StatusDot({ color, label }: { color: string; label: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12.5px] text-ink">
      <span aria-hidden className="h-2 w-2 rounded-full ring-2 ring-white" style={{ background: color }} />
      {label}
    </span>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={clsx("animate-pulse rounded-[10px] bg-surface-2", className)} />;
}

/** Shown wherever a source is missing: never a substitute value. */
export function SourceUnavailableNote({ error, className }: { error?: Error; className?: string }) {
  const src = (error as { source?: string } | undefined)?.source;
  return (
    <div role="status" className={clsx("rounded-[12px] border border-dashed border-ink-faint/50 bg-white/50 px-3 py-2 text-[12.5px] text-ink-soft", className)}>
      <strong className="font-semibold text-ink">Source unavailable</strong>
      {src ? <> — {src}</> : null}
      {error && !src ? <> — {error.message}</> : null}
    </div>
  );
}
