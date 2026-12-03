import type { ReactNode } from "react";

/** Dark pill tooltip (reference style). Positioned in the parent's coordinate space. */
export function Pill({ x, y, children, placement = "top" }: { x: number; y: number; children: ReactNode; placement?: "top" | "bottom" }) {
  return (
    <div
      role="presentation"
      className="pointer-events-none absolute z-10 -translate-x-1/2 whitespace-nowrap rounded-[8px] bg-ink px-2 py-1 text-[11.5px] font-medium text-white shadow-lg tabular"
      style={{ left: x, top: y, transform: `translate(-50%, ${placement === "top" ? "calc(-100% - 8px)" : "8px"})` }}
    >
      {children}
    </div>
  );
}
