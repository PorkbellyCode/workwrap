import logging

from fastapi import APIRouter, Cookie, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.google import exchange_code, redirect_to_google
from app.auth.sessions import (
    SESSION_COOKIE,
    clear_session_cookie,
    create_session,
    delete_session,
    set_session_cookie,
)
from app.db import get_db
from app.models import Account, User, UserStatus

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth")

TOKEN_FIELDS = ("access_token", "refresh_token", "expires_at", "token_type", "scope", "id_token")


async def upsert_google_user(
    db: AsyncSession,
    *,
    sub: str,
    email: str,
    name: str | None,
    image: str | None,
    tokens: dict,
) -> User:
    """Google 계정(sub)으로 사용자를 찾는다. Auth.js 시절 account 행을 그대로 이어받는다.

    account가 없고 같은 이메일 사용자가 있으면 연결한다(로그인 수단이 Google 하나뿐이라 안전).
    둘 다 없으면 승인 대기(pending) 사용자로 새로 만든다.
    """
    account = (
        await db.execute(
            select(Account).where(Account.provider == "google", Account.provider_account_id == sub)
        )
    ).scalar_one_or_none()

    if account is not None:
        user = await db.get(User, account.user_id)
    else:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            user = User(email=email, name=name, image=image, status=UserStatus.pending)
            db.add(user)
            await db.flush()
        account = Account(user_id=user.id, type="oidc", provider="google", provider_account_id=sub)
        db.add(account)

    for field in TOKEN_FIELDS:
        if field in tokens:
            setattr(account, field, tokens[field])

    await db.commit()
    return user


@router.get("/login/google")
async def login_google(request: Request):
    return await redirect_to_google(request)


@router.get("/callback/google")
async def callback_google(request: Request, db: AsyncSession = Depends(get_db)):
    try:
        userinfo, tokens = await exchange_code(request)
    except Exception:
        logger.exception("google oauth exchange failed")
        return RedirectResponse("/login", status_code=303)

    sub = userinfo.get("sub")
    email = userinfo.get("email")
    # 이메일로 계정을 연결하고 관리자도 이메일로 판정하므로, Google이 확인한 이메일만 받는다.
    if not sub or not email or userinfo.get("email_verified") is not True:
        return RedirectResponse("/login", status_code=303)

    user = await upsert_google_user(
        db,
        sub=sub,
        email=email,
        name=userinfo.get("name"),
        image=userinfo.get("picture"),
        tokens=tokens,
    )
    token = await create_session(db, user.id)
    response = RedirectResponse("/", status_code=303)
    set_session_cookie(response, token)
    return response


@router.post("/logout")
async def logout(
    db: AsyncSession = Depends(get_db),
    token: str | None = Cookie(default=None, alias=SESSION_COOKIE),
):
    if token:
        await delete_session(db, token)
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookie(response)
    return response
