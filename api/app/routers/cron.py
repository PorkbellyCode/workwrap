from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models import Summary
from app.services.summary import SUMMARY_PURGE_AFTER_DAYS
from app.util import iso_utc, utc_now

router = APIRouter(prefix="/api/cron")


@router.get("/purge-summaries")
async def purge_summaries(request: Request, db: AsyncSession = Depends(get_db)):
    """보존 기간이 지난 소프트 삭제 요약을 지운다. Vercel Cron이 하루 한 번 호출한다.

    로그인 세션이 없는 기계용 라우트라 CRON_SECRET Bearer 검사가 유일한 접근 통제다.
    중복·누락 호출 모두 안전하다(조건에 걸리는 행만 지운다).
    """
    secret = get_settings().cron_secret
    if not secret or request.headers.get("authorization") != f"Bearer {secret}":
        return PlainTextResponse("Unauthorized", status_code=401)

    cutoff = utc_now() - timedelta(days=SUMMARY_PURGE_AFTER_DAYS)
    result = await db.execute(
        delete(Summary)
        .where(Summary.deleted_at.is_not(None), Summary.deleted_at < cutoff)
        .returning(Summary.id)
    )
    purged = len(result.all())
    await db.commit()
    return {"purged": purged, "cutoff": iso_utc(cutoff)}
