import type { Metadata, Viewport } from "next";
import { Gantari } from "next/font/google";
import "./globals.css";
import { ClaimDrawerProvider } from "@/components/claims/ClaimDrawer";

const gantari = Gantari({ variable: "--font-gantari", subsets: ["latin"], display: "swap" });

export const metadata: Metadata = {
  title: { default: "Rainfall Story", template: "%s · Rainfall Story" },
  description:
    "Rainfall and monsoon patterns told only with traceable numbers: every figure links to its dataset, method and a reproducible script.",
};

export const viewport: Viewport = { themeColor: "#d5dee3" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${gantari.variable} h-full antialiased`}>
      <body className="min-h-full">
        <a href="#main" className="sr-only-focusable glass fixed left-3 top-3 z-50 px-3 py-2 text-sm">
          Skip to content
        </a>
        <ClaimDrawerProvider>{children}</ClaimDrawerProvider>
      </body>
    </html>
  );
}
