from datetime import date, timedelta

from sqlalchemy import select

from app.models import Summary
from app.util import utc_now


def _summary(category, version, deleted_at):
    return Summary(
        user_id=category.user_id,
        category_id=category.id,
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 1),
        version=version,
        content="x",
        memo_ids=[],
        deleted_at=deleted_at,
    )


async def test_purges_only_old_soft_deleted(client, db, make_user, make_category):
    category = await make_category(await make_user())
    old = _summary(category, 1, utc_now() - timedelta(days=31))
    recent = _summary(category, 2, utc_now() - timedelta(days=1))
    alive = _summary(category, 3, None)
    db.add_all([old, recent, alive])
    await db.commit()

    res = await client.get(
        "/api/cron/purge-summaries", headers={"Authorization": "Bearer test-cron-secret"}
    )
    assert res.status_code == 200
    body = res.json()
    assert body["purged"] == 1
    assert body["cutoff"].endswith("Z")
    remaining = (await db.execute(select(Summary.version).order_by(Summary.version))).scalars().all()
    assert remaining == [2, 3]


async def test_wrong_secret_is_plain_401(client):
    res = await client.get("/api/cron/purge-summaries", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401
    assert res.text == "Unauthorized"
    assert (await client.get("/api/cron/purge-summaries")).status_code == 401
