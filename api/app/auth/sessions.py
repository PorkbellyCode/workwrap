"""DB 세션 발급·조회·삭제.

쿠키에는 무작위 원문 토큰을, DB에는 그 SHA-256 hex만 저장한다 — DB가 새어도
살아 있는 세션을 바로 쓸 수 없게. 요청마다 DB를 확인하므로 관리자의 '중지'가
다음 요청부터 즉시 반영된다. 나중에 조회가 병목이 되면 get_session_user 안쪽만
캐시(Redis 등)로 바꾸면 된다.
"""

import hashlib
import secrets
from datetime import timedelta

from fastapi import Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Session, User
from app.util import utc_now

SESSION_COOKIE = "ww_session"
SESSION_TTL = timedelta(days=30)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def create_session(db: AsyncSession, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    db.add(Session(session_token=hash_token(token), user_id=user_id, expires=utc_now() + SESSION_TTL))
    await db.commit()
    return token


async def get_session_user(db: AsyncSession, token: str) -> User | None:
    row = await db.execute(
        select(User)
        .join(Session, Session.user_id == User.id)
        .where(Session.session_token == hash_token(token), Session.expires > utc_now())
    )
    return row.scalar_one_or_none()


async def delete_session(db: AsyncSession, token: str) -> None:
    await db.execute(delete(Session).where(Session.session_token == hash_token(token)))
    await db.commit()


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", httponly=True, secure=True, samesite="lax")
