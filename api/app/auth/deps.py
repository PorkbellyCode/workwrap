"""인가 의존성. 모든 판단은 요청마다 DB의 현재 상태로 한다."""

from fastapi import Cookie, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.sessions import SESSION_COOKIE, get_session_user
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError
from app.models import User, UserStatus


async def current_user(
    db: AsyncSession = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User:
    user = await get_session_user(db, token) if token else None
    if user is None:
        raise ApiError("UNAUTHORIZED", "로그인이 필요합니다.", 401)
    return user


async def active_user(user: User = Depends(current_user)) -> User:
    if user.status != UserStatus.active:
        raise ApiError("NOT_ACTIVE", "이용 승인이 필요합니다.", 403)
    return user


def is_admin(user: User) -> bool:
    admin_email = get_settings().admin_email
    return bool(admin_email) and user.email == admin_email


async def admin_user(user: User = Depends(current_user)) -> User:
    if not is_admin(user):
        raise ApiError("FORBIDDEN", "권한이 없습니다.", 403)
    return user
