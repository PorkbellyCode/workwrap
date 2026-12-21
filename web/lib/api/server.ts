// 서버 컴포넌트·Server Action에서 FastAPI를 부르는 유일한 통로.
// rewrite를 거치지 않고 API_ORIGIN으로 직접 호출하며, 들어온 요청의 세션 쿠키를 그대로 전달한다.
// 인증·인가 판단은 전부 FastAPI가 한다 — 여기서는 응답 상태로 화면 이동만 결정한다.
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

export const SESSION_COOKIE = "ww_session";

export type UserStatus = "pending" | "active" | "suspended";

export type Me = {
  id: string;
  name: string | null;
  email: string;
  image: string | null;
  status: UserStatus;
  context: string | null;
  requestedAt: string | null;
  isAdmin: boolean;
};

function apiOrigin() {
  const origin = process.env.API_ORIGIN;
  if (!origin) {
    throw new Error("API_ORIGIN 환경변수가 없습니다.");
  }
  return origin;
}

export async function apiServer<T>(
  path: string,
  init?: RequestInit
): Promise<{ status: number; data: T | null }> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  const headers = new Headers(init?.headers);
  if (token) {
    headers.set("cookie", `${SESSION_COOKIE}=${token}`);
  }
  const res = await fetch(`${apiOrigin()}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });
  const data =
    res.status === 204 ? null : ((await res.json().catch(() => null)) as T | null);
  return { status: res.status, data };
}

// 로그인 안 됨(401)이면 null. 그 밖의 실패는 화면이 조용히 로그인으로 튀지 않게 예외로 올린다.
export async function getMe(): Promise<Me | null> {
  const { status, data } = await apiServer<Me>("/api/me");
  if (status === 401) return null;
  if (status !== 200 || !data) {
    throw new Error(`/api/me 실패: ${status}`);
  }
  return data;
}

export async function requireActiveMe(): Promise<Me> {
  const me = await getMe();
  if (!me) redirect("/login");
  if (me.status !== "active") redirect("/pending");
  return me;
}

// 응답이 200이 아니면 예외 — 서버 컴포넌트에서 반드시 있어야 하는 데이터용.
export async function apiServerData<T>(path: string): Promise<T> {
  const { status, data } = await apiServer<T>(path);
  if (status !== 200 || data === null) {
    throw new Error(`${path} 실패: ${status}`);
  }
  return data;
}
