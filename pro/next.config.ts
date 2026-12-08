import type { NextConfig } from "next";

import { buildBackendProxyRewrites } from "./src/config/backend-proxy";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  allowedDevOrigins: ["127.0.0.1"],
  async rewrites() {
    const backend = process.env.BACKEND_API_URL;
    const routes = buildBackendProxyRewrites(backend);
    const financialPreview = process.env.E3_FINANCIAL_PREVIEW_URL;
    if (
      process.env.NODE_ENV === "development" &&
      backend === "http://127.0.0.1:8105" &&
      financialPreview === "http://127.0.0.1:8128"
    ) {
      routes.unshift(
        {
          source: "/api/pro/financial-center/clients/:clientId",
          destination: `${financialPreview}/api/pro/financial-center/clients/:clientId`,
        },
        {
          source: "/api/pro/document-work",
          destination: `${financialPreview}/api/pro/document-work`,
        },
      );
    }
    return routes;
  },
};

export default nextConfig;
