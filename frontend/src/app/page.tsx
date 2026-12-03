import Dashboard from "@/components/dashboard/Dashboard";

// Client-rendered from runtime API data; nothing here to validate for instant navigation.
export const instant = false;

export default function Home() {
  return <Dashboard />;
}
