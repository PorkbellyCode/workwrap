import withSerwistInit from "@serwist/next";
import type { NextConfig } from "next";

// 개발 중에는 서비스 워커를 끈다. 켜두면 "고쳤는데 화면이 안 바뀐다"가 상시로 발생한다.
const withSerwist = withSerwistInit({
  swSrc: "app/sw.ts",
  swDest: "public/sw.js",
  disable: process.env.NODE_ENV === "development",
});

const nextConfig: NextConfig = {
  // 백엔드는 FastAPI(api/)다. 브라우저는 같은 도메인의 /api/* 만 부르고, 여기서 FastAPI로 넘긴다.
  // 같은 도메인이라 세션 쿠키·CORS 문제가 없다. 프록시 경유 SSE·Set-Cookie는 작업 12에서 확인했다.
  async rewrites() {
    const apiOrigin = process.env.API_ORIGIN;
    if (!apiOrigin) {
      throw new Error("API_ORIGIN 환경변수가 없습니다.");
    }
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default withSerwist(nextConfig);
