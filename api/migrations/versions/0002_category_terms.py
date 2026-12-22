"""전사 수정에서 배운 용어: memo.transcript, category_term

메모에 원래 전사문을 남기고, 사용자가 고친 용어를 카테고리별로 모은다.
heard는 전사가 그 용어를 어떻게 적었는지(레디스 → Redis). 다음 전사 결과에서 바꿔치기에 쓴다.
기존 행은 건드리지 않는다(새 칸은 비어 있음).

Revision ID: 0002_category_terms
Revises: 0001_baseline
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_category_terms"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("memo", sa.Column("transcript", sa.Text(), nullable=True))
    op.create_table(
        "category_term",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column(
            "category_id",
            sa.Text(),
            sa.ForeignKey("category.id", ondelete="CASCADE", name="category_term_category_id_category_id_fk"),
            nullable=False,
        ),
        sa.Column("term", sa.Text(), nullable=False),
        sa.Column("heard", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=False), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index(
        "category_term_category_id_term_heard_unique",
        "category_term",
        ["category_id", sa.text("lower(term)"), sa.text("coalesce(heard, '')")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("category_term_category_id_term_heard_unique", table_name="category_term")
    op.drop_table("category_term")
    op.drop_column("memo", "transcript")
