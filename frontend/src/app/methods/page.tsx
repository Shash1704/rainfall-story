import type { Metadata } from "next";
import Methods from "@/components/pages/Methods";
import { PageShell } from "@/components/pages/PageShell";

export const metadata: Metadata = { title: "Methods" };

export default function Page() {
  return (
    <PageShell kicker="How it works" title="Methods" intro="Plain-language notes on every calculation, with formulas, parameters and references. Served from docs/METHODS.md, the same file the code is reviewed against.">
      <Methods />
    </PageShell>
  );
}
