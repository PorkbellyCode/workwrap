"""모델이 운영과 같은 스키마(Drizzle 0000~0013을 적용한 테스트 DB)와 정확히 일치하는지 확인한다.

차이가 하나라도 있으면 Alembic 기준 리비전을 "현재 상태 그대로"로 둘 수 없다.
"""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app.db import engine
from app.models import Base


def _diff(sync_conn):
    ctx = MigrationContext.configure(
        sync_conn, opts={"compare_type": True, "compare_server_default": True}
    )
    return compare_metadata(ctx, Base.metadata)


async def test_models_match_database_schema():
    async with engine.connect() as conn:
        diff = await conn.run_sync(_diff)
    assert diff == []
