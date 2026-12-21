import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import StreamingResponse
from starlette.datastructures import UploadFile

from app.auth.deps import active_user
from app.db import get_db
from app.errors import ApiError
from app.models import User
from app.services.transcription import MAX_AUDIO_BYTES, stream_transcription
from app.sse import SSE_HEADERS, sse_event

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/transcribe")


@router.post("")
async def transcribe(
    request: Request,
    _: User = Depends(active_user),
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

    # 전사 스트리밍 동안 인증에 쓴 DB 연결을 붙잡지 않는다.
    await db.close()

    async def stream():
        try:
            async for kind, text in stream_transcription(audio):
                yield sse_event({"type": kind, "text": text})
        except Exception:
            logger.exception("transcribe stream failed")
            yield sse_event(
                {"type": "error", "code": "TRANSCRIBE_FAILED", "message": "전사에 실패했습니다."}
            )

    return StreamingResponse(stream(), headers=SSE_HEADERS)
