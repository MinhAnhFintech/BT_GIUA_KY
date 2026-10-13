import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Docker: gom server + dependency tối thiểu vào .next/standalone
  output: "standalone",
  cacheComponents: true,
  // Dev server mặc định chỉ cho "localhost"; mở bằng 127.0.0.1 (nhanh hơn trên Windows) thì cần khai báo
  allowedDevOrigins: ["127.0.0.1"],
  partialPrefetching: true,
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
