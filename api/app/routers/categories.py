from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import active_user
from app.constants import DEFAULT_CATEGORY_NAME, MAX_CATEGORIES, MAX_CONTEXT_LENGTH
from app.db import get_db
from app.errors import ApiError
from app.models import Category, CategoryTerm, Memo, User
from app.request_body import field, read_json
from app.util import iso_utc

router = APIRouter(prefix="/api/categories")


async def list_categories(db: AsyncSession, user_id: str) -> list[dict]:
    # 관리 팝업의 삭제 확인("메모 N건도 함께 삭제됩니다") 때문에 메모 건수를 함께 싣는다.
    # context는 화면 초기 데이터용으로 추가한 필드다.
    rows = await db.execute(
        select(Category.id, Category.name, Category.context, func.count(Memo.id))
        .outerjoin(Memo, Memo.category_id == Category.id)
        .where(Category.user_id == user_id)
        .group_by(Category.id, Category.name, Category.context, Category.created_at)
        .order_by(Category.created_at)
    )
    return [
        {"id": id_, "name": name, "memoCount": count, "context": context}
        for id_, name, context, count in rows.all()
    ]


async def ensure_default_category(db: AsyncSession, user_id: str) -> None:
    """카테고리가 하나도 없으면 'Work'를 만든다. memo.category_id가 NOT NULL이라
    카테고리가 0개면 메모를 쓸 수 없기 때문이다(승인·재승인 시점에 호출)."""
    existing = await db.scalar(select(Category.id).where(Category.user_id == user_id).limit(1))
    if existing is None:
        db.add(Category(user_id=user_id, name=DEFAULT_CATEGORY_NAME))
        await db.commit()


async def _owned_categories(db: AsyncSession, user_id: str) -> list[Category]:
    return list((await db.execute(select(Category).where(Category.user_id == user_id))).scalars())


@router.get("")
async def get_categories(user: User = Depends(active_user), db: AsyncSession = Depends(get_db)):
    return {"categories": await list_categories(db, user.id)}


@router.post("", status_code=201)
async def create_category(
    request: Request, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    body = await read_json(request)
    raw = field(body, "name")
    name = raw.strip() if isinstance(raw, str) else ""
    if not name:
        raise ApiError("INVALID_NAME", "카테고리 이름이 비어있습니다.", 400)

    if len(await _owned_categories(db, user.id)) >= MAX_CATEGORIES:
        raise ApiError(
            "CATEGORY_LIMIT", f"카테고리는 최대 {MAX_CATEGORIES}개까지 만들 수 있습니다.", 409
        )

    category = Category(user_id=user.id, name=name)
    db.add(category)
    await db.commit()
    return {"id": category.id, "name": category.name, "memoCount": 0}


@router.patch("/{category_id}")
async def update_category(
    category_id: str,
    request: Request,
    user: User = Depends(active_user),
    db: AsyncSession = Depends(get_db),
):
    body = await read_json(request)
    patch: dict = {}

    if isinstance(body, dict) and "name" in body:
        raw = body["name"]
        name = raw.strip() if isinstance(raw, str) else ""
        if not name:
            raise ApiError("INVALID_NAME", "카테고리 이름이 비어있습니다.", 400)
        patch["name"] = name

    if isinstance(body, dict) and "context" in body:
        raw = body["context"]
        context = raw.strip() if isinstance(raw, str) else ""
        if len(context) > MAX_CONTEXT_LENGTH:
            raise ApiError(
                "CONTEXT_TOO_LONG", f"컨텍스트는 {MAX_CONTEXT_LENGTH}자까지 쓸 수 있습니다.", 400
            )
        patch["context"] = context or None

    if not patch:
        raise ApiError("NOTHING_TO_UPDATE", "변경할 내용이 없습니다.", 400)

    category = await db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user.id)
    )
    if category is None:
        raise ApiError("NOT_FOUND", "카테고리를 찾을 수 없습니다.", 404)
    for key, value in patch.items():
        setattr(category, key, value)
    await db.commit()
    return {"id": category.id, "name": category.name, "context": category.context}


@router.delete("/{category_id}", status_code=204)
async def delete_category(
    category_id: str, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    owned = await _owned_categories(db, user.id)
    target = next((c for c in owned if c.id == category_id), None)
    if target is None:
        raise ApiError("NOT_FOUND", "카테고리를 찾을 수 없습니다.", 404)
    # 하한 1개 — 카테고리가 0개인 화면을 만들지 않는다.
    if len(owned) <= 1:
        raise ApiError("LAST_CATEGORY", "마지막 카테고리는 삭제할 수 없습니다.", 409)
    await db.delete(target)
    await db.commit()
    return Response(status_code=204)


async def _owned_category(db: AsyncSession, user_id: str, category_id: str) -> Category:
    category = await db.scalar(
        select(Category).where(Category.id == category_id, Category.user_id == user_id)
    )
    if category is None:
        raise ApiError("NOT_FOUND", "카테고리를 찾을 수 없습니다.", 404)
    return category


@router.get("/{category_id}/terms")
async def list_terms(
    category_id: str, user: User = Depends(active_user), db: AsyncSession = Depends(get_db)
):
    """전사 수정에서 배운 용어. 최근 것부터."""
    await _owned_category(db, user.id, category_id)
    terms = await db.scalars(
        select(CategoryTerm)
        .where(CategoryTerm.category_id == category_id)
        .order_by(CategoryTerm.created_at.desc())
    )
    return {
        "terms": [
            {"id": t.id, "term": t.term, "heard": t.heard, "createdAt": iso_utc(t.created_at)}
            for t in terms
        ]
    }


@router.delete("/{category_id}/terms/{term_id}", status_code=204)
async def delete_term(
    category_id: str,
    term_id: str,
    user: User = Depends(active_user),
    db: AsyncSession = Depends(get_db),
):
    await _owned_category(db, user.id, category_id)
    term = await db.scalar(
        select(CategoryTerm).where(CategoryTerm.id == term_id, CategoryTerm.category_id == category_id)
    )
    if term is None:
        raise ApiError("NOT_FOUND", "용어를 찾을 수 없습니다.", 404)
    await db.delete(term)
    await db.commit()
    return Response(status_code=204)
