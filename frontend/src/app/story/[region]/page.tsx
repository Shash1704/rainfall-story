import { Suspense } from "react";
import Story from "@/components/story/Story";

export default function Page() {
  return (
    <Suspense>
      <Story />
    </Suspense>
  );
}
