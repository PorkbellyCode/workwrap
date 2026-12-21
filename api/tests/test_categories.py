from sqlalchemy import select

from app.models import Category


async def test_list_categories_with_memo_count_and_context(client, make_user, login, make_category, make_memo):
    user = await make_user()
    await login(user)
    first = await make_category(user, "A", context="배경")
    await make_category(user, "B")
    await make_memo(first)
    await make_memo(first)
    res = await client.get("/api/categories")
    assert res.status_code == 200
    assert res.json() == {
        "categories": [
            {"id": first.id, "name": "A", "memoCount": 2, "context": "배경"},
            {"id": res.json()["categories"][1]["id"], "name": "B", "memoCount": 0, "context": None},
        ]
    }


async def test_create_category(client, make_user, login):
    await login(await make_user())
    res = await client.post("/api/categories", json={"name": "  SRM  "})
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "SRM"
    assert body["memoCount"] == 0
    assert body["id"].startswith("cat_")


async def test_create_category_empty_name(client, make_user, login):
    await login(await make_user())
    res = await client.post("/api/categories", content=b"")
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "INVALID_NAME"


async def test_create_category_limit(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    for name in "ABC":
        await make_category(user, name)
    res = await client.post("/api/categories", json={"name": "D"})
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "CATEGORY_LIMIT"


async def test_patch_category(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    res = await client.patch(f"/api/categories/{category.id}", json={"name": "새이름", "context": "  "})
    assert res.status_code == 200
    assert res.json() == {"id": category.id, "name": "새이름", "context": None}


async def test_patch_category_errors(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    cases = [
        ({"name": " "}, 400, "INVALID_NAME"),
        ({"context": "x" * 1001}, 400, "CONTEXT_TOO_LONG"),
        ({}, 400, "NOTHING_TO_UPDATE"),
    ]
    for body, status, code in cases:
        res = await client.patch(f"/api/categories/{category.id}", json=body)
        assert (res.status_code, res.json()["error"]["code"]) == (status, code)


async def test_other_users_category_is_404(client, make_user, login, make_category):
    owner = await make_user()
    other_category = await make_category(owner)
    await make_category(owner, "B")
    await login(await make_user())
    assert (await client.patch(f"/api/categories/{other_category.id}", json={"name": "x"})).status_code == 404
    assert (await client.delete(f"/api/categories/{other_category.id}")).status_code == 404


async def test_delete_category(client, db, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user, "A")
    await make_category(user, "B")
    assert (await client.delete(f"/api/categories/{category.id}")).status_code == 204
    assert await db.get(Category, category.id, populate_existing=True) is None


async def test_cannot_delete_last_category(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    res = await client.delete(f"/api/categories/{category.id}")
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "LAST_CATEGORY"


async def test_suspended_user_blocked_on_categories(client, make_user, login, make_category):
    user = await make_user(status="suspended")
    await login(user)
    category = await make_category(user)
    for res in [
        await client.get("/api/categories"),
        await client.post("/api/categories", json={"name": "x"}),
        await client.patch(f"/api/categories/{category.id}", json={"name": "x"}),
        await client.delete(f"/api/categories/{category.id}"),
    ]:
        assert res.status_code == 403
        assert res.json()["error"]["code"] == "NOT_ACTIVE"
