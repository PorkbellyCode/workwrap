import type { PrecacheEntry, SerwistGlobalConfig } from "serwist";
import { Serwist } from "serwist";

declare global {
  interface WorkerGlobalScope extends SerwistGlobalConfig {
    __SW_MANIFEST: (PrecacheEntry | string)[] | undefined;
  }
}

declare const self: ServiceWorkerGlobalScope;

// 런타임 캐싱 전략은 일부러 넣지 않았다. 빌드 산출물 precache까지만 하고,
// 무엇을 얼마나 캐싱할지는 모바일에서 실제로 써 본 뒤에 정한다.
// (특히 /api/transcribe·요약은 SSE라 캐싱 전략을 잘못 걸면 스트림이 끊긴다.)
const serwist = new Serwist({
  precacheEntries: self.__SW_MANIFEST,
  skipWaiting: true,
  clientsClaim: true,
  // 내비게이션 프리로드를 끈다. 런타임 라우트가 없어 이 워커는 내비게이션에 respondWith를 하지 않는데,
  // 그 상태에서 프리로드가 켜져 있으면 브라우저가 프리로드 요청을 버리고 같은 요청을 한 번 더 보낸다.
  // 모든 페이지 이동이 서버에 두 번씩 도착했고, 일회용 code를 쓰는 OAuth 콜백(/api/auth/callback/google)은
  // 두 번째 요청이 invalid_grant로 실패해 로그인이 되지 않았다.
  navigationPreload: false,
});

// navigationPreload: false는 "켜지 않음"일 뿐이라, 이전 워커가 등록에 켜 둔 프리로드는 그대로 남는다.
// 새 워커가 활성화될 때 명시적으로 끈다.
self.addEventListener("activate", (event) => {
  event.waitUntil(
    self.registration.navigationPreload
      ? self.registration.navigationPreload.disable()
      : Promise.resolve()
  );
});

serwist.addEventListeners();
