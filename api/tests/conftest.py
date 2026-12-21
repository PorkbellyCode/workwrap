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
