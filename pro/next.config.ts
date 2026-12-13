import type { NextConfig } from "next";

import { buildBackendProxyRewrites } from "./src/config/backend-proxy";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  allowedDevOrigins: ["127.0.0.1"],
  async rewrites() {
    const backend = process.env.BACKEND_API_URL;
    return buildBackendProxyRewrites(backend);
  },
};

export default nextConfig;
