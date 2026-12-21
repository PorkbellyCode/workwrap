from datetime import date

from sqlalchemy import select

from app.config import get_settings
from app.models import Summary
from app.util import utc_now
from tests.conftest import idle_in_transaction_count, parse_sse


async def _setup(make_user, login, make_category, make_memo, status="active"):
    user = await make_user(status=status, context="물류팀")
    await login(user)
    category = await make_category(user, "SRM", context="발주 업무")
    m1 = await make_memo(category, "발주 확인", log_date="2026-12-21")
    m2 = await make_memo(category, "입고 처리", log_date="2026-12-21")
    return user, category, [m1, m2]


def _body(category, **extra):
    return {"categoryId": category.id, "dateRange": {"from": "2026-12-21", "to": "2026-12-21"}, **extra}


def _summary(user, category, version, deleted=False, created_at=None):
    return Summary(
        user_id=user.id,
        category_id=category.id,
        date_from=date(2026, 12, 21),
        date_to=date(2026, 12, 21),
        format="default",
        version=version,
        content=f"v{version}",
        memo_ids=[],
        deleted_at=utc_now() if deleted else None,
        **({"created_at": created_at} if created_at else {}),
    )


async def test_create_summary_streams_and_saves(client, db, make_user, login, make_category, make_memo, fake_openai):
    user, category, memos = await _setup(make_user, login, make_category, make_memo)
    fake = fake_openai(deltas=["## 오늘 한 일\n", "- 발주"])
    res = await client.post("/api/summaries", json=_body(category))
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")

    events = parse_sse(res.text)
    assert [e["type"] for e in events] == ["delta", "delta", "done"]
    done = events[-1]
    assert done["version"] == 1
    assert done["memoIds"] == [m.id for m in memos]
    assert done["createdAt"].endswith("Z")

    saved = (await db.execute(select(Summary))).scalars().all()
    assert [(s.id, s.content) for s in saved] == [(done["id"], "## 오늘 한 일\n- 발주")]

    call = fake.calls[0]
    assert call["model"] == "gpt-5.6-luna"
    assert call["reasoning_effort"] == "none"
    assert call["stream"] is True
    assert "사용자 컨텍스트: 물류팀" in call["messages"][0]["content"]
    assert "업무 컨텍스트 — SRM: 발주 업무" in call["messages"][0]["content"]
    assert call["messages"][1]["content"] == "요약할 메모:\n1. 발주 확인\n2. 입고 처리"


async def test_version_counts_soft_deleted_rows(client, db, make_user, login, make_category, make_memo, fake_openai):
    user, category, _ = await _setup(make_user, login, make_category, make_memo)
    db.add_all([_summary(user, category, 1, deleted=True), _summary(user, category, 2, deleted=True)])
    await db.commit()
    fake_openai()
    events = parse_sse((await client.post("/api/summaries", json=_body(category))).text)
    assert events[-1]["version"] == 3


async def test_stream_failure_sends_error_and_saves_nothing(client, db, make_user, login, make_category, make_memo, fake_openai):
    _, category, _ = await _setup(make_user, login, make_category, make_memo)
    fake_openai(deltas=["a", "b", "c"], fail_after=1)
    events = parse_sse((await client.post("/api/summaries", json=_body(category))).text)
    assert events[-1] == {"type": "error", "code": "SUMMARY_FAILED", "message": "요약 생성에 실패했습니다."}
    assert (await db.execute(select(Summary))).scalars().all() == []


async def test_suspended_user_blocked_before_openai(client, make_user, login, make_category, make_memo, fake_openai):
    _, category, _ = await _setup(make_user, login, make_category, make_memo, status="suspended")
    fake = fake_openai()
    res = await client.post("/api/summaries", json=_body(category))
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "NOT_ACTIVE"
    assert fake.calls == []


