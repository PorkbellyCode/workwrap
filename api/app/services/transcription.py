"""음성 전사. 이후 전사 품질 개선(오디오 전처리, 용어 힌트, 후보정)은 이 파일 안에 붙인다."""

from collections.abc import AsyncIterator

from fastapi import UploadFile

from app.services import openai_client

TRANSCRIBE_MODEL = "gpt-4o-mini-transcribe"

# OpenAI 전사 API의 파일 크기 상한. 초과분은 호출 전에 걸러 낭비를 막는다.
MAX_AUDIO_BYTES = 25 * 1024 * 1024


async def stream_transcription(file: UploadFile) -> AsyncIterator[tuple[str, str]]:
    """("delta", 조각) … ("done", 전체 문장)을 차례로 내보낸다."""
    content = await file.read()
    # OpenAI는 확장자로 포맷을 판별하므로 업로드 파일명(memo.webm / memo.m4a)을 그대로 넘긴다.
    transcription = await openai_client.get_openai().audio.transcriptions.create(
        file=(file.filename or "memo.webm", content, file.content_type or "application/octet-stream"),
        model=TRANSCRIBE_MODEL,
        language="ko",
        stream=True,
    )
    async for event in transcription:
        if event.type == "transcript.text.delta":
            yield "delta", event.delta
        elif event.type == "transcript.text.done":
            yield "done", event.text
