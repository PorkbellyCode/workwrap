import pytest
from sqlalchemy import select

from app.auth.sessions import SESSION_COOKIE, hash_token
from app.models import Account, Session, User, UserStatus
from app.routers import auth as auth_router

USERINFO = {
    "sub": "google-sub-1",
    "email": "new@example.com",
    "name": "새 사용자",
    "picture": "https://example.com/p.png",
    "email_verified": True,
}
TOKENS = {"access_token": "at", "id_token": "it", "token_type": "Bearer", "expires_at": 123, "scope": "openid email profile"}


@pytest.fixture
def google_ok(monkeypatch):
    async def _exchange(request):
        return USERINFO, TOKENS

    monkeypatch.setattr(auth_router, "exchange_code", _exchange)


@pytest.fixture
def google_fail(monkeypatch):
    async def _exchange(request):
        raise RuntimeError("token exchange failed")

    monkeypatch.setattr(auth_router, "exchange_code", _exchange)


async def test_first_login_creates_pending_user_and_session(client, db, google_ok):
    res = await client.get("/api/auth/callback/google?code=c&state=s")
    assert res.status_code == 303
    assert res.headers["location"] == "/"
    set_cookie = res.headers["set-cookie"]
    assert f"{SESSION_COOKIE}=" in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()

    users = (await db.execute(select(User))).scalars().all()
    assert len(users) == 1
    assert users[0].status == UserStatus.pending
    assert users[0].id.startswith("usr_")
    accounts = (await db.execute(select(Account))).scalars().all()
    assert [(a.provider, a.provider_account_id) for a in accounts] == [("google", "google-sub-1")]

    token = res.cookies[SESSION_COOKIE]
    sessions = (await db.execute(select(Session.session_token))).scalars().all()
    assert sessions == [hash_token(token)]


async def test_existing_account_logs_into_same_user(client, db, make_user, google_ok):
    user = await make_user(status="active", email="old@example.com")
    db.add(Account(user_id=user.id, type="oidc", provider="google", provider_account_id="google-sub-1"))
    await db.commit()

    res = await client.get("/api/auth/callback/google?code=c&state=s")
    assert res.status_code == 303

    users = (await db.execute(select(User))).scalars().all()
    assert [u.id for u in users] == [user.id]
    assert users[0].status == UserStatus.active


async def test_existing_email_without_account_gets_linked(client, db, make_user, google_ok):
    user = await make_user(status="active", email="new@example.com")
    await client.get("/api/auth/callback/google?code=c&state=s")
    accounts = (await db.execute(select(Account))).scalars().all()
    assert [a.user_id for a in accounts] == [user.id]
    assert len((await db.execute(select(User))).scalars().all()) == 1


async def test_failed_exchange_redirects_to_login(client, db, google_fail):
    res = await client.get("/api/auth/callback/google?code=c&state=s")
    assert res.status_code == 303
    assert res.headers["location"] == "/login"
    assert (await db.execute(select(Session))).scalars().all() == []


async def test_logout_deletes_session_and_clears_cookie(client, db, make_user, login):
    await login(await make_user())
    res = await client.post("/api/auth/logout")
    assert res.status_code == 303
    assert res.headers["location"] == "/login"
    assert f'{SESSION_COOKIE}=""' in res.headers["set-cookie"] or "Max-Age=0" in res.headers["set-cookie"]
    assert (await db.execute(select(Session))).scalars().all() == []


async def test_logout_without_session_still_redirects(client):
    res = await client.post("/api/auth/logout")
    assert res.status_code == 303
    assert res.headers["location"] == "/login"


@pytest.fixture
def google_unverified(monkeypatch):
    async def _exchange(request):
        return {**USERINFO, "email_verified": False}, TOKENS

    monkeypatch.setattr(auth_router, "exchange_code", _exchange)


async def test_unverified_email_cannot_create_user(client, db, google_unverified):
    res = await client.get("/api/auth/callback/google?code=c&state=s")
    assert res.status_code == 303
    assert res.headers["location"] == "/login"
    assert (await db.execute(select(User))).scalars().all() == []
    assert (await db.execute(select(Session))).scalars().all() == []


async def test_unverified_email_cannot_link_to_existing_admin(client, db, make_user, google_unverified):
    await make_user(status="active", email="new@example.com")
    res = await client.get("/api/auth/callback/google?code=c&state=s")
    assert res.headers["location"] == "/login"
    assert (await db.execute(select(Account))).scalars().all() == []
    assert (await db.execute(select(Session))).scalars().all() == []
