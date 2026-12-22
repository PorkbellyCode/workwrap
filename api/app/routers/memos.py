from datetime import date

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import active_user
from app.db import get_db
from app.errors import ApiError
from app.models import Category, CategoryTerm, Memo, User
from app.request_body import field, read_json
from app.services.transcription import learn_terms
from app.util import DATE_PATTERN, create_id, iso_utc, today_seoul

router = APIRouter(prefix="/api/memos")


def parse_date(value: object) -> date | None:
    """YYYY-MM-DD 형식이면서 실제 달력 날짜일 때만 date. 아니면 None."""
    if not isinstance(value, str) or not DATE_PATTERN.match(value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def memo_json(memo: Memo) -> dict:
    return {
        "id": memo.id,
        "categoryId": memo.category_id,
        "logDate": memo.log_date.isoformat(),
        "text": memo.text,
        "audioUrl": memo.audio_url,
        "pinned": memo.pinned,
        "createdAt": iso_utc(memo.created_at),
    }


@router.post("", status_code=201)
async def create_memo(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    body = await read_json(request)
    raw_text = field(body, "text")
    text = raw_text.strip() if isinstance(raw_text, str) else ""
    audio_url = field(body, "audioUrl") if isinstance(field(body, "audioUrl"), str) else None
    category_id = field(body, "categoryId") if isinstance(field(body, "categoryId"), str) else ""
    log_date = parse_date(field(body, "logDate"))
    # 녹음으로 받은 원래 전사문. 손으로 쓴 메모면 없다.
    transcript = field(body, "transcript") if isinstance(field(body, "transcript"), str) else None

    if not text:
        raise ApiError("INVALID_TEXT", "메모 텍스트가 비어있습니다.", 400)
    if log_date is None:
        raise ApiError("INVALID_DATE", "logDate는 YYYY-MM-DD 형식이어야 합니다.", 400)

    owned = await db.scalar(
        select(Category.id).where(Category.id == category_id, Category.user_id == user.id)
    )
    if owned is None:
        raise ApiError("INVALID_CATEGORY", "카테고리를 찾을 수 없습니다.", 400)

    memo = Memo(
        user_id=user.id,
        category_id=category_id,
        log_date=log_date,
        text=text,
        audio_url=audio_url,
        transcript=transcript,
    )
    db.add(memo)
    if transcript:
        learned = learn_terms(transcript, text)
        if learned:
            # 이미 있는 (들린 말, 용어) 쌍(용어는 대소문자 무시)은 유니크 인덱스에 걸려 조용히 건너뛴다.
            await db.execute(
                pg_insert(CategoryTerm)
                .values(
                    [
                        {"id": create_id("term"), "category_id": category_id, "heard": heard, "term": term}
                        for heard, term in learned
                    ]
                )
                .on_conflict_do_nothing()
            )
    await db.commit()
    await db.refresh(memo)
    return memo_json(memo)


@router.get("")
async def list_memos(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    # log_date 기준 조회 — 타임존 변환이 개입하지 않는다.
    raw_date = request.query_params.get("date") or today_seoul()
    category_id = request.query_params.get("category")
    day = parse_date(raw_date)
    if day is None:
        raise ApiError("INVALID_DATE", "date는 YYYY-MM-DD 형식이어야 합니다.", 400)

    query = select(Memo).where(Memo.user_id == user.id, Memo.log_date == day)
    if category_id:
        query = query.where(Memo.category_id == category_id)
    memos = (await db.execute(query.order_by(Memo.created_at))).scalars()
    return {"date": raw_date, "memos": [memo_json(m) for m in memos]}


@router.get("/pinned")
async def list_pinned_memos(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    """`before` 이전 날짜에 남긴 고정 메모. 오늘 화면의 "고정된 메모"에 따라온다."""
    category_id = request.query_params.get("category") or ""
    before = parse_date(request.query_params.get("before"))
    if before is None:
        raise ApiError("INVALID_DATE", "before는 YYYY-MM-DD 형식이어야 합니다.", 400)
    if not category_id:
        raise ApiError("INVALID_CATEGORY", "category 쿼리 파라미터가 필요합니다.", 400)

    memos = (
        await db.execute(
            select(Memo)
            .where(
                Memo.user_id == user.id,
                Memo.category_id == category_id,
                Memo.pinned.is_(True),
                Memo.log_date < before,
            )
            .order_by(Memo.log_date, Memo.created_at)
        )
    ).scalars()
    return {"memos": [memo_json(m) for m in memos]}


@router.patch("/{memo_id}")
async def update_memo(
    memo_id: str,
    request: Request,
    user: User = Depends(active_user),
    db: AsyncSession = Depends(get_db),
):
    body = await read_json(request)
    changes: dict = {}

    if isinstance(body, dict) and "text" in body:
        raw = body["text"]
        text = raw.strip() if isinstance(raw, str) else ""
        if not text:
            raise ApiError("INVALID_TEXT", "메모 텍스트가 비어있습니다.", 400)
        changes["text"] = text

    if isinstance(body, dict) and "pinned" in body:
        if not isinstance(body["pinned"], bool):
            raise ApiError("INVALID_PINNED", "pinned는 boolean이어야 합니다.", 400)
        changes["pinned"] = body["pinned"]

    if not changes:
        raise ApiError("INVALID_TEXT", "메모 텍스트가 비어있습니다.", 400)

    memo = await db.scalar(select(Memo).where(Memo.id == memo_id, Memo.user_id == user.id))
    if memo is None:
        raise ApiError("NOT_FOUND", "메모를 찾을 수 없습니다.", 404)
    for key, value in changes.items():
        setattr(memo, key, value)
    await db.commit()
    return {
        "id": memo.id,
        "text": memo.text,
        "audioUrl": memo.audio_url,
        "pinned": memo.pinned,
        "createdAt": iso_utc(memo.created_at),
    }


@router.delete("/{memo_id}", status_code=204)
async def delete_memo(
    memo_id: str, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    memo = await db.scalar(select(Memo).where(Memo.id == memo_id, Memo.user_id == user.id))
    if memo is None:
        raise ApiError("NOT_FOUND", "메모를 찾을 수 없습니다.", 404)
    await db.delete(memo)
    await db.commit()
    return Response(status_code=204)
