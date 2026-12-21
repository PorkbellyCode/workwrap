from openai import AsyncOpenAI

from app.config import get_settings


def get_openai() -> AsyncOpenAI:
    # 호출 시점에 만든다 — 모듈 로드 때 만들면 키 없는 환경(빌드·테스트)에서 import가 깨진다.
    return AsyncOpenAI(api_key=get_settings().openai_api_key)
