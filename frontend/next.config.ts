import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Keep dev artifacts separate so `next build` cannot replace live dev chunks.
  distDir: process.env.NODE_ENV === "development" ? ".next-dev" : ".next",
};

export default nextConfig;
