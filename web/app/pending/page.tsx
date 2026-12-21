import { redirect } from "next/navigation";
import { refresh } from "next/cache";
import { apiServer, getMe } from "@/lib/api/server";
import Link from "next/link";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { ThemeToggle } from "@/components/theme-toggle";

export default async function PendingPage() {
  const me = await getMe();
  if (!me) {
    redirect("/login");
  }

  if (me.status === "active") {
    redirect("/dashboard");
  }

  return (
    <div className="relative mx-auto flex min-h-screen w-full max-w-sm flex-col justify-center gap-8 px-6 py-10">
      <div className="absolute top-4 right-4">
        <ThemeToggle />
      </div>

      {/* /login과 같은 워드마크 — 승인 전 화면끼리 톤을 맞춘다. */}
      <header className="flex flex-col items-center gap-2 text-center">
        <h1 className="text-3xl font-medium tracking-tight">
          Work<span className="text-brand">Wrap</span>
        </h1>
        <p className="text-sm text-balance text-muted-foreground">
          작업 중 남긴 음성 메모를 모아 하루를 요약해요.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle>
            {me?.status === "suspended"
              ? "이용이 중지됐어요"
              : "승인 대기 중이에요"}
          </CardTitle>
          <CardDescription>
            {me?.status === "suspended"
              ? `${me.email} 계정은 현재 이용이 중지됐어요. 문의가 필요하면 관리자에게 연락해주세요.`
              : `${me.email}로 로그인했어요. 이용하려면 관리자 승인이 필요해요.`}
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {me?.status === "suspended" ? null : me?.requestedAt ? (
            <p className="text-sm text-muted-foreground">
              이용 신청을 보냈어요. 승인되면 이용하실 수 있어요.
            </p>
          ) : (
            <form
              action={async () => {
                "use server";
                // 기록·알림 메일은 API가 한다. 알림 실패는 신청을 막지 않는다(API 쪽 규칙).
                await apiServer("/api/me/access-request", { method: "POST" });
                refresh();
              }}
            >
              <Button type="submit" className="w-full">
                이용 신청
              </Button>
            </form>
          )}

          {/* 기다리는 동안 할 수 있는 유일한 일. 중지된 사용자에게는 보여줄 이유가 없다. */}
          {me?.status !== "suspended" && (
            <Link
              href="/guide"
              className={buttonVariants({ variant: "outline", className: "w-full" })}
            >
              기다리는 동안 사용법 보기
            </Link>
          )}

          <form method="post" action="/api/auth/logout">
            <Button type="submit" variant="ghost" size="sm">
              로그아웃
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
