"""운영 DB 스키마(Drizzle 0000~0013 적용 상태)를 그대로 옮긴 SQLAlchemy 모델.

테이블·컬럼·제약 이름은 운영과 같아야 한다 — Alembic 기준 리비전이 "변경 없음"이려면
autogenerate 비교에서 차이가 0이어야 하기 때문이다(tests/test_models.py).
시각 컬럼은 전부 timestamp without time zone이고 값은 naive UTC로 다룬다.
"""

import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    func,
    text as sa_text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.util import create_id


class UserStatus(enum.StrEnum):
    pending = "pending"
    active = "active"
    suspended = "suspended"


user_status_enum = Enum(
    UserStatus,
    name="user_status",
    values_callable=lambda e: [member.value for member in e],
)


def _now_default():
    return mapped_column(DateTime(timezone=False), nullable=False, server_default=sa_text("now()"))


class User(Base):
    __tablename__ = "user"
    __table_args__ = (UniqueConstraint("email", name="user_email_unique"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: create_id("usr"))
    name: Mapped[str | None] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text, nullable=False)
    email_verified: Mapped[datetime | None] = mapped_column(
        "emailVerified", DateTime(timezone=False)
    )
    image: Mapped[str | None] = mapped_column(Text)
    status: Mapped[UserStatus] = mapped_column(
        user_status_enum, nullable=False, server_default=sa_text("'pending'::user_status")
    )
    # 요약 프롬프트에 붙는 사용자 전역 배경. 길이 상한은 서버에서 검증한다.
    context: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    created_at: Mapped[datetime] = _now_default()


class Account(Base):
    __tablename__ = "account"
    __table_args__ = (
        PrimaryKeyConstraint(
            "provider", "providerAccountId", name="account_provider_providerAccountId_pk"
        ),
    )

    user_id: Mapped[str] = mapped_column(
        "userId",
        Text,
        ForeignKey("user.id", ondelete="CASCADE", name="account_userId_user_id_fk"),
        nullable=False,
    )
    type: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    provider_account_id: Mapped[str] = mapped_column("providerAccountId", Text, nullable=False)
    refresh_token: Mapped[str | None] = mapped_column(Text)
    access_token: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[int | None] = mapped_column(Integer)
    token_type: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[str | None] = mapped_column(Text)
    id_token: Mapped[str | None] = mapped_column(Text)
    session_state: Mapped[str | None] = mapped_column(Text)


class Session(Base):
    __tablename__ = "session"

    # 원문 토큰이 아니라 SHA-256 hex를 저장한다(app/auth/sessions.py).
    session_token: Mapped[str] = mapped_column("sessionToken", Text, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        "userId",
        Text,
        ForeignKey("user.id", ondelete="CASCADE", name="session_userId_user_id_fk"),
        nullable=False,
    )
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)


class VerificationToken(Base):
    """Auth.js가 남긴 미사용 테이블. 스키마 일치를 위해서만 둔다."""

    __tablename__ = "verificationToken"
    __table_args__ = (
        PrimaryKeyConstraint("identifier", "token", name="verificationToken_identifier_token_pk"),
    )

    identifier: Mapped[str] = mapped_column(Text, nullable=False)
    token: Mapped[str] = mapped_column(Text, nullable=False)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=False), nullable=False)


class Category(Base):
    __tablename__ = "category"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: create_id("cat"))
    user_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("user.id", ondelete="CASCADE", name="category_user_id_user_id_fk"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    context: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_default()


class Memo(Base):
    __tablename__ = "memo"
    __table_args__ = (Index("memo_user_id_log_date_idx", "user_id", "log_date"),)

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: create_id("memo"))
    user_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("user.id", ondelete="CASCADE", name="memo_user_id_user_id_fk"),
        nullable=False,
    )
    category_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("category.id", ondelete="CASCADE", name="memo_category_id_category_id_fk"),
        nullable=False,
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # 사용자가 "이 메모가 속한 날"로 지정한 날짜. created_at과 역할이 다르다.
    log_date: Mapped[date] = mapped_column(Date, nullable=False)
    audio_url: Mapped[str | None] = mapped_column(Text)
    # 녹음으로 만든 메모의 원래 전사문. 사용자가 고쳐 저장한 text와 비교해 용어를 배운다.
    transcript: Mapped[str | None] = mapped_column(Text)
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("false"))
    created_at: Mapped[datetime] = _now_default()


class CategoryTerm(Base):
    """사용자가 전사문을 고치며 알려준 용어. 다음 전사부터 keywords로 쓰고,
    들린 말(heard)이 있으면 전사 결과에서 그 말을 용어로 바꾼다."""

    __tablename__ = "category_term"
    __table_args__ = (
        Index(
            "category_term_category_id_term_heard_unique",
            "category_id",
            func.lower(sa_text("term")),
            func.coalesce(sa_text("heard"), sa_text("''")),
            unique=True,
        ),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: create_id("term"))
    category_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("category.id", ondelete="CASCADE", name="category_term_category_id_category_id_fk"),
        nullable=False,
    )
    term: Mapped[str] = mapped_column(Text, nullable=False)
    heard: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now_default()


class Summary(Base):
    __tablename__ = "summary"

    id: Mapped[str] = mapped_column(Text, primary_key=True, default=lambda: create_id("sum"))
    user_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("user.id", ondelete="CASCADE", name="summary_user_id_user_id_fk"),
        nullable=False,
    )
    category_id: Mapped[str] = mapped_column(
        Text,
        ForeignKey("category.id", ondelete="CASCADE", name="summary_category_id_category_id_fk"),
        nullable=False,
    )
    date_from: Mapped[date] = mapped_column(Date, nullable=False)
    date_to: Mapped[date] = mapped_column(Date, nullable=False)
    format: Mapped[str] = mapped_column(Text, nullable=False, server_default=sa_text("'default'::text"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("1"))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # 요약 근거가 된 memo.id 스냅샷
    memo_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = _now_default()
    # 소프트 삭제. quota가 "오늘 만들어진 행 수"로 성립하려면 행이 남아야 한다.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
