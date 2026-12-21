from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _async_url(url: str) -> str:
    # Neon/Vercel이 주는 postgres:// · postgresql:// 문자열을 psycopg 드라이버 URL로 맞춘다.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


# 서버리스에서는 인스턴스마다 연결을 쥐고 있으면 Neon 연결 수가 금방 찬다 → NullPool.
# Neon 풀러(PgBouncer 트랜잭션 모드)는 prepared statement를 공유하지 못한다 → prepare_threshold=None.
engine = create_async_engine(
    _async_url(get_settings().database_url),
    poolclass=NullPool,
    connect_args={"prepare_threshold": None},
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
