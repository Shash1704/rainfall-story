import type { NextConfig } from "next";

const API = process.env.RAINFALL_API_URL ?? "http://127.0.0.1:8000";
// NEXT_PUBLIC_STATIC=1: export a static snapshot (GitHub Pages) that reads pre-saved API files.
const STATIC = process.env.NEXT_PUBLIC_STATIC === "1";

const nextConfig: NextConfig = {
  ...(STATIC
    ? { output: "export" as const, distDir: ".next-static", basePath: process.env.NEXT_PUBLIC_BASE_PATH ?? "", trailingSlash: true,
        images: { unoptimized: true } }
    : { cacheComponents: true, partialPrefetching: true }),
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser talks to one origin; Next proxies /api/* to the FastAPI backend.
  ...(STATIC
    ? {}
    : {
        async rewrites() {
          return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
        },
      }),
};

export default nextConfig;
