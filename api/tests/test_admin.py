from datetime import timedelta

from sqlalchemy import select

from app.models import Category, UserStatus
from app.util import today_seoul, utc_now


async def _admin(make_user, login):
    admin = await make_user(email="admin@example.com")
    await login(admin)
    return admin


async def test_non_admin_forbidden(client, make_user, login):
    target = await make_user(status="pending")
    await login(await make_user(email="someone@example.com"))
    for res in [
        await client.get("/api/admin/users"),
        await client.get("/api/admin/usage"),
        await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "active"}),
    ]:
        assert (res.status_code, res.json()["error"]["code"]) == (403, "FORBIDDEN")


async def test_users_list_pending_first_then_newest(client, db, make_user, login, make_category, make_memo):
    admin = await _admin(make_user, login)
    older_active = await make_user(created_at=utc_now() - timedelta(days=3))
    pending = await make_user(status="pending", created_at=utc_now() - timedelta(days=5))
    category = await make_category(older_active)
    await make_memo(category)
    await make_memo(category)

    res = await client.get("/api/admin/users")
    assert res.status_code == 200
    users = res.json()["users"]
    assert [u["id"] for u in users] == [pending.id, admin.id, older_active.id]
    row = next(u for u in users if u["id"] == older_active.id)
    assert set(row) == {"id", "email", "status", "requestedAt", "createdAt", "memoCount", "summaryCount"}
    assert (row["memoCount"], row["summaryCount"], row["status"]) == (2, 0, "active")


async def test_usage_returns_14_days_with_zero_fill(client, make_user, login, make_category, make_memo):
    admin = await _admin(make_user, login)
    category = await make_category(admin)
    await make_memo(category)  # created_at = now
    other = await make_category(await make_user())
    await make_memo(other)

    trend = (await client.get("/api/admin/usage")).json()["trend"]
    assert len(trend) == 14
    assert trend[-1]["date"] == today_seoul()
    assert sum(p["memos"] for p in trend) == 2
    assert all(set(p) == {"date", "memos", "summaries"} for p in trend)

    scoped = (await client.get(f"/api/admin/usage?user={admin.id}")).json()["trend"]
    assert sum(p["memos"] for p in scoped) == 1


async def test_activate_creates_default_category_once(client, db, make_user, login):
    await _admin(make_user, login)
    target = await make_user(status="pending")
    res = await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "active"})
    assert res.status_code == 204
    await db.refresh(target)
    assert target.status == UserStatus.active
    names = (await db.execute(select(Category.name).where(Category.user_id == target.id))).scalars().all()
    assert names == ["Work"]

    await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "suspended"})
    await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "active"})
    names = (await db.execute(select(Category.name).where(Category.user_id == target.id))).scalars().all()
    assert names == ["Work"]


async def test_suspend_user(client, db, make_user, login):
    await _admin(make_user, login)
    target = await make_user()
    assert (await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "suspended"})).status_code == 204
    await db.refresh(target)
    assert target.status == UserStatus.suspended


async def test_status_errors(client, make_user, login):
    await _admin(make_user, login)
    target = await make_user()
    res = await client.patch(f"/api/admin/users/{target.id}/status", json={"status": "banned"})
    assert (res.status_code, res.json()["error"]["code"]) == (400, "INVALID_STATUS")
    res = await client.patch("/api/admin/users/usr_nope/status", json={"status": "active"})
    assert (res.status_code, res.json()["error"]["code"]) == (404, "NOT_FOUND")


