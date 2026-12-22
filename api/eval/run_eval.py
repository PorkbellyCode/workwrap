"""전사·요약 품질 측정. 같은 녹음 30개로 설정을 바꿔 가며 비교한다.

    uv run python -m eval.run_eval --audio ~/eval-audio --label baseline --context eval/context-2026-12-22.json
    uv run python -m eval.run_eval ... --prompt-mode terms     # 서비스와 같은 용어 힌트
    uv run python -m eval.run_eval --label baseline --rescore  # API 호출 없이 다시 채점

OPENAI_API_KEY가 필요하다. 녹음 파일(개인 음성)은 레포에 넣지 않는다.

녹음 파일은 대본 번호(1-1.m4a … 5-6.m4a)로 짝짓는다. 전사·요약 호출은 서비스와 같은 모델·인자를 쓴다.
결과는 eval/results/<label>.json 과 .md 로 남는다.
"""

import argparse
import asyncio
import json
import re
import statistics
import time
from pathlib import Path

from openai import AsyncOpenAI

from app.services.summary import SUMMARY_MODEL, build_summary_messages
from app.services.transcription import TRANSCRIBE_MODEL, extract_terms

HERE = Path(__file__).parent
CASES = json.loads((HERE / "cases.json").read_text())

# 숫자·표기 차이는 오류로 세지 않는다(대본 "녹음 방법" 참고).
EQUIVALENTS = [("디비", "db"), ("서른다섯", "35"), ("쉰여섯", "56"), ("다섯", "5"), ("두개", "2개"), ("플러스원", "플러스1"), ("풀리퀘스트", "pr"), ("오픈ai", "openai")]


