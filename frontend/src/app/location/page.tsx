import type { Metadata } from "next";
import Location from "@/components/location/Location";

export const metadata: Metadata = { title: "Your place in the record" };

export default function Page() {
  return <Location />;
}