async def test_validation_errors_in_order(client, make_user, login, make_category, make_memo, fake_openai):
    _, category, _ = await _setup(make_user, login, make_category, make_memo)
    fake = fake_openai()
    cases = [
        (_body(category, memoIds="x"), 400, "INVALID_MEMO_IDS"),
        (_body(category, memoIds=[1]), 400, "INVALID_MEMO_IDS"),
        (_body(category, memoIds=[]), 422, "EMPTY_MEMO_SELECTION"),
        ({"categoryId": category.id, "dateRange": {"from": "2026-12-22", "to": "2026-12-21"}}, 400, "INVALID_DATE_RANGE"),
        ({"categoryId": category.id, "dateRange": {"from": "12/21"}}, 400, "INVALID_DATE_RANGE"),
        ({"categoryId": "cat_nope", "dateRange": {"from": "2026-12-21"}}, 400, "INVALID_CATEGORY"),
        ({"categoryId": category.id, "dateRange": {"from": "2026-12-01"}}, 422, "NO_MEMOS_IN_RANGE"),
    ]
    for body, status, code in cases:
        res = await client.post("/api/summaries", json=body)
        assert (res.status_code, res.json()["error"]["code"]) == (status, code), body
    assert fake.calls == []


async def test_daily_quota(client, db, make_user, login, make_category, make_memo, fake_openai, monkeypatch):
    user, category, _ = await _setup(make_user, login, make_category, make_memo)
    fake = fake_openai()
    monkeypatch.setattr(get_settings(), "summary_daily_limit", 1)
    db.add(_summary(user, category, 1, deleted=True, created_at=utc_now()))
    await db.commit()
    res = await client.post("/api/summaries", json=_body(category))
    assert res.status_code == 429
    assert res.json()["error"] == {"code": "QUOTA_EXCEEDED", "message": "하루 요약 생성은 1회까지 가능합니다."}
    assert fake.calls == []


async def test_no_quota_when_unset(client, db, make_user, login, make_category, make_memo, fake_openai):
    user, category, _ = await _setup(make_user, login, make_category, make_memo)
    fake_openai()
    for v in range(1, 4):
        db.add(_summary(user, category, v, created_at=utc_now()))
    await db.commit()
    assert (await client.post("/api/summaries", json=_body(category))).status_code == 200


async def test_selected_memo_ids_ignore_foreign_memos(client, make_user, login, make_category, make_memo, fake_openai):
    _, category, memos = await _setup(make_user, login, make_category, make_memo)
    foreign = await make_memo(await make_category(await make_user()), "남의 메모", log_date="2026-12-21")
    fake = fake_openai()
    events = parse_sse((await client.post("/api/summaries", json=_body(category, memoIds=[memos[1].id, foreign.id]))).text)
    assert events[-1]["memoIds"] == [memos[1].id]
    assert fake.calls[0]["messages"][1]["content"] == "요약할 메모:\n1. 입고 처리"


async def test_list_and_delete_summaries(client, db, make_user, login, make_category, make_memo):
    user, category, _ = await _setup(make_user, login, make_category, make_memo)
    s1, s2 = _summary(user, category, 1), _summary(user, category, 2)
    db.add_all([s1, s2])
    await db.commit()

    res = await client.get(f"/api/summaries?date=2026-12-21&category={category.id}")
    body = res.json()
    assert (body["date"], body["format"]) == ("2026-12-21", "default")
    assert [s["version"] for s in body["summaries"]] == [1, 2]
    assert set(body["summaries"][0]) == {"id", "version", "content", "memoIds", "createdAt"}

    assert (await client.delete(f"/api/summaries/{s1.id}")).status_code == 204
    res = await client.get(f"/api/summaries?date=2026-12-21&category={category.id}")
    assert [s["version"] for s in res.json()["summaries"]] == [2]
    assert (await client.delete(f"/api/summaries/{s1.id}")).status_code == 404


async def test_list_summaries_requires_category(client, make_user, login):
    await login(await make_user())
    res = await client.get("/api/summaries?date=2026-12-21")
    assert (res.status_code, res.json()["error"]["code"]) == (400, "INVALID_CATEGORY")


async def test_other_users_summary_delete_is_404(client, db, make_user, login, make_category):
    owner = await make_user()
    category = await make_category(owner)
    s = _summary(owner, category, 1)
    db.add(s)
    await db.commit()
    await login(await make_user())
    assert (await client.delete(f"/api/summaries/{s.id}")).status_code == 404


async def test_request_db_session_released_before_streaming(client, make_user, login, make_category, make_memo, fake_openai):
    _, category, _ = await _setup(make_user, login, make_category, make_memo)
    seen = []

    async def _check():
        seen.append(await idle_in_transaction_count())

    fake_openai(on_stream=_check)
    await client.post("/api/summaries", json=_body(category))
    assert seen == [0]
