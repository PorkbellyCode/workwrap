import os

# 앱 모듈이 import되기 전에 설정을 고정한다. 테스트는 TEST_DATABASE_URL의 DB만 쓴다.
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://ww:ww@localhost:5432/workwrap_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("OPENAI_API_KEY", "test-openai-key")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-google-client-secret")
os.environ.setdefault("SESSION_SECRET", "test-session-secret")
os.environ.setdefault("PUBLIC_ORIGIN", "http://testserver")
os.environ.setdefault("CRON_SECRET", "test-cron-secret")
os.environ.setdefault("ADMIN_EMAIL", "admin@example.com")
os.environ.setdefault("AUTH_RESEND_KEY", "test-resend-key")
os.environ.setdefault("AUTH_EMAIL_FROM", "noreply@example.com")

import httpx  # noqa: E402
import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

import app.models  # noqa: E402,F401
from app.db import Base, SessionLocal  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
async def _clean_tables():
    tables = [table.name for table in reversed(Base.metadata.sorted_tables)]
    if tables:
        quoted = ", ".join(f'"{name}"' for name in tables)
        async with SessionLocal() as session:
            await session.execute(text(f"TRUNCATE {quoted} CASCADE"))
            await session.commit()
    yield


@pytest.fixture
async def db():
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


from app.models import User, UserStatus  # noqa: E402


@pytest.fixture
def make_user(db):
    counter = {"n": 0}

    async def _make(status: str = "active", email: str | None = None, **fields) -> User:
        counter["n"] += 1
        user = User(
            email=email or f"user{counter['n']}@example.com",
            status=UserStatus(status),
            **fields,
        )
        db.add(user)
        await db.commit()
        return user

    return _make


@pytest.fixture
def login(db, client):
    async def _login(user: User) -> str:
        from app.auth.sessions import SESSION_COOKIE, create_session

        token = await create_session(db, user.id)
        client.cookies.set(SESSION_COOKIE, token)
        return token

    return _login


from app.models import Category, Memo  # noqa: E402


@pytest.fixture
def make_category(db):
    async def _make(user: User, name: str = "Work", **fields) -> Category:
        category = Category(user_id=user.id, name=name, **fields)
        db.add(category)
        await db.commit()
        return category

    return _make


@pytest.fixture
def make_memo(db):
    async def _make(category: Category, text: str = "메모", log_date: str = "2026-12-21", **fields) -> Memo:
        from datetime import date

        memo = Memo(
            user_id=category.user_id,
            category_id=category.id,
            text=text,
            log_date=date.fromisoformat(log_date),
            **fields,
        )
        db.add(memo)
        await db.commit()
        return memo

    return _make


import json as _json  # noqa: E402
from types import SimpleNamespace  # noqa: E402


def parse_sse(text: str) -> list[dict]:
    events = []
    for block in text.split("\n\n"):
        if block.startswith("data: "):
            events.append(_json.loads(block[len("data: ") :]))
    return events


class FakeOpenAI:
    """chat.completions.create / audio.transcriptions.create 스트림을 흉내 낸다.

    deltas: 흘려보낼 텍스트 조각들. fail_after: 그 개수만큼 흘린 뒤 예외.
    """

    def __init__(self, deltas=("요약 ", "본문"), fail_after=None, on_stream=None):
        self.deltas = list(deltas)
        self.fail_after = fail_after
        # 스트림이 첫 조각을 내기 직전에 호출되는 훅(스트리밍 중 상태를 검사할 때 쓴다).
        self.on_stream = on_stream
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat_create))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._transcribe_create))

    async def _chat_stream(self):
        if self.on_stream:
            await self.on_stream()
        for i, delta in enumerate(self.deltas):
            if self.fail_after is not None and i >= self.fail_after:
                raise RuntimeError("openai stream broke")
            yield SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=delta))])

    async def _chat_create(self, **kwargs):
        self.calls.append(kwargs)
        return self._chat_stream()

    async def _transcribe_stream(self):
        if self.on_stream:
            await self.on_stream()
        for i, delta in enumerate(self.deltas):
            if self.fail_after is not None and i >= self.fail_after:
                raise RuntimeError("openai stream broke")
            yield SimpleNamespace(type="transcript.text.delta", delta=delta)
        yield SimpleNamespace(type="transcript.text.done", text="".join(self.deltas))

    async def _transcribe_create(self, **kwargs):
        self.calls.append(kwargs)
        return self._transcribe_stream()


@pytest.fixture
def fake_openai(monkeypatch):
    from app.services import openai_client

    def _install(**kwargs) -> FakeOpenAI:
        fake = FakeOpenAI(**kwargs)
        monkeypatch.setattr(openai_client, "get_openai", lambda: fake)
        return fake

    return _install


async def idle_in_transaction_count() -> int:
    """이 DB에서 트랜잭션을 연 채 놀고 있는 연결 수(자기 자신 제외)."""
    async with SessionLocal() as session:
        return (
            await session.execute(
                text(
                    "select count(*) from pg_stat_activity "
                    "where datname = current_database() and state = 'idle in transaction' "
                    "and pid <> pg_backend_pid()"
                )
            )
        ).scalar_one()
