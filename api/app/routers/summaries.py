import logging

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import active_user
from app.db import SessionLocal, get_db
from app.errors import ApiError
from app.models import Category, Memo, Summary, User
from app.request_body import field, read_json
from app.routers.memos import parse_date
from app.services import openai_client
from app.services.summary import SUMMARY_MODEL, build_summary_messages, summary_daily_limit
from app.sse import SSE_HEADERS, sse_event
from app.util import day_range_seoul, iso_utc, today_seoul, utc_now

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/summaries")


@router.post("")
async def create_summary(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    # 실패할 수 있는 검증은 전부 스트림을 열기 전에 끝낸다 — 열린 뒤에는 상태 코드를 바꿀 수 없다.
    body = await read_json(request)
    date_range = field(body, "dateRange")
    raw_from = field(date_range, "from", today_seoul())
    raw_to = field(date_range, "to", raw_from)
    raw_format = field(body, "format")
    fmt = raw_format if isinstance(raw_format, str) else "default"
    raw_category = field(body, "categoryId")
    category_id = raw_category if isinstance(raw_category, str) else ""

    selected_ids: list[str] | None = None
    if isinstance(body, dict) and "memoIds" in body:
        ids = body["memoIds"]
        if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
            raise ApiError("INVALID_MEMO_IDS", "memoIds는 문자열 배열이어야 합니다.", 400)
        if not ids:
            raise ApiError("EMPTY_MEMO_SELECTION", "요약에 포함할 메모를 하나 이상 선택하세요.", 422)
        selected_ids = ids

    date_from, date_to = parse_date(raw_from), parse_date(raw_to)
    if date_from is None or date_to is None or date_from > date_to:
        raise ApiError(
            "INVALID_DATE_RANGE",
            "dateRange는 YYYY-MM-DD 형식이어야 하고 from이 to보다 늦을 수 없습니다.",
            400,
        )

    category = await db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    )
    if category is None:
        raise ApiError("INVALID_CATEGORY", "카테고리를 찾을 수 없습니다.", 400)

    limit = summary_daily_limit()
    if limit is not None:
        # 소프트 삭제된 행도 센다 — 삭제로 상한을 우회하지 못하게.
        start, end = day_range_seoul(today_seoul())
        todays = await db.scalar(
            select(func.count(Summary.id)).where(
                Summary.user_id == user.id, Summary.created_at >= start, Summary.created_at < end
            )
        )
        if todays >= limit:
            raise ApiError("QUOTA_EXCEEDED", f"하루 요약 생성은 {limit}회까지 가능합니다.", 429)

    memo_query = select(Memo.id, Memo.text).where(
        Memo.user_id == user.id,
        Memo.category_id == category_id,
        Memo.log_date >= date_from,
        Memo.log_date <= date_to,
    )
    if selected_ids is not None:
        memo_query = memo_query.where(Memo.id.in_(selected_ids))
    rows = (await db.execute(memo_query.order_by(Memo.log_date, Memo.created_at))).all()
    if not rows:
        raise ApiError("NO_MEMOS_IN_RANGE", "해당 기간에 요약할 메모가 없습니다.", 422)

    # 번호는 한번 붙으면 바뀌지 않는다 — 소프트 삭제된 행까지 포함해 max + 1.
    latest = await db.scalar(
        select(func.max(Summary.version)).where(
            Summary.user_id == user.id,
            Summary.category_id == category_id,
            Summary.date_from == date_from,
            Summary.date_to == date_to,
            Summary.format == fmt,
        )
    )
    version = (latest or 0) + 1
    memo_ids = [row.id for row in rows]
    messages = build_summary_messages(
        [row.text for row in rows], category.name, user.context, category.context
    )

    # 스트리밍은 최대 60초 걸린다. 요청 세션을 그동안 열어 두면 Neon 연결을 트랜잭션째 붙잡으므로
    # 여기서 놓는다. 저장은 스트림 안에서 새 세션으로 한다.
    await db.close()

    async def stream():
        content = ""
        try:
            completion = await openai_client.get_openai().chat.completions.create(
                model=SUMMARY_MODEL,
                messages=messages,
                # 메모를 정리해 다시 쓰는 작업이라 추론 토큰이 필요 없다.
                reasoning_effort="none",
                stream=True,
            )
            async for chunk in completion:
                delta = chunk.choices[0].delta.content if chunk.choices else None
                if not delta:
                    continue
                content += delta
                yield sse_event({"type": "delta", "text": delta})

            # 요청 의존성 세션은 스트리밍 중 이미 닫혀 있을 수 있어 새 세션으로 저장한다.
            async with SessionLocal() as session:
                saved = Summary(
                    user_id=user.id,
                    category_id=category_id,
                    date_from=date_from,
                    date_to=date_to,
                    format=fmt,
                    version=version,
                    content=content,
                    memo_ids=memo_ids,
                )
                session.add(saved)
                await session.commit()
                await session.refresh(saved)
            yield sse_event(
                {
                    "type": "done",
                    "id": saved.id,
                    "version": version,
                    "memoIds": memo_ids,
                    "createdAt": iso_utc(saved.created_at),
                }
            )
        except Exception:
            logger.exception("summary stream failed")
            yield sse_event(
                {"type": "error", "code": "SUMMARY_FAILED", "message": "요약 생성에 실패했습니다."}
            )

    return StreamingResponse(stream(), headers=SSE_HEADERS)


@router.get("")
async def list_summaries(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    raw_date = request.query_params.get("date") or today_seoul()
    fmt = request.query_params.get("format") or "default"
    category_id = request.query_params.get("category") or ""
    day = parse_date(raw_date)
    if day is None:
        raise ApiError("INVALID_DATE", "date는 YYYY-MM-DD 형식이어야 합니다.", 400)
    if not category_id:
        raise ApiError("INVALID_CATEGORY", "category 쿼리 파라미터가 필요합니다.", 400)

    rows = (
        await db.execute(
            select(Summary)
            .where(
                Summary.user_id == user.id,
                Summary.category_id == category_id,
                Summary.date_from == day,
                Summary.date_to == day,
                Summary.format == fmt,
                Summary.deleted_at.is_(None),
            )
            .order_by(Summary.version)
        )
    ).scalars()
    return {
        "date": raw_date,
        "format": fmt,
        "summaries": [
            {
                "id": s.id,
                "version": s.version,
                "content": s.content,
                "memoIds": s.memo_ids,
                "createdAt": iso_utc(s.created_at),
            }
            for s in rows
        ],
    }


@router.delete("/{summary_id}", status_code=204)
async def delete_summary(
    summary_id: str, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    # 소프트 삭제 — 화면에서만 감추고 행은 남긴다(quota 집계 기준).
    summary = await db.scalar(
        select(Summary).where(
            Summary.id == summary_id, Summary.user_id == user.id, Summary.deleted_at.is_(None)
        )
    )
    if summary is None:
        raise ApiError("NOT_FOUND", "요약을 찾을 수 없습니다.", 404)
    summary.deleted_at = utc_now()
    await db.commit()
    return Response(status_code=204)
