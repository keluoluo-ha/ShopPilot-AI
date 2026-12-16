import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Ant Design's cssinjs calls Math.random() while rendering, which conflicts
  // with Next 16 Cache Components prerender checks, so it stays disabled.
  cacheComponents: false,
};

export default nextConfig;