def normalize(text: str) -> str:
    s = re.sub(r"[\s\.,·_\-!?\"'“”‘’()]", "", text.lower())
    for a, b in EQUIVALENTS:
        s = s.replace(a, b)
    return s


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def matches(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


async def transcribe(client: AsyncOpenAI, path: Path, prompt: str | None, model: str) -> dict:
    extra = {"prompt": prompt} if prompt else {}
    started = time.perf_counter()
    first = None
    text = ""
    usage = None
    stream = await client.audio.transcriptions.create(
        file=(path.name, path.read_bytes(), "audio/wav" if path.suffix == ".wav" else "audio/mp4"),
        model=model,
        language="ko",
        stream=True,
        **extra,
    )
    async for event in stream:
        if event.type == "transcript.text.delta" and first is None:
            first = time.perf_counter() - started
        elif event.type == "transcript.text.done":
            text = event.text
            usage = getattr(event, "usage", None)
    total = time.perf_counter() - started
    return {
        "text": text,
        "first_s": round(first or total, 2),
        "total_s": round(total, 2),
        "usage": usage.model_dump() if usage else None,
    }


async def summarize(client: AsyncOpenAI, texts: list[str], user_ctx: str | None, cat_ctx: str | None) -> dict:
    messages = build_summary_messages(texts, "WorkWrap", user_ctx, cat_ctx)
    started = time.perf_counter()
    first = None
    content = ""
    usage = None
    stream = await client.chat.completions.create(
        model=SUMMARY_MODEL,
        messages=messages,
        reasoning_effort="none",
        stream=True,
        stream_options={"include_usage": True},
    )
    async for chunk in stream:
        if chunk.usage:
            usage = chunk.usage.model_dump()
        if chunk.choices and chunk.choices[0].delta.content:
            first = first or (time.perf_counter() - started)
            content += chunk.choices[0].delta.content
    return {"content": content, "first_s": round(first or 0, 2), "total_s": round(time.perf_counter() - started, 2), "usage": usage}


def score_summary(day: str, content: str) -> dict:
    key = CASES["summary_keys"][day]
    kept = [name for name, pat in key["must"] if matches(pat, content)]
    missing = [name for name, pat in key["must"] if not matches(pat, content)]
    leaked = [name for name, pat in key["must_not"] if matches(pat, content)]
    return {"kept": len(kept), "total": len(key["must"]), "missing": missing, "leaked": leaked}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", type=Path, required=True)
    ap.add_argument("--label", required=True)
    ap.add_argument("--context", type=Path, help='{"user": ..., "category": ...} 요약 배경정보')
    ap.add_argument("--transcribe-prompt", type=Path, help="전사 prompt로 넘길 텍스트 파일")
    ap.add_argument("--model", default=TRANSCRIBE_MODEL, help="전사 모델")
    ap.add_argument(
        "--prompt-mode",
        choices=["none", "file", "context", "terms", "recent"],
        default="none",
        help="context: 카테고리 배경정보를 prompt로 / recent: 직전 메모 전사 5개를 prompt로",
    )
    ap.add_argument("--ext", default="m4a", help="녹음 파일 확장자 (전처리 변형은 wav)")
    ap.add_argument("--no-summary", action="store_true", help="전사만 측정")
    ap.add_argument("--rescore", action="store_true", help="API를 다시 부르지 않고 저장된 결과만 다시 채점")
    args = ap.parse_args()
    if args.rescore:
        rescore(HERE / "results" / f"{args.label}.json")
        return

    ctx = json.loads(args.context.read_text()) if args.context else {}
    prompt = None
    if args.prompt_mode == "file":
        prompt = args.transcribe_prompt.read_text().strip()
    elif args.prompt_mode == "context":
        prompt = ctx["category"]
    elif args.prompt_mode == "terms":
        prompt = extract_terms(ctx["category"])
    client = AsyncOpenAI()

    memos = []
    for case in CASES["memos"]:
        if args.prompt_mode == "recent":
            # 실제 앱에서처럼 앞서 남긴 메모(이 실행의 전사 결과, 오인식 포함)만 쓴다.
            prompt = "\n".join(m["hyp"] for m in memos[-5:]) or None
        result = await transcribe(client, args.audio / f"{case['id']}.{args.ext}", prompt, args.model)
        ref, hyp = normalize(case["text"]), normalize(result["text"])
        hits = [name for name, pat in case["keywords"] if matches(pat, result["text"])]
        memos.append({
            **case,
            "hyp": result["text"],
            "errors": edit_distance(ref, hyp),
            "chars": len(ref),
            "keywords_hit": hits,
            "keywords_miss": [name for name, _ in case["keywords"] if name not in hits],
            **{k: result[k] for k in ("first_s", "total_s", "usage")},
        })
        print(f"{case['id']} {memos[-1]['errors']}/{memos[-1]['chars']}  {result['text']}", flush=True)

    summaries = {}
    for day in ([] if args.no_summary else ["1", "2", "3", "4", "5"]):
        day_memos = [m for m in memos if str(m["day"]) == day]
        for source in ("script", "transcript"):
            texts = [m["text"] if source == "script" else m["hyp"] for m in day_memos]
            result = await summarize(client, texts, ctx.get("user"), ctx.get("category"))
            summaries[f"{day}-{source}"] = {**result, **score_summary(day, result["content"])}
            print(f"요약 {day} {source}: {summaries[f'{day}-{source}']['kept']}/{summaries[f'{day}-{source}']['total']}", flush=True)

    out = {"label": args.label, "model": args.model, "prompt_mode": args.prompt_mode, "context": ctx, "memos": memos, "summaries": summaries}
    results = HERE / "results"
    results.mkdir(exist_ok=True)
    (results / f"{args.label}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2))
    (results / f"{args.label}.md").write_text(report(out))
    print(report(out))


def rescore(path: Path) -> None:
    out = json.loads(path.read_text())
    cases = {c["id"]: c for c in CASES["memos"]}
    for m in out["memos"]:
        m["keywords"] = cases[m["id"]]["keywords"]
        m["keywords_hit"] = [n for n, pat in m["keywords"] if matches(pat, m["hyp"])]
        m["keywords_miss"] = [n for n, _ in m["keywords"] if n not in m["keywords_hit"]]
    for key, s in out["summaries"].items():
        s.update(score_summary(key.split("-")[0], s["content"]))
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    path.with_suffix(".md").write_text(report(out))
    print(report(out))


def report(out: dict) -> str:
    memos = out["memos"]
    errors = sum(m["errors"] for m in memos)
    chars = sum(m["chars"] for m in memos)
    kw_hit = sum(len(m["keywords_hit"]) for m in memos)
    kw_all = sum(len(m["keywords"]) for m in memos)
    lines = [f"# {out['label']}", "", "## 전사", f"- CER: {100 * errors / chars:.1f}% ({errors}/{chars}자)",
             f"- 핵심어 정확도: {kw_hit}/{kw_all} ({100 * kw_hit / kw_all:.0f}%)",
             f"- 첫 글자까지 중앙값 {statistics.median(m['first_s'] for m in memos):.2f}초, 완료까지 중앙값 {statistics.median(m['total_s'] for m in memos):.2f}초"]
    by_cond: dict[str, list[int]] = {}
    for m in memos:
        e = by_cond.setdefault(m["cond"], [0, 0])
        e[0] += m["errors"]
        e[1] += m["chars"]
    lines.append("- 조건별 CER: " + " · ".join(f"{k} {100 * e / c:.1f}%" for k, (e, c) in by_cond.items()))
    misses = [f"{m['id']}: {', '.join(m['keywords_miss'])}" for m in memos if m["keywords_miss"]]
    lines += ["- 놓친 핵심어: " + (" / ".join(misses) or "없음"), "", "## 요약 (사실 보존 / 섞여 들어간 업무 외·틀린 값)"]
    for source in ("script", "transcript") if out["summaries"] else ():
        kept = sum(out["summaries"][f"{d}-{source}"]["kept"] for d in "12345")
        total = sum(out["summaries"][f"{d}-{source}"]["total"] for d in "12345")
        leaked = sum(len(out["summaries"][f"{d}-{source}"]["leaked"]) for d in "12345")
        lines.append(f"- {source}: {kept}/{total} ({100 * kept / total:.0f}%), 새어 든 것 {leaked}개")
        for d in "12345":
            s = out["summaries"][f"{d}-{source}"]
            lines.append(f"  - {d}일차 {s['kept']}/{s['total']} 빠짐: {', '.join(s['missing']) or '-'} / 새어 듦: {', '.join(s['leaked']) or '-'}")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    asyncio.run(main())
