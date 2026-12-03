import type { Metadata } from "next";
import { PageShell } from "@/components/pages/PageShell";
import Sources from "@/components/pages/Sources";

export const metadata: Metadata = { title: "Sources" };

export default function Page() {
  return (
    <PageShell kicker="Provenance" title="Data sources" intro="Every dataset the app reads, with its version, licence, citation and the files we actually fetched (counts come from our download manifests, each file with a SHA-256).">
      <Sources />
    </PageShell>
  );
}
