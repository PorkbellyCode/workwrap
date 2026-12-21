"""baseline: Drizzle 0000~0013까지 적용된 운영 스키마

운영 DB는 이미 이 상태다. 테이블을 만들거나 바꾸지 않고, `alembic stamp head`로
이 리비전을 기록만 해서 이후 변경부터 Alembic이 관리한다.
Drizzle 시절 마이그레이션 SQL은 이력으로 보존한다.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-21
"""

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
