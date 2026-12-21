import pytest
from sqlalchemy import select

from app.models import User
from app.routers import me as me_router


@pytest.fixture
def sent_mail(monkeypatch):
    calls = []

    async def _send(subject, text):
        calls.append((subject, text))

    monkeypatch.setattr(me_router, "send_admin_mail", _send)
    return calls


async def test_get_me_for_pending_user(client, make_user, login):
    await login(await make_user(status="pending", email="p@example.com"))
    res = await client.get("/api/me")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "pending"
    assert body["email"] == "p@example.com"
    assert body["isAdmin"] is False
    assert body["requestedAt"] is None
    assert set(body) == {"id", "name", "email", "image", "status", "context", "requestedAt", "isAdmin"}


async def test_get_me_admin_flag(client, make_user, login):
    await login(await make_user(email="admin@example.com"))
    assert (await client.get("/api/me")).json()["isAdmin"] is True


async def test_get_me_requires_login(client):
    assert (await client.get("/api/me")).status_code == 401


async def test_patch_me_blocked_for_pending(client, make_user, login):
    await login(await make_user(status="pending"))
    res = await client.patch("/api/me", json={"context": "x"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "NOT_ACTIVE"


async def test_patch_me_context_too_long(client, make_user, login):
    await login(await make_user())
    res = await client.patch("/api/me", json={"context": "가" * 1001})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "CONTEXT_TOO_LONG"


async def test_patch_me_without_context_is_nothing_to_update(client, make_user, login):
    await login(await make_user())
    res = await client.patch("/api/me", content=b"")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "NOTHING_TO_UPDATE"


async def test_patch_me_trims_and_blank_becomes_null(client, db, make_user, login):
    user = await make_user()
    await login(user)
    res = await client.patch("/api/me", json={"context": "  백엔드 팀  "})
    assert res.json() == {"context": "백엔드 팀"}
    res = await client.patch("/api/me", json={"context": "   "})
    assert res.json() == {"context": None}


async def test_access_request_records_and_mails_once(client, db, make_user, login, sent_mail):
    user = await make_user(status="pending", email="p@example.com")
    await login(user)
    res = await client.post("/api/me/access-request")
    assert res.status_code == 204
    await db.refresh(user)
    assert user.requested_at is not None
    assert sent_mail == [("Workwrap 이용 신청", "p@example.com님이 이용을 신청했어요. /admin 에서 승인해주세요.")]

    assert (await client.post("/api/me/access-request")).status_code == 204
    assert len(sent_mail) == 1


async def test_access_request_ignored_for_suspended(client, db, make_user, login, sent_mail):
    user = await make_user(status="suspended")
    await login(user)
    assert (await client.post("/api/me/access-request")).status_code == 204
    await db.refresh(user)
    assert user.requested_at is None
    assert sent_mail == []


async def test_access_request_succeeds_when_mail_fails(client, make_user, login, monkeypatch):
    from app.services import mail

    class _DownClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, *args, **kwargs):
            raise RuntimeError("resend down")

    # 테스트 클라이언트는 이미 만들어져 있어 영향받지 않는다.
    monkeypatch.setattr(mail.httpx, "AsyncClient", _DownClient)
    await login(await make_user(status="pending"))
    assert (await client.post("/api/me/access-request")).status_code == 204
