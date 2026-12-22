import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile

from app.auth.deps import active_user
from app.db import get_db
from app.errors import ApiError
from sqlalchemy import select

from app.models import Category, CategoryTerm, User
from app.services.transcription import (
    MAX_AUDIO_BYTES,
    MAX_LEARNED_TERMS,
    build_keywords,
    stream_transcription,
)
from app.sse import SSE_HEADERS, sse_event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/transcribe")


@router.post("")
async def transcribe(
    request: Request,
    user: User = Depends(active_user),
    # active_user가 쓴 것과 같은 요청 세션(FastAPI가 의존성을 캐시한다). 스트리밍 전에 놓기 위해 받는다.
    db: AsyncSession = Depends(get_db),
):
    try:
        form = await request.form()
    except Exception:
        form = None
    audio = form.get("audio") if form is not None else None

    if not isinstance(audio, UploadFile) or not audio.size:
        raise ApiError("INVALID_AUDIO", "오디오 파일이 없습니다.", 400)
    if audio.size > MAX_AUDIO_BYTES:
        raise ApiError(
            "AUDIO_TOO_LARGE", "녹음이 너무 깁니다. 25MB 이하로 나눠서 녹음해주세요.", 413
        )

    # 녹음한 카테고리의 배경정보와 배운 용어로 힌트를 만든다. categoryId 없이 오는 요청은 힌트 없이 전사한다.
    keywords: list[str] = []
    corrections: list[tuple[str, str]] = []
    category_id = form.get("categoryId")
    if isinstance(category_id, str) and category_id:
        category = await db.get(Category, category_id)
        if category is None or category.user_id != user.id:
            raise ApiError("INVALID_CATEGORY", "카테고리를 찾을 수 없습니다.", 400)
        learned = (
            await db.execute(
                select(CategoryTerm.heard, CategoryTerm.term)
                .where(CategoryTerm.category_id == category.id)
                .order_by(CategoryTerm.created_at.desc())
            )
        ).all()
        keywords = build_keywords(category.context, [term for _, term in learned[:MAX_LEARNED_TERMS]])
        corrections = [(heard, term) for heard, term in learned if heard]

    # 전사 스트리밍 동안 인증에 쓴 DB 연결을 붙잡지 않는다.
    await db.close()

    async def stream():
        try:
            async for kind, text in stream_transcription(audio, keywords, corrections):
                yield sse_event({"type": kind, "text": text})
        except Exception:
            logger.exception("transcribe stream failed")
            yield sse_event(
                {"type": "error", "code": "TRANSCRIBE_FAILED", "message": "전사에 실패했습니다."}
            )

    return StreamingResponse(stream(), headers=SSE_HEADERS)
