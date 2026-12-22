"""음성 전사. 이후 전사 품질 개선(오디오 전처리, 용어 힌트, 후보정)은 이 파일 안에 붙인다."""

import re
from collections.abc import AsyncIterator

from fastapi import UploadFile

from app.services import openai_client

TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"

# OpenAI 전사 API의 파일 크기 상한. 초과분은 호출 전에 걸러 낭비를 막는다.
MAX_AUDIO_BYTES = 25 * 1024 * 1024


# 영문·숫자 식별자(Next.js, workwrap-api, ww_session, sin1)와 '~님' 호칭.
# 전사 모델이 가장 자주 틀리는 말이고, 분야와 상관없이 같은 규칙으로 뽑힌다.
TERM_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[._\-/][A-Za-z0-9]+)*|[가-힣]{1,4}님")


def extract_terms(context: str | None) -> str | None:
    """카테고리 배경정보에서 전사 힌트로 줄 용어만 뽑는다.

    배경정보 전체를 넘기면 숫자를 다른 값으로 바꿔 적는 일이 생겨(평가: 3회 중 2회)
    받아 적기 어려운 말만 넘긴다 — api/eval 결과 참고.
    """
    terms = dict.fromkeys(t for t in TERM_PATTERN.findall(context or "") if len(t) > 1)
    return ", ".join(terms) or None


async def stream_transcription(file: UploadFile, prompt: str | None = None) -> AsyncIterator[tuple[str, str]]:
    """("delta", 조각) … ("done", 전체 문장)을 차례로 내보낸다."""
    content = await file.read()
    extra = {"prompt": prompt} if prompt else {}
    # OpenAI는 확장자로 포맷을 판별하므로 업로드 파일명(memo.webm / memo.m4a)을 그대로 넘긴다.
    transcription = await openai_client.get_openai().audio.transcriptions.create(
        file=(file.filename or "memo.webm", content, file.content_type or "application/octet-stream"),
        model=TRANSCRIBE_MODEL,
        language="ko",
        stream=True,
        **extra,
    )
    async for event in transcription:
        if event.type == "transcript.text.delta":
            yield "delta", event.delta
        elif event.type == "transcript.text.done":
            yield "done", event.text
