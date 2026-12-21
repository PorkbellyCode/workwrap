// 브라우저에서 /api/* 를 부를 때 쓰는 fetch. 같은 도메인이라 세션 쿠키는 브라우저가 알아서 싣는다.
// 승인되지 않은 사용자(대기·중지)는 API가 403 NOT_ACTIVE로 막으므로, 그때는 /pending으로 보낸다.
export async function apiFetch(
  input: string,
  init?: RequestInit
): Promise<Response> {
  const res = await fetch(input, init);
  if (res.status === 403) {
    // 호출자가 본문을 다시 읽을 수 있도록 복제본으로 검사한다.
    const data = await res
      .clone()
      .json()
      .catch(() => null);
    if (data?.error?.code === "NOT_ACTIVE") {
      // 클라이언트 상태를 모두 버리고 서버가 다시 판정하게 전체 페이지 이동으로 보낸다.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/pending");
    }
  }
  return res;
}
