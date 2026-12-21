import withSerwistInit from "@serwist/next";
import type { NextConfig } from "next";

// 개발 중에는 서비스 워커를 끈다. 켜두면 "고쳤는데 화면이 안 바뀐다"가 상시로 발생한다.
const withSerwist = withSerwistInit({
  swSrc: "app/sw.ts",
  swDest: "public/sw.js",
  disable: process.env.NODE_ENV === "development",
});

const nextConfig: NextConfig = {
  // 작업 12 배포 스파이크: /api/_spike/* 만 FastAPI로 보낸다. 작업 13에서 /api/* 전체로 넓힌다.
  // beforeFiles여야 app/api 라우트보다 먼저 적용된다.
  async rewrites() {
    const apiOrigin = process.env.API_ORIGIN;
    if (!apiOrigin) return [];
    return {
      beforeFiles: [
        { source: "/api/_spike/:path*", destination: `${apiOrigin}/api/_spike/:path*` },
      ],
      afterFiles: [],
      fallback: [],
    };
  },
};

export default withSerwist(nextConfig);
