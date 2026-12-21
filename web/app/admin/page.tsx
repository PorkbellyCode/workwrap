import { redirect } from "next/navigation";
import { refresh } from "next/cache";
import { apiServer, apiServerData, getMe, type UserStatus } from "@/lib/api/server";
import TopNav from "@/components/top-nav";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import UsageChart, { type DailyPoint } from "./usage-chart";
import UserFilter from "./user-filter";

type AdminUser = {
  id: string;
  email: string;
  status: UserStatus;
  requestedAt: string | null;
  createdAt: string;
  memoCount: number;
  summaryCount: number;
};

export default async function AdminPage({ searchParams }: PageProps<"/admin">) {
  const me = await getMe();
  if (!me) {
    redirect("/login");
  }
  if (!me.isAdmin) {
    redirect("/dashboard");
  }

  const params = await searchParams;
  const rawUser = params.user;
  const selectedUserId = typeof rawUser === "string" ? rawUser : null;

  const [{ users: perUser }, { trend }] = await Promise.all([
    apiServerData<{ users: AdminUser[] }>("/api/admin/users"),
    apiServerData<{ trend: DailyPoint[] }>(
      `/api/admin/usage${selectedUserId ? `?user=${encodeURIComponent(selectedUserId)}` : ""}`
    ),
  ]);

  const scoped = selectedUserId
    ? perUser.filter((u) => u.id === selectedUserId)
    : perUser;

  const scopedTotals = {
    memos: scoped.reduce((sum, u) => sum + u.memoCount, 0),
    summaries: scoped.reduce((sum, u) => sum + u.summaryCount, 0),
  };
  const pendingCount = perUser.filter((u) => u.status === "pending").length;

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-3xl flex-col gap-6 px-4 pt-6 pb-tab-bar sm:px-6 sm:pb-6">
      <TopNav current="admin" />

      {/* 필터는 차트 카드 안이 아니라 위쪽 한 줄에 두고, 아래 타일과 차트를 함께 스코프한다. */}
      <UserFilter users={perUser.map((u) => ({ id: u.id, email: u.email }))} />

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatTile label="사용자" value={perUser.length} />
        <StatTile label="승인 대기" value={pendingCount} />
        <StatTile label="메모" value={scopedTotals.memos} />
        <StatTile label="요약" value={scopedTotals.summaries} />
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium">최근 14일 사용량</CardTitle>
          <CardDescription>
            {selectedUserId
              ? `${scoped[0]?.email ?? "선택한 사용자"}, 일자별 생성 건수`
              : "전체 사용자 합계, 일자별 생성 건수"}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <UsageChart data={trend} />
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="text-sm font-medium">사용자</CardTitle>
          <CardDescription>
            승인 대기 중인 사용자가 위에 표시됩니다.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>이메일</TableHead>
                  <TableHead className="text-right">메모</TableHead>
                  <TableHead className="text-right">요약</TableHead>
                  <TableHead className="text-right">상태</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {perUser.map((user) => (
                  // 표는 명단이라 필터로 행을 숨기지 않고, 선택된 사용자만 강조한다.
                  <TableRow
                    key={user.id}
                    className={
                      user.id === selectedUserId ? "bg-muted/50" : undefined
                    }
                  >
                    <TableCell className="font-medium">{user.email}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {user.memoCount}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {user.summaryCount}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-2">
                        <span className="text-muted-foreground">
                          {STATUS_LABEL[user.status]}
                        </span>
                        {user.status === "pending" && (
                          <form
                            action={setUserStatus.bind(null, user.id, "active")}
                          >
                            <Button type="submit" size="sm">
                              승인
                            </Button>
                          </form>
                        )}
                        {user.status === "active" && (
                          <form
                            action={setUserStatus.bind(
                              null,
                              user.id,
                              "suspended"
                            )}
                          >
                            <Button type="submit" size="sm" variant="outline">
                              중지
                            </Button>
                          </form>
                        )}
                        {user.status === "suspended" && (
                          <form
                            action={setUserStatus.bind(null, user.id, "active")}
                          >
                            <Button type="submit" size="sm">
                              재승인
                            </Button>
                          </form>
                        )}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

async function setUserStatus(userId: string, status: UserStatus) {
  "use server";
  // 관리자 확인과 승인 시 기본 카테고리 보장은 API가 한다.
  await apiServer(`/api/admin/users/${encodeURIComponent(userId)}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  refresh();
}

const STATUS_LABEL: Record<UserStatus, string> = {
  pending: "미승인",
  active: "사용가능",
  suspended: "중지",
};

function StatTile({ label, value }: { label: string; value: number }) {
  return (
    <Card className="gap-1 py-4">
      <CardHeader className="pb-0">
        <CardDescription className="text-xs">{label}</CardDescription>
      </CardHeader>
      <CardContent>
        <p className="text-2xl font-semibold tabular-nums">{value}</p>
      </CardContent>
    </Card>
  );
}
