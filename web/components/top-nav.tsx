import { getMe } from "@/lib/api/server";
import { Button, buttonVariants } from "@/components/ui/button";
import { ThemeToggle } from "@/components/theme-toggle";
import NavLink from "@/components/nav-link";
import TabBar from "@/components/tab-bar";
import Link from "next/link";
import { CircleHelp, LogOut } from "lucide-react";

// 대시보드/관리 페이지 공통 상단 메뉴.
// "관리" 링크는 관리자에게만 노출한다(판단은 API의 isAdmin, 접근 제어는 /admin과 API가 따로 한다).
export default async function TopNav({
  current,
}: {
  current: "dashboard" | "summary" | "admin";
}) {
  const me = await getMe();
  const isAdmin = me?.isAdmin ?? false;

  // "홈"은 별도 링크로 두지 않는다 — 사이트명이 그 역할을 한다.
  const links = [
    { href: "/summary", label: "요약", key: "summary" as const },
    ...(isAdmin
      ? [{ href: "/admin", label: "관리", key: "admin" as const }]
      : []),
  ];

  return (
    <header className="flex items-center justify-between gap-4 border-b pb-4">
      <nav className="flex items-center gap-1">
        {/* 사이트명 자체가 홈(=대시보드) 링크다. 모노톤에서 유일하게 색이 붙는 자리인데,
            전체를 물들이지 않고 "Wrap"에만 오렌지를 준다. */}
        <Link href="/dashboard" className="pr-2 text-xl font-medium">
          Work<span className="text-brand">Wrap</span>
        </Link>
        {/* 모바일에서는 같은 링크가 하단 탭 바(TabBar)로 내려간다. */}
        <div className="hidden items-center gap-1 sm:flex">
          {links.map((link) => (
            <NavLink
              key={link.key}
              href={link.href}
              label={link.label}
              current={link.key === current}
            />
          ))}
        </div>
      </nav>

      <div className="flex items-center gap-2">
        {/* 가이드는 가끔 찾는 곳이라 하단 탭 바가 아니라 여기 둔다. 헤더는 모바일·데스크톱
            모두에 보여서 진입점이 한 곳으로 충분하다. */}
        <Link
          href="/guide"
          aria-label="사용법"
          className={buttonVariants({ variant: "ghost", size: "icon" })}
        >
          <CircleHelp className="size-4" />
        </Link>
        <ThemeToggle />
        {/* 로그아웃은 FastAPI가 세션을 지우고 /login으로 돌려보낸다(같은 도메인 rewrite 경유). */}
        <form method="post" action="/api/auth/logout">
          <Button type="submit" variant="outline" size="sm">
            {/* 좁은 화면에서는 아이콘만 — 관리자에게는 "관리" 링크가 하나 더 붙어
                헤더가 뷰포트를 넘긴다. 글자는 sr-only로 남아 낭독기에는 그대로 읽힌다. */}
            <LogOut className="sm:hidden" />
            <span className="sr-only sm:not-sr-only">로그아웃</span>
          </Button>
        </form>
      </div>
      <TabBar current={current} isAdmin={isAdmin} />
    </header>
  );
}
