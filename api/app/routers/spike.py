"""작업 12 배포 스파이크용 임시 엔드포인트. 작업 13에서 삭제한다.

Next rewrite를 거쳐도 (1) SSE가 버퍼링 없이 흘러오는지, (2) Set-Cookie가 web 도메인에
저장되는지를 DB·로그인 없이 확인한다.
"""

import asyncio
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.sse import SSE_HEADERS, sse_event

router = APIRouter(prefix="/api/_spike")


@router.get("/stream")
async def stream():
    async def gen():
        for i in range(5):
            yield sse_event({"type": "delta", "i": i, "t": time.time()})
            await asyncio.sleep(1)
        yield sse_event({"type": "done", "t": time.time()})

    return StreamingResponse(gen(), headers=SSE_HEADERS)


@router.get("/cookie")
async def cookie(request: Request):
    response = JSONResponse({"received": request.cookies.get("ww_spike")})
    response.set_cookie(
        "ww_spike", str(int(time.time())), max_age=600, httponly=True, secure=True, samesite="lax", path="/"
    )
    return response
