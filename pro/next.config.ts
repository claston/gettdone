import type { NextConfig } from "next";

import { buildBackendProxyRewrites } from "./src/config/backend-proxy";

const nextConfig: NextConfig = {
  distDir: process.env.PRO_BUILD_DIRECTORY || ".next",
  reactStrictMode: true,
  async rewrites() {
    return buildBackendProxyRewrites(process.env.BACKEND_API_URL);
  },
};

export default nextConfig;
