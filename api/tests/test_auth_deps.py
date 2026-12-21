from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select, update

from app.auth.deps import active_user, admin_user, current_user
from app.auth.sessions import SESSION_COOKIE, hash_token
from app.main import app
from app.models import Session, User, UserStatus
from app.util import utc_now

_router = APIRouter()


@_router.get("/api/__test__/current")
async def _current(user: User = Depends(current_user)):
    return {"id": user.id}


@_router.get("/api/__test__/active")
async def _active(user: User = Depends(active_user)):
    return {"id": user.id}


@_router.get("/api/__test__/admin")
async def _admin(user: User = Depends(admin_user)):
    return {"id": user.id}


app.include_router(_router)


async def test_no_cookie_is_401(client):
    res = await client.get("/api/__test__/current")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "UNAUTHORIZED"


async def test_unknown_token_is_401(client):
    client.cookies.set(SESSION_COOKIE, "not-a-real-token")
    res = await client.get("/api/__test__/current")
    assert res.status_code == 401


async def test_expired_session_is_401(client, db, make_user, login):
    user = await make_user()
    token = await login(user)
    await db.execute(
        update(Session)
        .where(Session.session_token == hash_token(token))
        .values(expires=utc_now() - timedelta(seconds=1))
    )
    await db.commit()
    res = await client.get("/api/__test__/current")
    assert res.status_code == 401


async def test_pending_user_blocked_on_active_route_but_allowed_on_current(client, make_user, login):
    await login(await make_user(status="pending"))
    blocked = await client.get("/api/__test__/active")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "NOT_ACTIVE"
    assert (await client.get("/api/__test__/current")).status_code == 200


async def test_suspended_user_blocked_on_active_route(client, make_user, login):
    await login(await make_user(status="suspended"))
    res = await client.get("/api/__test__/active")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "NOT_ACTIVE"


async def test_suspension_applies_on_next_request(client, db, make_user, login):
    user = await make_user(status="active")
    await login(user)
    assert (await client.get("/api/__test__/active")).status_code == 200
    await db.execute(update(User).where(User.id == user.id).values(status=UserStatus.suspended))
    await db.commit()
    res = await client.get("/api/__test__/active")
    assert res.status_code == 403


async def test_non_admin_is_forbidden(client, make_user, login):
    await login(await make_user(email="someone@example.com"))
    res = await client.get("/api/__test__/admin")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


async def test_admin_is_allowed(client, make_user, login):
    await login(await make_user(email="admin@example.com"))
    assert (await client.get("/api/__test__/admin")).status_code == 200


async def test_raw_token_is_not_stored(db, make_user, login):
    token = await login(await make_user())
    stored = (await db.execute(select(Session.session_token))).scalars().all()
    assert token not in stored
    assert hash_token(token) in stored
