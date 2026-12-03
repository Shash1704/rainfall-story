import { DesignSystem } from "@/components/design/DesignSystem";

export const metadata = { title: "Design system" };
// Client-rendered from runtime API data; nothing here to validate for instant navigation.
export const instant = false;

export default function Page() {
  return <DesignSystem />;
}
