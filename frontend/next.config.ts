import type { NextConfig } from "next";

// A static site (plain HTML/JS files) for Render's Static Site. Everything talks to the backend from the
// browser, so there is no Next.js server. Cache Components and Partial Prefetching don't work with a
// static export (node_modules/next/dist/docs/app/guides/static-exports.md), so they stay off.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true, // /people/ -> people/index.html, which any static host serves
  images: { unoptimized: true },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
