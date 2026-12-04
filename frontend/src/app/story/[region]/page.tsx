import { Suspense } from "react";
import Story from "@/components/story/Story";
import type { Story as StoryT } from "@/lib/types";

const API = process.env.RAINFALL_API_URL ?? "http://127.0.0.1:8000";

/** Fetch the story on the server so its title and first chapter arrive in the HTML.
 *  If the API cannot be reached here, the client fetches it (and shows "Source unavailable"
 *  if it still fails); nothing is substituted. */
async function getStory(region: string): Promise<StoryT | null> {
  if (!/^[a-z0-9_-]+$/.test(region)) return null;
  try {
    const r = await fetch(`${API}/api/stories/${region}-monsoon`, { signal: AbortSignal.timeout(3000) });
    return r.ok ? ((await r.json()) as StoryT) : null;
  } catch {
    return null;
  }
}

/** Static snapshot: pre-render every region's story; live server: pre-render India only. */
export async function generateStaticParams(): Promise<{ region: string }[]> {
  if (process.env.NEXT_PUBLIC_STATIC !== "1") return [{ region: "india" }];
  const r = await fetch(`${API}/api/regions`);
  const j = (await r.json()) as { regions: { id: string }[] };
  return j.regions.map((x) => ({ region: x.id }));
}

async function ServerStory({ params }: { params: Promise<{ region: string }> }) {
  const { region } = await params;
  return <Story initial={await getStory(region)} />;
}

export default function Page({ params }: PageProps<"/story/[region]">) {
  return (
    <Suspense
      fallback={
        <main id="main" className="px-5 pt-28 lg:ml-auto lg:w-[42%]" aria-busy="true">
          <div className="h-40 animate-pulse rounded-[16px] bg-surface-2" />
        </main>
      }
    >
      <ServerStory params={params} />
    </Suspense>
  );
}
