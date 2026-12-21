import { apiServerData, requireActiveMe } from "@/lib/api/server";
import { todaySeoul } from "@/lib/date";
import type { Category } from "../dashboard/types";
import TopNav from "@/components/top-nav";
import CategoryTabs from "../dashboard/category-tabs";
import SummaryView from "./summary-view";

const DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/;

export default async function SummaryPage({
  searchParams,
}: PageProps<"/summary">) {
  const me = await requireActiveMe();

  const params = await searchParams;
  const rawDate = params.date;
  const date =
    typeof rawDate === "string" && DATE_PATTERN.test(rawDate)
      ? rawDate
      : todaySeoul();

  const { categories } = await apiServerData<{ categories: (Category & { context: string | null })[] }>(
    "/api/categories"
  );

  const rawCategory = params.category;
  const selectedCategory =
    (typeof rawCategory === "string" &&
      categories.find((category) => category.id === rawCategory)) ||
    categories[0];
  const selectedCategoryId = selectedCategory.id;

  const { summaries: initialSummaries } = await apiServerData<{
    summaries: {
      id: string;
      version: number;
      content: string;
      memoIds: string[];
      createdAt: string;
    }[];
  }>(
    `/api/summaries?date=${date}&category=${encodeURIComponent(selectedCategoryId)}&format=default`
  );

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-xl flex-col gap-4 px-6 pt-6 pb-tab-bar sm:pb-6">
      {/* 요약이 길어지면 이 페이지 자체가 스크롤된다 — 그때도 상단 메뉴·카테고리
          탭은 손 닿는 곳에 있어야 한다. sticky + bg-background로 고정하고,
          뒤에서 스크롤되는 내용이 비쳐 보이지 않게 막는다. */}
      <div className="sticky top-0 z-10 flex flex-col gap-4 border-b bg-background pb-3">
        <TopNav current="summary" />

        {/* 탑메뉴로 바로 들어오면 첫 카테고리에 떨어지므로, 여기서도 탭으로
            카테고리를 옮겨 볼 수 있어야 히스토리를 찾을 수 있다. */}
        <CategoryTabs
          categories={categories}
          selectedId={selectedCategoryId}
          date={date}
          basePath="/summary"
        />
      </div>

      <SummaryView
        date={date}
        categoryId={selectedCategoryId}
        categoryName={selectedCategory.name}
        initialSummaries={initialSummaries}
        userContext={me.context ?? ""}
        categoryContext={selectedCategory.context ?? ""}
      />
    </div>
  );
}
