import json
from typing import Any

from fastapi import Request


async def read_json(request: Request) -> Any:
    """현행 `request.json().catch(() => null)`과 같다 — 본문이 없거나 깨졌으면 None.

    요청 본문 검증은 라우트마다 현행 TS와 같은 순서·에러 코드로 직접 한다.
    """
    raw = await request.body()
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def field(body: Any, name: str, default: Any = None) -> Any:
    """`body?.name`. 본문이 객체가 아니면 default."""
    return body.get(name, default) if isinstance(body, dict) else default
