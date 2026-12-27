import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Build the website as plain files in `out/`, which any web host can publish as they are.
  // Every visitor gets the same page, and the browser asks the backend for everything else.
  // In return, features that need a Next.js server, such as Cache Components, are not available.
  output: "export",
  // The button of `next dev`. In its usual corner it would cover the sidebar's "Add a key".
  devIndicators: { position: "bottom-right" },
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
