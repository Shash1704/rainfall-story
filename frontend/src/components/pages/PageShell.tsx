import type { ReactNode } from "react";
import { IconNav } from "@/components/ui/IconNav";
import { Badge } from "@/components/ui/primitives";

export function PageShell({ kicker, title, intro, children, wide = false }: { kicker: string; title: string; intro?: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <main id="main" className={`mx-auto px-5 pb-16 pt-5 ${wide ? "max-w-[1400px]" : "max-w-[1100px]"}`}>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <IconNav className="w-[340px]" />
        <Badge tone="dark">{kicker}</Badge>
      </div>
      <h1 className="text-[34px] font-semibold tracking-tight">{title}</h1>
      {intro ? <div className="mt-1 max-w-3xl text-[14.5px] leading-relaxed text-ink-soft">{intro}</div> : null}
      <div className="mt-6">{children}</div>
    </main>
  );
}
