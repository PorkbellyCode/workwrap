"""음성 전사. 이후 전사 품질 개선(오디오 전처리, 용어 힌트, 후보정)은 이 파일 안에 붙인다."""

import difflib
import re
from collections.abc import AsyncIterator

from fastapi import UploadFile

from app.services import openai_client

# gpt-4o-mini-transcribe는 2027-02-26 종료. gpt-transcribe는 용어(keywords)와 여러 언어(languages)
# 힌트를 따로 받아, 한국어 문장 속 영어 용어(Redis, Postgres)를 영어로 적는다 — api/eval 결과 참고.
TRANSCRIBE_MODEL = "gpt-transcribe"
LANGUAGES = ["ko", "en"]

# OpenAI 전사 API의 파일 크기 상한. 초과분은 호출 전에 걸러 낭비를 막는다.
MAX_AUDIO_BYTES = 25 * 1024 * 1024

# 영문·숫자 식별자(Next.js, workwrap-api, ww_session, sin1)와 '~님' 호칭.
# 전사 모델이 가장 자주 틀리는 말이고, 분야와 상관없이 같은 규칙으로 뽑힌다.
TERM_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[._\-/][A-Za-z0-9]+)*|[가-힣]{1,4}님")

# keywords로 넘길 배운 용어 수. 최근 것부터.
MAX_LEARNED_TERMS = 50
# '들린 말'로 믿을 최대 어절 수. 길면 문장을 통째로 잡아 엉뚱한 곳을 바꾼다.
MAX_HEARD_WORDS = 3


def _terms(text: str | None) -> list[str]:
    return list(dict.fromkeys(t for t in TERM_PATTERN.findall(text or "") if len(t) > 1))


def extract_terms(context: str | None) -> str | None:
    """카테고리 배경정보에서 전사 힌트로 줄 용어만 뽑는다(평가 스크립트용 문자열 형태).

    배경정보 전체를 넘기면 숫자를 다른 값으로 바꿔 적는 일이 생겨(평가: 3회 중 2회)
    받아 적기 어려운 말만 넘긴다.
    """
    return ", ".join(_terms(context)) or None


def build_keywords(context: str | None, learned: list[str]) -> list[str]:
    """배경정보의 용어 + 사용자가 고쳐서 알려준 용어. 대소문자만 다른 중복은 처음 것만 남긴다."""
    seen: dict[str, str] = {}
    for term in [*_terms(context), *learned]:
        seen.setdefault(term.lower(), term)
    return list(seen.values())


def _heard_for(term: str, heard_span: str, fixed_span: str) -> str | None:
    """고친 어절에서 용어 앞뒤의 말(조사·문장부호)을 들린 어절에서도 똑같이 떼어 낸 나머지.

    "레디스는" / "Redis는" → "레디스". 앞뒤가 들어맞지 않으면 다른 말도 바뀐 것이라 믿지 않는다.
    """
    at = fixed_span.find(term)
    before, after = fixed_span[:at], fixed_span[at + len(term):]
    if not (heard_span.startswith(before) and heard_span.endswith(after)):
        return None
    heard = heard_span[len(before) : len(heard_span) - len(after)].strip(" ,.")
    return heard or None


def learn_terms(transcript: str, final: str) -> list[tuple[str | None, str]]:
    """전사문을 사용자가 고친 자리에서 (들린 말, 용어) 쌍을 뽑는다.

    용어 하나를 깔끔하게 바꿔 넣은 경우에만 들린 말을 남긴다(다음 전사에서 그대로 바꿔치기한다).
    다른 말도 함께 바뀌었거나 새로 써 넣은 용어는 들린 말 없이 용어만 남긴다(keywords로만 쓴다).
    한글 단어끼리 고친 것(크롬→크론)과 대소문자만 바꾼 것은 배우지 않는다 — 문장 다듬기까지
    쌓이면 단어장이 오염된다.
    """
    before, after = transcript.split(), final.split()
    already = {t.lower() for t in _terms(transcript)}
    learned: dict[tuple[str | None, str], None] = {}
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if op not in ("replace", "insert"):
            continue
        new_terms = [t for t in _terms(" ".join(after[j1:j2])) if t.lower() not in already]
        if not new_terms:
            continue
        heard = None
        if op == "replace" and len(new_terms) == 1:
            heard = _heard_for(new_terms[0], " ".join(before[i1:i2]), " ".join(after[j1:j2]))
            if heard and (len(heard.split()) > MAX_HEARD_WORDS or heard.lower() == new_terms[0].lower()):
                heard = None
        for term in new_terms:
            learned[(heard, term)] = None
    return list(learned)


def apply_corrections(text: str, pairs: list[tuple[str, str]]) -> str:
    """들린 말을 사용자가 고쳐 준 용어로 바꾼다. 글자가 똑같을 때만 — 추측해서 바꾸지 않는다."""
    for heard, term in sorted(pairs, key=lambda pair: -len(pair[0])):
        text = text.replace(heard, term)
    return text


async def stream_transcription(
    file: UploadFile,
    keywords: list[str] | None = None,
    corrections: list[tuple[str, str]] | None = None,
) -> AsyncIterator[tuple[str, str]]:
    """("delta", 조각) … ("done", 전체 문장)을 차례로 내보낸다.

    조각은 들린 그대로 보내고, 마지막 문장에만 corrections를 적용한다 — 들린 말이 조각 경계에
    걸칠 수 있고, 화면은 done의 문장으로 입력창을 덮어쓴다.
    """
    content = await file.read()
    hints: dict = {"languages": LANGUAGES}
    if keywords:
        hints["keywords"] = keywords
    # OpenAI는 확장자로 포맷을 판별하므로 업로드 파일명(memo.webm / memo.m4a)을 그대로 넘긴다.
    transcription = await openai_client.get_openai().audio.transcriptions.create(
        file=(file.filename or "memo.webm", content, file.content_type or "application/octet-stream"),
        model=TRANSCRIBE_MODEL,
        stream=True,
        # SDK 타입에 아직 없는 gpt-transcribe 전용 필드라 extra_body로 보낸다.
        extra_body=hints,
    )
    async for event in transcription:
        if event.type == "transcript.text.delta":
            yield "delta", event.delta
        elif event.type == "transcript.text.done":
            yield "done", apply_corrections(event.text, corrections or [])
