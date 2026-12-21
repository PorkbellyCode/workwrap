from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import admin_user
from app.db import get_db
from app.errors import ApiError
from app.models import Memo, Summary, User, UserStatus
from app.request_body import field, read_json
from app.routers.categories import ensure_default_category
from app.util import iso_utc, today_seoul

router = APIRouter(prefix="/api/admin")

TREND_DAYS = 14


def recent_dates() -> list[str]:
    """오늘(KST) 포함 최근 14일. 현행 관리자 화면과 같은 계산이다."""
    base = datetime.strptime(today_seoul(), "%Y-%m-%d")
    return [
        (base - timedelta(days=TREND_DAYS - 1 - i)).strftime("%Y-%m-%d") for i in range(TREND_DAYS)
    ]


@router.get("/users")
async def list_users(_: User = Depends(admin_user), db: AsyncSession = Depends(get_db)):
    memo_count = select(func.count(Memo.id)).where(Memo.user_id == User.id).scalar_subquery()
    summary_count = select(func.count(Summary.id)).where(Summary.user_id == User.id).scalar_subquery()
    rows = await db.execute(
        select(User, memo_count, summary_count).order_by(
            case((User.status == UserStatus.pending, 0), else_=1), User.created_at.desc()
        )
    )
    return {
        "users": [
            {
                "id": user.id,
                "email": user.email,
                "status": user.status.value,
                "requestedAt": iso_utc(user.requested_at) if user.requested_at else None,
                "createdAt": iso_utc(user.created_at),
                "memoCount": memos,
                "summaryCount": summaries,
            }
            for user, memos, summaries in rows.all()
        ]
    }


@router.get("/usage")
async def usage(
    request: Request, _: User = Depends(admin_user), db: AsyncSession = Depends(get_db)
):
    # 날짜 버킷은 현행과 같이 created_at(UTC)의 날짜로 나눈다 — 알려진 부정확성(개선사항 #7)을 그대로 둔다.
    selected_user = request.query_params.get("user") or None
    dates = recent_dates()
    since = datetime.strptime(dates[0], "%Y-%m-%d")

    async def daily(model) -> dict[str, int]:
        day = func.to_char(model.created_at, "YYYY-MM-DD")
        query = select(day, func.count()).where(model.created_at >= since).group_by(day)
        if selected_user:
            query = query.where(model.user_id == selected_user)
        return dict((await db.execute(query)).all())

    memos_by_day = await daily(Memo)
    summaries_by_day = await daily(Summary)
    return {
        "trend": [
            {"date": d, "memos": memos_by_day.get(d, 0), "summaries": summaries_by_day.get(d, 0)}
            for d in dates
        ]
    }


@router.patch("/users/{user_id}/status", status_code=204)
async def set_user_status(
    user_id: str,
    request: Request,
    _: User = Depends(admin_user),
    db: AsyncSession = Depends(get_db),
):
    raw = field(await read_json(request), "status")
    try:
        status = UserStatus(raw)
    except ValueError:
        raise ApiError("INVALID_STATUS", "status는 pending, active, suspended 중 하나여야 합니다.", 400)

    target = await db.get(User, user_id)
    if target is None:
        raise ApiError("NOT_FOUND", "사용자를 찾을 수 없습니다.", 404)
    target.status = status
    await db.commit()
    if status == UserStatus.active:
        # 승인·재승인 시점에 기본 카테고리를 보장해 카테고리 0개 상태를 없앤다.
        await ensure_default_category(db, user_id)
    return Response(status_code=204)
