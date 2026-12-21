from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import active_user, current_user, is_admin
from app.constants import MAX_CONTEXT_LENGTH
from app.db import get_db
from app.errors import ApiError
from app.models import User, UserStatus
from app.request_body import field, read_json
from app.services.mail import send_admin_mail
from app.util import iso_utc, utc_now

router = APIRouter(prefix="/api/me")


@router.get("")
async def get_me(user: User = Depends(current_user)):
    # 대기·중지 사용자도 자기 상태를 알아야 /pending 화면을 그릴 수 있다 → current_user.
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "image": user.image,
        "status": user.status.value,
        "context": user.context,
        "requestedAt": iso_utc(user.requested_at) if user.requested_at else None,
        "isAdmin": is_admin(user),
    }


@router.patch("")
async def patch_me(
    request: Request,
    user: User = Depends(active_user),
    db: AsyncSession = Depends(get_db),
):
    body = await read_json(request)
    if not isinstance(body, dict) or "context" not in body:
        raise ApiError("NOTHING_TO_UPDATE", "변경할 내용이 없습니다.", 400)

    raw = body["context"]
    context = raw.strip() if isinstance(raw, str) else ""
    if len(context) > MAX_CONTEXT_LENGTH:
        raise ApiError(
            "CONTEXT_TOO_LONG", f"컨텍스트는 {MAX_CONTEXT_LENGTH}자까지 쓸 수 있습니다.", 400
        )

    # 빈 문자열은 지운 것으로 본다 — 프롬프트에서 줄째로 빠지려면 NULL이어야 한다.
    me = await db.get(User, user.id)
    me.context = context or None
    await db.commit()
    return {"context": me.context}


@router.post("/access-request", status_code=204)
async def request_access(
    user: User = Depends(current_user),
    db: AsyncSession = Depends(get_db),
):
    # 대기 상태에서 처음 신청할 때만 기록·알림. 중지된 사용자는 재신청해도 상태가 바뀌지 않으므로 무시한다.
    if user.status == UserStatus.pending and user.requested_at is None:
        me = await db.get(User, user.id)
        me.requested_at = utc_now()
        await db.commit()
        await send_admin_mail(
            "Workwrap 이용 신청",
            f"{user.email}님이 이용을 신청했어요. /admin 에서 승인해주세요.",
        )
    return Response(status_code=204)
