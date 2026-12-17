import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep dev artifacts separate so `next build` cannot replace live dev chunks.
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
  output: "export",
  trailingSlash: true,
  basePath: "/botton_studio",
  assetPrefix: "/botton_studio/",
  images: { unoptimized: true },
};

export default nextConfig;
