"""전사 수정에서 배운 용어: 메모 저장 시 학습, 전사 힌트 반영, 조회·삭제."""

from sqlalchemy import select

from app.models import CategoryTerm, Memo


async def _save(client, category, text, transcript=None):
    body = {"text": text, "logDate": "2026-12-22", "categoryId": category.id}
    if transcript is not None:
        body["transcript"] = transcript
    return await client.post("/api/memos", json=body)


async def test_saving_corrected_transcript_learns_terms_and_keeps_transcript(
    client, db, make_user, login, make_category
):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    res = await _save(client, category, "Redis는 일단 보류", transcript="레디스는 일단 보류")
    assert res.status_code == 201

    rows = (await db.execute(select(CategoryTerm.heard, CategoryTerm.term).where(CategoryTerm.category_id == category.id))).all()
    assert [tuple(r) for r in rows] == [("레디스", "Redis")]
    memo = await db.scalar(select(Memo))
    assert memo.transcript == "레디스는 일단 보류"


async def test_same_pair_is_learned_once_ignoring_case(client, db, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    await _save(client, category, "Redis 보류", transcript="레디스 보류")
    await _save(client, category, "redis 다시", transcript="레디스 다시")
    await _save(client, category, "Redis 또", transcript="래디스 또")
    rows = (await db.execute(select(CategoryTerm.heard, CategoryTerm.term).order_by(CategoryTerm.created_at))).all()
    # 같은 들린 말·용어 쌍은 한 번만, 다르게 들린 말은 따로 남는다.
    assert [tuple(r) for r in rows] == [("레디스", "Redis"), ("래디스", "Redis")]


async def test_memo_without_transcript_learns_nothing(client, db, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    await _save(client, category, "Redis 직접 입력")
    assert list((await db.execute(select(CategoryTerm))).scalars()) == []
    assert (await db.scalar(select(Memo))).transcript is None


async def test_transcribe_uses_learned_terms_as_keywords_and_corrects_heard_text(
    client, make_user, login, make_category, fake_openai
):
    from tests.conftest import parse_sse

    user = await make_user()
    await login(user)
    category = await make_category(user, context="백엔드 FastAPI")
    await _save(client, category, "Redis 보류", transcript="레디스 보류")
    fake = fake_openai(deltas=["레디스는 ", "일단 보류"])
    res = await client.post(
        "/api/transcribe", files={"audio": ("memo.webm", b"x", "audio/webm")}, data={"categoryId": category.id}
    )
    assert fake.calls[0]["extra_body"]["keywords"] == ["FastAPI", "Redis"]
    events = parse_sse(res.text)
    # 조각은 들린 그대로 흘려보내고, 마지막 문장만 고친다(들린 말이 조각 경계에 걸칠 수 있어서).
    assert events[0] == {"type": "delta", "text": "레디스는 "}
    assert events[-1] == {"type": "done", "text": "Redis는 일단 보류"}


async def test_list_and_delete_learned_terms(client, make_user, login, make_category):
    user = await make_user()
    await login(user)
    category = await make_category(user)
    await _save(client, category, "Redis 보류", transcript="레디스 보류")

    res = await client.get(f"/api/categories/{category.id}/terms")
    assert res.status_code == 200
    [term] = res.json()["terms"]
    assert (term["heard"], term["term"]) == ("레디스", "Redis")

    assert (await client.delete(f"/api/categories/{category.id}/terms/{term['id']}")).status_code == 204
    assert (await client.get(f"/api/categories/{category.id}/terms")).json()["terms"] == []


async def test_other_users_terms_are_not_found(client, make_user, login, make_category):
    owner = await make_user()
    await login(owner)
    category = await make_category(owner)
    await _save(client, category, "Redis 보류", transcript="레디스 보류")
    [term] = (await client.get(f"/api/categories/{category.id}/terms")).json()["terms"]

    await login(await make_user(email="other@example.com"))
    assert (await client.get(f"/api/categories/{category.id}/terms")).status_code == 404
    assert (await client.delete(f"/api/categories/{category.id}/terms/{term['id']}")).status_code == 404
