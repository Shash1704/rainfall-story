"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { IconBook, IconCompass, IconDatabase, IconFunction, IconGrid, IconPin, IconSwatch } from "./icons";

const ITEMS = [
  { href: "/", label: "Dashboard", Icon: IconGrid },
  { href: "/story/india", label: "Story", Icon: IconBook },
  { href: "/explore", label: "Explore", Icon: IconCompass },
  { href: "/location", label: "Your place", Icon: IconPin },
  { href: "/sources", label: "Sources", Icon: IconDatabase },
  { href: "/methods", label: "Methods", Icon: IconFunction },
  { href: "/design-system", label: "Design system", Icon: IconSwatch },
];

export function IconNav({ className }: { className?: string }) {
  const path = usePathname();
  return (
    <nav aria-label="Main" className={clsx("glass flex items-center justify-between gap-1 px-3 py-2.5", className)}>
      {ITEMS.map(({ href, label, Icon }) => {
        const active = href === "/" ? path === "/" : path.startsWith(href.split("/").slice(0, 2).join("/"));
        return (
          <Link
            key={href}
            href={href}
            aria-label={label}
            title={label}
            aria-current={active ? "page" : undefined}
            className={clsx(
              "grid h-9 w-9 place-items-center rounded-[10px] transition-colors",
              active ? "bg-ink text-white" : "text-ink-soft hover:bg-white hover:text-ink",
            )}
          >
            <Icon />
          </Link>
        );
      })}
    </nav>
  );
}
