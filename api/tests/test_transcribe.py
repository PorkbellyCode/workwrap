from tests.conftest import idle_in_transaction_count, parse_sse


def _audio(content=b"fake-audio", name="memo.webm", mime="audio/webm"):
    return {"audio": (name, content, mime)}


async def test_transcribe_streams_deltas_then_done(client, make_user, login, fake_openai):
    await login(await make_user())
    fake = fake_openai(deltas=["발주서 ", "확인"])
    res = await client.post("/api/transcribe", files=_audio())
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/event-stream")
    assert parse_sse(res.text) == [
        {"type": "delta", "text": "발주서 "},
        {"type": "delta", "text": "확인"},
        {"type": "done", "text": "발주서 확인"},
    ]
    call = fake.calls[0]
    assert (call["model"], call["language"], call["stream"]) == ("gpt-4o-mini-transcribe", "ko", True)
    filename, content, _ = call["file"]
    assert (filename, content) == ("memo.webm", b"fake-audio")


async def test_keeps_m4a_extension(client, make_user, login, fake_openai):
    await login(await make_user())
    fake = fake_openai()
    await client.post("/api/transcribe", files=_audio(name="memo.m4a", mime="audio/mp4"))
    assert fake.calls[0]["file"][0] == "memo.m4a"


async def test_missing_audio_is_400(client, make_user, login, fake_openai):
    await login(await make_user())
    fake = fake_openai()
    res = await client.post("/api/transcribe", data={"other": "x"})
    assert (res.status_code, res.json()["error"]["code"]) == (400, "INVALID_AUDIO")
    res = await client.post("/api/transcribe")
    assert (res.status_code, res.json()["error"]["code"]) == (400, "INVALID_AUDIO")
    assert fake.calls == []


async def test_empty_audio_is_400(client, make_user, login, fake_openai):
    await login(await make_user())
    fake_openai()
    res = await client.post("/api/transcribe", files=_audio(content=b""))
    assert (res.status_code, res.json()["error"]["code"]) == (400, "INVALID_AUDIO")


async def test_too_large_audio_is_413_without_openai(client, make_user, login, fake_openai):
    await login(await make_user())
    fake = fake_openai()
    res = await client.post("/api/transcribe", files=_audio(content=b"0" * (25 * 1024 * 1024 + 1)))
    assert res.status_code == 413
    assert res.json()["error"] == {
        "code": "AUDIO_TOO_LARGE",
        "message": "녹음이 너무 깁니다. 25MB 이하로 나눠서 녹음해주세요.",
    }
    assert fake.calls == []


async def test_openai_failure_sends_error_event(client, make_user, login, fake_openai):
    await login(await make_user())
    fake_openai(deltas=["a", "b"], fail_after=1)
    events = parse_sse((await client.post("/api/transcribe", files=_audio())).text)
    assert events[-1] == {"type": "error", "code": "TRANSCRIBE_FAILED", "message": "전사에 실패했습니다."}


async def test_pending_user_blocked_before_openai(client, make_user, login, fake_openai):
    await login(await make_user(status="pending"))
    fake = fake_openai()
    res = await client.post("/api/transcribe", files=_audio())
    assert (res.status_code, res.json()["error"]["code"]) == (403, "NOT_ACTIVE")
    assert fake.calls == []


async def test_requires_login(client):
    assert (await client.post("/api/transcribe", files=_audio())).status_code == 401


async def test_request_db_session_released_before_streaming(client, make_user, login, fake_openai):
    await login(await make_user())
    seen = []

    async def _check():
        seen.append(await idle_in_transaction_count())

    fake_openai(on_stream=_check)
    await client.post("/api/transcribe", files=_audio())
    assert seen == [0]
