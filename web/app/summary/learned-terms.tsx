"use client";

import { apiFetch } from "@/lib/api/client";
import { useEffect, useState } from "react";
import { X } from "lucide-react";

type Term = { id: string; term: string; heard: string | null };

// 녹음 결과에서 사용자가 고쳐 준 용어(영문 식별자·'~님'). 다음 녹음부터 전사 힌트로 쓰이고,
// 들린 말이 함께 있으면("레디스 → Redis") 전사 결과에서 그 말을 바꿔 준다.
// 잘못 배운 쌍은 여기서 지운다 — 사용자가 단어장을 직접 볼 수 없으면 오염돼도 알 수 없다.
export default function LearnedTerms({ categoryId }: { categoryId: string }) {
  const [terms, setTerms] = useState<Term[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch(`/api/categories/${categoryId}/terms`)
      .then((res) => (res.ok ? res.json() : { terms: [] }))
      .then((data) => {
        if (active) setTerms(data.terms);
      });
    return () => {
      active = false;
    };
  }, [categoryId]);

  async function remove(id: string) {
    const res = await apiFetch(`/api/categories/${categoryId}/terms/${id}`, { method: "DELETE" });
    if (!res.ok) {
      setError("용어를 지우지 못했어요.");
      return;
    }
    setError("");
    setTerms((prev) => prev?.filter((t) => t.id !== id) ?? null);
  }

  if (terms === null) return null;

  return (
    <section aria-labelledby="terms-heading" className="flex flex-col gap-1.5">
      <h2 id="terms-heading" className="px-4 text-[13px] text-muted-foreground">
        녹음이 배운 용어
      </h2>

      {terms.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 rounded-xl bg-card p-3">
          {terms.map((t) => (
            <li
              key={t.id}
              className="flex items-center gap-1 rounded-full bg-muted py-1 pr-1 pl-3 text-[15px]"
            >
              {t.heard && (
                <span className="text-muted-foreground">
                  {t.heard}
                  <span aria-hidden> → </span>
                </span>
              )}
              {t.term}
              <button
                type="button"
                onClick={() => remove(t.id)}
                aria-label={t.heard ? `${t.heard} → ${t.term} 지우기` : `${t.term} 지우기`}
                className="rounded-full p-1 text-muted-foreground outline-none focus-visible:bg-background active:bg-background"
              >
                <X aria-hidden className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}

      <p className={`px-4 text-[13px] ${error ? "text-destructive" : "text-muted-foreground"}`}>
        {error ||
          "녹음 결과에서 영어 용어나 '~님'을 고쳐 저장하면 여기에 쌓이고, 다음 녹음부터 고친 대로 받아 적어요."}
      </p>
    </section>
  );
}
