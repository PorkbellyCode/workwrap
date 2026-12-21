import re
from app.models import Memo

ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")


async def test_create_memo(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    res = await client.post(
        "/api/memos",
        json={"text": "  발주 확인  ", "categoryId": category.id, "logDate": "2026-12-21"},
    )
    assert res.status_code == 201
    body = res.json()
    assert set(body) == {"id", "categoryId", "logDate", "text", "audioUrl", "pinned", "createdAt"}
    assert body["text"] == "발주 확인"
    assert body["logDate"] == "2026-12-21"
    assert body["pinned"] is False
    assert body["audioUrl"] is None
    assert body["id"].startswith("memo_")
    assert ISO_Z.match(body["createdAt"])


async def test_create_memo_without_body_is_invalid_text(client, make_user, login):
    await login(await make_user())
    res = await client.post("/api/memos", content=b"")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_TEXT"


async def test_create_memo_validation_order(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    other = await make_category(await make_user())
    cases = [
        ({"text": "", "categoryId": category.id, "logDate": "2026-12-21"}, "INVALID_TEXT"),
        ({"text": "a", "categoryId": category.id, "logDate": "21-12-2026"}, "INVALID_DATE"),
        ({"text": "a", "categoryId": category.id, "logDate": "2026-13-45"}, "INVALID_DATE"),
        ({"text": "a", "categoryId": other.id, "logDate": "2026-12-21"}, "INVALID_CATEGORY"),
        ({"text": "a", "logDate": "2026-12-21"}, "INVALID_CATEGORY"),
    ]
    for body, code in cases:
        res = await client.post("/api/memos", json=body)
        assert (res.status_code, res.json()["error"]["code"]) == (400, code)


async def test_list_memos_by_date_and_category(client, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    a = await make_category(user, "A")
    b = await make_category(user, "B")
    m1 = await make_memo(a, "1")
    m2 = await make_memo(b, "2")
    await make_memo(a, "다른 날", log_date="2026-12-20")

    res = await client.get(f"/api/memos?date=2026-12-21&category={a.id}")
    body = res.json()
    assert body["date"] == "2026-12-21"
    assert [m["id"] for m in body["memos"]] == [m1.id]
    assert ISO_Z.match(body["memos"][0]["createdAt"])

    all_categories = (await client.get("/api/memos?date=2026-12-21")).json()
    assert [m["id"] for m in all_categories["memos"]] == [m1.id, m2.id]


async def test_list_memos_invalid_date(client, make_user, login):
    await login(await make_user())
    res = await client.get("/api/memos?date=2026/12/21")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_DATE"


async def test_patch_memo_text_and_pinned(client, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    memo = await make_memo(await make_category(user))
    res = await client.patch(f"/api/memos/{memo.id}", json={"text": " 수정 ", "pinned": True})
    assert res.status_code == 200
    body = res.json()
    assert set(body) == {"id", "text", "audioUrl", "pinned", "createdAt"}
    assert (body["text"], body["pinned"]) == ("수정", True)


async def test_patch_memo_errors(client, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    memo = await make_memo(await make_category(user))
    cases = [
        ({"text": "  "}, 400, "INVALID_TEXT"),
        ({"pinned": "yes"}, 400, "INVALID_PINNED"),
        ({}, 400, "INVALID_TEXT"),
    ]
    for body, status, code in cases:
        res = await client.patch(f"/api/memos/{memo.id}", json=body)
        assert (res.status_code, res.json()["error"]["code"]) == (status, code)


async def test_other_users_memo_is_404(client, make_user, login, make_category, make_memo):
    memo = await make_memo(await make_category(await make_user()))
    await login(await make_user())
    assert (await client.patch(f"/api/memos/{memo.id}", json={"text": "x"})).status_code == 404
    assert (await client.delete(f"/api/memos/{memo.id}")).status_code == 404


async def test_delete_memo(client, db, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    memo = await make_memo(await make_category(user))
    assert (await client.delete(f"/api/memos/{memo.id}")).status_code == 204
    assert await db.get(Memo, memo.id, populate_existing=True) is None


async def test_pinned_memos_before_date(client, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    a = await make_category(user, "A")
    b = await make_category(user, "B")
    old = await make_memo(a, "오래된 고정", log_date="2026-12-10", pinned=True)
    newer = await make_memo(a, "어제 고정", log_date="2026-12-20", pinned=True)
    await make_memo(a, "오늘 고정", log_date="2026-12-21", pinned=True)
    await make_memo(a, "고정 안 함", log_date="2026-12-19")
    await make_memo(b, "다른 카테고리", log_date="2026-12-19", pinned=True)

    res = await client.get(f"/api/memos/pinned?category={a.id}&before=2026-12-21")
    assert res.status_code == 200
    assert [m["id"] for m in res.json()["memos"]] == [old.id, newer.id]


async def test_suspended_user_blocked_on_memos(client, make_user, login, make_category, make_memo):
    user = await make_user(status="suspended")
    await login(user)
    memo = await make_memo(await make_category(user))
    for res in [
        await client.get("/api/memos?date=2026-12-21"),
        await client.post("/api/memos", json={"text": "x"}),
        await client.get("/api/memos/pinned?category=x&before=2026-12-21"),
        await client.patch(f"/api/memos/{memo.id}", json={"text": "x"}),
        await client.delete(f"/api/memos/{memo.id}"),
    ]:
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "NOT_ACTIVE"
